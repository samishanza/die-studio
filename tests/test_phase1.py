import json
import os
import random
import stat
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

from backend.flow.design import Design
from backend.flow.executor import DockerExecutor, ExecResult, RemoteExecutor
from backend.flow.stages import ORFS_STAGES, orfs_command, run_stage
from backend.model.metric import Fidelity, Metric
from backend.store.run import Manifest, Run, StageRecord

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "designs" / "mac8"))
from ref import Mac8Model, to_signed

T0 = datetime(2026, 11, 26, 12, 0, 0, tzinfo=UTC)


# --- mac8 reference -------------------------------------------------------------------------------------------

def test_mac8_reference_accumulates_signed_products():
    m = Mac8Model()
    assert m.step(-3, 4) == -12
    assert m.step(5, 5) == 13
    assert m.step(1, 1, en=False) == 13
    assert m.step(7, 7, clear=True) == 0


def test_mac8_reference_wraps_at_20_bits():
    m = Mac8Model()
    for _ in range(40):
        m.step(-128, -128)
    assert m.acc == to_signed(40 * 16384, 20) == 655360 - (1 << 20)


def test_mac8_reference_matches_naive_model_on_random_vectors():
    rng, m, acc = random.Random(1), Mac8Model(), 0
    for _ in range(5000):
        a, b = rng.randint(-128, 127), rng.randint(-128, 127)
        acc = (acc + a * b) & 0xFFFFF
        assert m.step(a, b) == (acc - (1 << 20) if acc & 0x80000 else acc)


def test_mac8_reference_rejects_out_of_range_inputs():
    with pytest.raises(ValueError):
        Mac8Model().step(128, 0)


# --- design folder --------------------------------------------------------------------------------------------

def test_mac8_design_loads_and_hash_tracks_sources(tmp_path):
    d, folder = Design.load(REPO / "designs" / "mac8")
    assert d.top == "mac8" and d.library == "sky130_fd_sc_hd"
    copy = tmp_path / "mac8"
    for f in d.hashed_files(folder):
        dst = copy / f.relative_to(folder)
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(f.read_bytes())
    assert d.hash(copy) == d.hash(folder)
    (copy / "src" / "mac8.v").write_text("// changed\n")
    assert d.hash(copy) != d.hash(folder)


# --- run folders ----------------------------------------------------------------------------------------------

def new_run(tmp_path):
    return Run.create(tmp_path, "mac8", "sky130", now=T0, library="sky130_fd_sc_hd", design_hash="x" * 64,
                      executor="fake")


def test_run_folder_name_and_manifest(tmp_path):
    run = new_run(tmp_path)
    assert run.folder.name == "20261126T120000Z-mac8-sky130"
    assert Manifest.model_validate_json(run.path.read_text()).design == "mac8"


def test_run_folders_are_never_reused(tmp_path):
    a, b = new_run(tmp_path), new_run(tmp_path)
    assert a.folder != b.folder and b.folder.name.endswith("-1")


def test_finished_run_cannot_be_edited(tmp_path):
    run = new_run(tmp_path)
    run.finish(now=T0)
    assert not os.stat(run.path).st_mode & stat.S_IWUSR
    with pytest.raises(RuntimeError):
        run.finish()
    with pytest.raises(RuntimeError):
        run.add_stage(StageRecord(name="synth", command=["make"], status="ok"))


# --- stages ---------------------------------------------------------------------------------------------------

class FakeExecutor:
    name = "fake"

    def __init__(self, code=0, output="ok\n"):
        self.code, self.output, self.calls = code, output, []

    def wrap(self, command, workdir):
        return ["fake", *command]

    def run(self, command, workdir, log, timeout_s):
        self.calls.append(command)
        log.write_text(self.output)
        return ExecResult(self.code, 0.5, log)


def wns_parser(log, run):
    return [Metric(name="wns", value=float(log.read_text().split("=")[1]), unit="ns",
                   fidelity=Fidelity.SIGNOFF_TOOL, source="test parser", stage="synth")]


def test_stage_records_command_log_and_metrics(tmp_path):
    run, ex = new_run(tmp_path), FakeExecutor(output="wns=-0.25")
    rec = run_stage(run, ORFS_STAGES[0], ["make", "synth"], ex, tmp_path, wns_parser, _free=50)
    assert rec.status == "ok" and rec.exit_code == 0 and rec.metrics[0].value == -0.25
    saved = json.loads(run.path.read_text())["stages"][0]
    assert saved["command"] == ["fake", "make", "synth"] and saved["metrics"][0]["fidelity"] == "signoff-tool"
    assert (run.folder / saved["log"]).read_text() == "wns=-0.25"


def test_stage_is_refused_below_disk_floor_and_tool_never_runs(tmp_path):
    run, ex = new_run(tmp_path), FakeExecutor()
    rec = run_stage(run, ORFS_STAGES[0], ["make", "synth"], ex, tmp_path, _free=3.4)
    assert rec.status == "refused" and "GB free" in rec.note and ex.calls == []


def test_failed_tool_and_failed_parser_are_both_recorded(tmp_path):
    run = new_run(tmp_path)
    assert run_stage(run, ORFS_STAGES[0], ["x"], FakeExecutor(code=2), tmp_path, _free=50).status == "failed"
    rec = run_stage(run, ORFS_STAGES[0], ["x"], FakeExecutor(output="garbage"), tmp_path, wns_parser, _free=50)
    assert rec.status == "failed" and rec.note.startswith("parser failed")


# --- executors ------------------------------------------------------------------------------------------------

def test_docker_executor_pins_digest_and_platform(tmp_path):
    argv = DockerExecutor(tmp_path).wrap(["make", "synth"], tmp_path)
    assert "--platform" in argv and argv[argv.index("--platform") + 1] == "linux/amd64"
    assert any(a.startswith("openroad/orfs@sha256:") for a in argv)


def test_remote_executor_quotes_commands(tmp_path):
    argv = RemoteExecutor("runner", "/scratch/die", tmp_path).wrap(["echo", "a b; rm -rf /"], tmp_path)
    assert argv[-1].endswith("echo 'a b; rm -rf /'")


def test_orfs_command_points_work_home_into_the_run():
    synth = next(s for s in ORFS_STAGES if s.name == "synth")
    cmd = orfs_command(synth, "/work/designs/mac8/config.mk", "/work/runs/r/orfs")
    assert cmd[-1] == "synth" and "WORK_HOME=/work/runs/r/orfs" in cmd


def test_extract_stage_passes_our_script():
    ex = next(s for s in ORFS_STAGES if s.name == "extract")
    cmd = orfs_command(ex, "/c.mk", "/w")
    assert "run" in cmd and "RUN_SCRIPT=/work/backend/flow/tcl/extract.tcl" in cmd
