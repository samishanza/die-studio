"""Phase 5a: Apptainer executor, `die run --json`, failure taxonomy, slim records, Slurm plumbing."""

import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]

from backend.flow.executor import ORFS_IMAGE, ApptainerExecutor, DockerExecutor
from backend.flow.failures import FLOW_BUDGET_S, classify
from backend.flow.stages import ORFS_STAGES, orfs_command

FX = Path(__file__).parent / "fixtures" / "orfs-mac8-extract"


# --- executor and stages --------------------------------------------------------------------------------------------

def test_apptainer_runs_the_same_command_in_the_same_place_as_docker(tmp_path):
    cmd = ["make", "-C", "/OpenROAD-flow-scripts/flow", "synth"]
    a = ApptainerExecutor(tmp_path, tmp_path / "orfs.sif").wrap(cmd, tmp_path / "runs")
    d = DockerExecutor(tmp_path).wrap(cmd, tmp_path / "runs")
    assert a[-3:] == d[-3:] == ["bash", "-lc", "make -C /OpenROAD-flow-scripts/flow synth"]
    assert f"{tmp_path.resolve()}:/work" in a and "/work/runs" in a
    assert "--cleanenv" in a and "--containall" in a  # no host environment, home or /tmp inside
    assert ApptainerExecutor(tmp_path, tmp_path / "x.sif").image == ORFS_IMAGE


def test_label_stages_run_our_scripts_after_extract_and_are_optional():
    names = [s.name for s in ORFS_STAGES]
    assert names[-4:] == ["extract", "place_def", "gr_label", "pg_export"]  # pg_export only with --until pg_export
    for st in ORFS_STAGES[-3:]:
        assert st.optional
        cmd = orfs_command(st, "/c.mk", "/w")
        assert f"RUN_SCRIPT=/work/backend/flow/tcl/{st.name}.tcl" in cmd and f"RUN_LOG_NAME_STEM=die_{st.name}" in cmd
    assert "RUN_LOG_NAME_STEM=die_extract" in orfs_command(ORFS_STAGES[-4], "/c.mk", "/w")


def test_label_scripts_load_the_right_stage_and_name_real_settings():
    tcl = Path(__file__).parents[1] / "backend" / "flow" / "tcl"
    assert "load_design 5_1_grt.odb" in (tcl / "gr_label.tcl").read_text()
    assert "load_design 3_place.odb" in (tcl / "place_def.tcl").read_text()
    # setting names and values as registered by grt RoutingCongestionDataSource at OpenROAD 93e80ffb
    gr = (tcl / "gr_label.tcl").read_text()
    for word in ("Direction", "Type", "All", "Horizontal", "Vertical", "Congestion", "Usage", "Capacity"):
        assert word in gr
    assert "gui::set_heatmap Routing rebuild" in gr  # cached map: without it every dump is the first map


# --- failure taxonomy -----------------------------------------------------------------------------------------------

START = {"event": "start", "run_id": "r"}


def stage(name, status="ok", code=0):
    return {"event": "stage", "stage": name, "status": status, "exit_code": code}


def gate(admitted, code=None):
    return {"event": "gate", "admitted": admitted, "code": code, "reason": "x"}


def test_admitted_and_gate_refusals_count():
    assert classify([START, stage("lvs"), gate(True)], flow_seconds=600).kind == "admitted"
    o = classify([START, stage("lvs"), gate(False, "timing_violated")])
    assert (o.kind, o.code, o.counts) == ("refused", "timing_violated", True)


def test_tool_failure_counts_but_machinery_failure_is_rerun():
    tool = classify([START, stage("route", "failed", 2), gate(False, "stage_failed")])
    assert (tool.kind, tool.code) == ("refused", "stage_failed")
    for code, expect in ((127, "executor_missing"), (255, "container"), (125, "container")):
        o = classify([START, stage("synth", "failed", code), gate(False, "stage_failed")])
        assert (o.kind, o.code, o.counts) == ("infra", expect, False)
    o = classify([START, stage("synth", "failed", 1), gate(False, "stage_failed")], log_tail="FATAL: image not found")
    assert o.code == "container"


def test_disk_guard_is_infrastructure_wherever_it_bites():
    assert classify([{"event": "refused", "code": "disk_guard", "reason": "3 GB"}]).code == "disk_guard"
    o = classify([START, stage("route", "refused", None), gate(False, "stage_failed")])
    assert (o.kind, o.code) == ("infra", "disk_guard")


def test_budget_is_a_refusal_and_slurm_losses_are_reruns():
    assert classify([START, stage("route", "failed", 124), gate(False, "stage_failed")]).code == "budget"
    over = classify([START, stage("lvs"), gate(True)], flow_seconds=FLOW_BUDGET_S + 1)
    assert (over.kind, over.code) == ("refused", "budget")
    for state, code in (("NODE_FAIL", "node_lost"), ("PREEMPTED", "node_lost"), ("OUT_OF_MEMORY", "out_of_memory"),
                        ("CANCELLED by 123", "node_lost"), ("TIMEOUT", "job_timeout")):
        o = classify([START, stage("synth")], slurm_state=state)
        assert (o.kind, o.code) == ("infra", code)
    assert classify([]).code == "no_record"
    partial = classify([START, stage("extract"), {"event": "gate", "admitted": None}])
    assert (partial.kind, partial.counts) == ("label_only", False)  # deliberate DRC/LVS skip: not infra
    killed = classify([START, stage("route", "failed", 137), gate(False, "stage_failed")], slurm_state="OUT_OF_MEMORY")
    assert (killed.kind, killed.code) == ("infra", "out_of_memory")


# --- die run --json -------------------------------------------------------------------------------------------------

def test_die_run_json_events_on_a_refused_start(tmp_path, monkeypatch, capsys):
    from backend import cli
    from backend.store import diskguard

    monkeypatch.setattr(cli, "require_free", lambda *a, **k: (_ for _ in ()).throw(
        diskguard.DiskSpaceError(3, 25, "start")))
    assert cli.main(["run", "designs/mac8", "--json", "--until", "synth", "--skip", "sim"]) == 2
    lines = [json.loads(x) for x in capsys.readouterr().out.splitlines()]
    assert len(lines) == 1 and lines[0]["event"] == "refused" and lines[0]["code"] == "disk_guard"
    assert "3.0 GB free" in lines[0]["reason"]


def test_batch_item_reads_events_and_classifies(tmp_path, monkeypatch):
    from backend.explore import batch_runner

    monkeypatch.setattr(batch_runner, "REPO", tmp_path)
    (tmp_path / "runs" / "r1" / "logs").mkdir(parents=True)
    out = "\n".join(["noise from a tool", json.dumps(START | {"run_id": "r1"}),
                     json.dumps(stage("synth", "ok") | {"wall_s": 60}), json.dumps(stage("lvs") | {"wall_s": 30}),
                     json.dumps(gate(True))])
    monkeypatch.setattr(batch_runner.subprocess, "run",
                        lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout=out, stderr=""))
    monkeypatch.setattr(batch_runner, "prune", lambda f: None)
    r = batch_runner.run_item({"key": "k", "design": "designs/mac8", "set": {}}, "gr_label", slim=False)
    assert r["run_id"] == "r1" and r["outcome"] == {"kind": "admitted", "code": None, "detail": ""}
    assert len(r["events"]) == 4


# --- slim records ---------------------------------------------------------------------------------------------------

def _fake_run(tmp_path):
    run = tmp_path / "run"
    rep = run / "orfs" / "reports" / "sky130hd" / "mac8" / "base"
    res = run / "orfs" / "results" / "sky130hd" / "mac8" / "base"
    for d in ("die_place_def", "die_gr_label", "die_extract"):
        (rep / d).mkdir(parents=True)
    res.mkdir(parents=True)
    shutil.copy(FX / "heatmap_RUDY.csv", rep / "die_place_def" / "heatmap_RUDY.csv")
    shutil.copy(FX / "heatmap_Routing.csv", rep / "die_gr_label" / "routing_All_Congestion.csv")
    (rep / "die_place_def" / "3_place.def").write_text("VERSION 5.8 ;\n")
    (res / "6_final.def").write_text("VERSION 5.8 ;\n" * 100)
    return run


def test_slim_record_has_gzipped_results_and_the_maps_unchanged(tmp_path):
    from backend.flow.slim import heatmap_grid, make_slim
    from backend.parsers.extract import parse_heatmap

    run = _fake_run(tmp_path)
    wrote = make_slim(run)
    assert {"slim/6_final.def.gz", "slim/3_place.def.gz", "slim/features.npz"} <= set(wrote)
    z = np.load(run / "slim" / "features.npz")
    g = z["grt/routing_All_Congestion"]
    bins = parse_heatmap(FX / "heatmap_Routing.csv").bins
    assert np.nansum(g) == pytest.approx(sum(b[4] for b in bins))  # values re-gridded, not changed
    assert np.count_nonzero(~np.isnan(g)) == len(bins)
    _grid, origin = heatmap_grid(FX / "heatmap_Routing.csv")
    assert origin[2] == pytest.approx(bins[0][2] - bins[0][0])


# --- Slurm plumbing -------------------------------------------------------------------------------------------------

class FakeVenue:
    def __init__(self, sacct=""):
        self.scripts, self.sacct = [], sacct

    def __call__(self, script, **k):
        self.scripts.append(script)
        if script.startswith("echo "):
            return "/scratch/users/u/die-studio\n"
        if "sacct" in script:
            return self.sacct
        return "4242\n"


def test_submit_writes_items_and_an_array_job(monkeypatch):
    from backend.flow.slurm import TASK_MINUTES, Venue

    v = Venue()
    fake = FakeVenue()
    monkeypatch.setattr(v, "ssh", fake)
    items = [{"key": "a", "design": "designs/mac8", "set": {}}, {"key": "b", "design": "designs/mac8", "set": {}}]
    assert v.submit(items, "t1", cpus=2) == "4242"
    s = fake.scripts[-1]
    assert "#!/bin/bash -l" in s and "module load apptainer" in s and "#SBATCH --array=0-1" in s
    assert f"#SBATCH --time={TASK_MINUTES}" in s and "#SBATCH -c 2" in s
    assert "--index $SLURM_ARRAY_TASK_ID --executor apptainer" in s
    assert json.dumps(items) in s


def test_sacct_parsing_keeps_tasks_only(monkeypatch):
    from backend.flow.slurm import Venue

    v = Venue()
    monkeypatch.setattr(v, "ssh", FakeVenue(
        "4242_0|COMPLETED|1500|49:00.5|2|wheat-08|0:0\n4242_1|NODE_FAIL|20|00:10|2|wheat-09|0:0\n"
        "4242_[2-3]|PENDING|0||2|None assigned|0:0\n"))
    t = v.states("4242")
    assert set(t) == {0, 1} and t[0]["elapsed_s"] == 1500 and t[1]["state"] == "NODE_FAIL"


# --- studies on FarmShare -------------------------------------------------------------------------------------------

@pytest.mark.parametrize("lost,minutes", [("NODE_FAIL", [60, 60]), ("TIMEOUT", [60, 330])])
def test_farmshare_round_reruns_infrastructure_failures_at_the_same_point(tmp_path, monkeypatch, lost, minutes):
    from backend.explore import study as S
    from backend.flow import slurm

    calls = []

    class V:
        def sync_code(self, repo):
            return "abc"

        def ensure_env(self):
            pass

        def submit(self, items, tag, cpus=2, minutes=330):
            calls.append((tag, [i["key"] for i in items], [i["set"] for i in items], minutes))
            return str(100 + len(calls))

        def wait(self, job, n):
            # first job: task 1 lost with its node; second job: everything finishes
            return {k: {"state": lost if job == "101" and k == 1 else "COMPLETED", "elapsed_s": 600,
                        "cpus": 2} for k in range(n)}

        def fetch(self, repo, tag):
            d = tmp_path / tag
            (d / "batch").mkdir(parents=True, exist_ok=True)
            for key in calls[-1][1]:
                if tag.endswith("r1") and key == "r1-1":
                    continue  # the lost task wrote nothing
                (d / "batch" / f"{key}.json").write_text(json.dumps(
                    {"run_id": None, "outcome": {"kind": "refused", "code": "stage_failed", "detail": ""}}))
            return d

    monkeypatch.setattr(slurm, "Venue", V)
    st = S.Study("t", "space:mac8", "random", 2, 2, 1, venue="farmshare", task_minutes=60)
    path = tmp_path / "t.json"
    S.run_round_farmshare(st, tmp_path, path)
    assert [c[0] for c in calls] == ["t-r1", "t-r1-a2"]
    assert [c[3] for c in calls] == minutes  # a hit time limit is re-run at the full limit, never refused
    assert calls[1][1] == ["r1-1-a2"] and calls[1][2] == calls[0][2][1:]  # same point, new attempt
    e0, e1 = st.evaluations
    assert e0.refusal == "stage_failed" and e0.attempts == 1
    assert e1.attempts == 2 and e1.counts and e1.refusal == "stage_failed"
    assert [r["slurm_job"] for r in st.rounds] == ["101", "102"] and st.rounds[0]["infra"] == ["r1-1"]
    assert st.rounds[0]["cpu_minutes"] == 40.0
    again = S.Study.load(path)
    assert again.venue == "farmshare" and again.evaluations[1].attempts == 2


def test_infrastructure_failures_never_enter_the_record():
    from backend.explore.study import Evaluation, Study

    st = Study("t", "space:mac8", "random", 4, 2, 1)
    st.evaluations = [Evaluation("a", 1, {}, [0.5] * 5, outcome={"kind": "infra", "code": "node_lost"}),
                      Evaluation("b", 1, {}, [0.5] * 5, outcome={"kind": "refused", "code": "timing_violated"})]
    assert [e.key for e in st.counted] == ["b"] and len(st.hv_curve()) == 1


def test_compare_runs_ignores_runtime_metrics_and_finds_differences():
    from backend.flow.compare_runs import compare
    from backend.model.metric import Fidelity, Metric
    from backend.store.run import Manifest, StageRecord

    def man(area, runtime):
        ms = [Metric(name="design.die.area", value=area, unit="um^2", fidelity=Fidelity.SIGNOFF_TOOL, source="t",
                     stage="finish"),
              Metric(name="finish.runtime", value=runtime, unit="s", fidelity=Fidelity.SIGNOFF_TOOL, source="t",
                     stage="finish")]
        return Manifest(run_id="r", design="d", pdk="p", library="l", design_hash="h", executor="x",
                        started_at="t", stages=[StageRecord(name="finish", command=[], status="ok", metrics=ms)])

    assert compare(man(100, 5), man(100, 9))["different"] == []
    d = compare(man(100, 5), man(101, 5))["different"]
    assert d == [{"stage": "finish", "metric": "design.die.area", "a": 100.0, "b": 101.0}]


def test_met3_cap_lets_the_clock_use_met2_only_there():
    from backend.flow.knobs import make_overrides, validate

    assert make_overrides(validate({"MAX_ROUTING_LAYER": 3}), None, None)["MIN_CLK_ROUTING_LAYER"] == "met2"
    for top in (4, 5):
        assert "MIN_CLK_ROUTING_LAYER" not in make_overrides(validate({"MAX_ROUTING_LAYER": top}), None, None)


def test_rerun_points_keeps_the_point_and_records_the_earlier_attempt(tmp_path, monkeypatch):
    from backend.explore import study as S

    st = S.Study("t", "space:mac8", "random", 2, 2, 1, venue="farmshare")
    st.evaluations = [S.Evaluation("r1-0", 1, {"CLOCK_PERIOD": 5.0}, [0.5] * 3, run_id="x", refusal="stage_failed",
                                   outcome={"kind": "refused", "code": "stage_failed", "detail": "floorplan"})]
    seen = {}

    def fake(study, repo, path, rnd, evals, label="", minutes=None):
        seen.update(rnd=rnd, label=label, keys=[e.key for e in evals], items=S._items(study, evals))

    monkeypatch.setattr(S, "_run_evals", fake)
    S.rerun_points(st, tmp_path, tmp_path / "t.json", ["r1-0"], "Amendment 3")
    e = st.evaluations[0]
    assert seen["rnd"] == 1 and seen["label"] == "-fix1" and seen["items"][0]["key"] == "r1-0-a2"
    assert e.history[0]["refusal"] == "stage_failed" and e.history[0]["reason"] == "Amendment 3"
    assert e.refusal is None and e.u == [0.5] * 3 and e.settings == {"CLOCK_PERIOD": 5.0}
    with pytest.raises(ValueError):
        S.rerun_points(st, tmp_path, tmp_path / "t.json", ["nope"], "x")


def test_infra_try_cap_counts_this_run_not_earlier_recorded_runs(tmp_path, monkeypatch):
    """r1-24 of the seed-0 pilot: three recorded runs before a setup fix, then a first-try timeout. It must still be
    re-run at the full limit, and retry_infra continues a point that ran out of tries."""
    from backend.explore import study as S
    from backend.flow import slurm

    calls = []
    states = iter(["TIMEOUT", "COMPLETED", "TIMEOUT", "TIMEOUT", "TIMEOUT", "COMPLETED"])

    class V:
        def sync_code(self, repo):
            return "abc"

        def ensure_env(self):
            pass

        def submit(self, items, tag, cpus=2, minutes=330):
            calls.append((tag, [i["key"] for i in items], minutes))
            return str(100 + len(calls))

        def wait(self, job, n):
            self.state = next(states)
            return {0: {"state": self.state, "elapsed_s": 60, "cpus": 2}}

        def fetch(self, repo, tag):
            d = tmp_path / tag
            (d / "batch").mkdir(parents=True, exist_ok=True)
            if self.state == "COMPLETED":  # a timed-out task wrote nothing
                (d / "batch" / f"{calls[-1][1][0]}.json").write_text(json.dumps(
                    {"run_id": None, "outcome": {"kind": "refused", "code": "stage_failed", "detail": ""}}))
            return d

    monkeypatch.setattr(slurm, "Venue", V)
    st = S.Study("t", "space:mac8", "random", 1, 1, 1, venue="farmshare", task_minutes=90)
    st.evaluations = [S.Evaluation("r1-0", 1, {"CLOCK_PERIOD": 5.0}, [0.5] * 3, attempts=3,
                                   outcome={"kind": "refused", "code": "budget", "detail": ""})]
    path = tmp_path / "t.json"
    S.rerun_points(st, tmp_path, path, ["r1-0"], "Amendment 4")
    assert [c[2] for c in calls] == [90, 330] and calls[1][1] == ["r1-0-a5"]
    assert st.evaluations[0].counts
    calls.clear()
    st.evaluations[0].outcome = {"kind": "refused", "code": "budget", "detail": ""}
    with pytest.raises(ValueError):
        S.retry_infra(st, tmp_path, path, ["r1-0"])  # only infrastructure failures are continued
    S.rerun_points(st, tmp_path, path, ["r1-0"], "x")  # three timeouts: out of tries, recorded as infra
    assert len(calls) == 3 and not st.evaluations[0].counts
    calls.clear()
    S.retry_infra(st, tmp_path, path, ["r1-0"])
    assert calls == [("t-r1-fix2-a9", ["r1-0-a9"], 330)] and st.evaluations[0].counts


def test_flow_budget_replaces_per_stage_limits():
    from backend.flow.stages import ORFS_STAGES, budget_timeout

    lvs = next(s for s in ORFS_STAGES if s.name == "lvs")
    label = next(s for s in ORFS_STAGES if s.name == "gr_label")
    assert lvs.timeout_s == 3600 and budget_timeout(lvs, 300 * 60, 94 * 60 - 3600) > 3600  # pilot r1-24
    assert budget_timeout(lvs, 18000, 17000) == 1000 and budget_timeout(lvs, 18000, 18500) == 1.0
    assert budget_timeout(label, 18000, 0) == label.timeout_s


def test_batch_runner_passes_the_pre_registered_flow_budget(monkeypatch):
    from backend.explore import batch_runner

    seen = {}

    def fake(cmd, **k):
        seen["cmd"] = cmd
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(batch_runner.subprocess, "run", fake)
    batch_runner.run_item({"key": "k", "design": "designs/mac8", "set": {}}, "gr_label", slim=False)
    i = seen["cmd"].index("--flow-budget-min")
    assert float(seen["cmd"][i + 1]) == 300


def test_items_may_skip_only_drc_and_lvs(monkeypatch):
    from backend.explore import batch_runner

    ok = batch_runner.check_items([{"key": "k", "design": "designs/mac8", "skip": ["drc", "lvs"]}])
    assert ok[0]["skip"] == ["drc", "lvs"]
    with pytest.raises(ValueError):
        batch_runner.check_items([{"key": "k", "design": "designs/mac8", "skip": ["route"]}])
    seen = {}
    monkeypatch.setattr(batch_runner.subprocess, "run",
                        lambda cmd, **k: seen.setdefault("cmd", cmd) and subprocess.CompletedProcess(cmd, 0, "", ""))
    batch_runner.run_item(ok[0], "extract", slim=False)
    assert seen["cmd"][seen["cmd"].index("--skip") + 1] == "sim,drc,lvs"


def test_macro_dose_set_differs_only_in_macros():
    import json as _json

    from generators.macro_dose import PLACEMENTS, check_placements

    check_placements()
    folders = sorted((REPO_ROOT / "designs").glob("dr_k*_p*"))
    assert len(folders) == 12
    sdc = {(f / "constraint.sdc").read_text() for f in folders}
    ports = {(f / "src" / "dr_top.v").read_text().split("module dr_top")[1].split(");")[0] for f in folders}
    assert len(sdc) == 1 and len(ports) == 1  # same clock and the same top-level ports everywhere
    for f in folders:
        g = _json.loads((f / "design.json").read_text())["generator"]
        mk = (f / "config.mk").read_text()
        assert "DIE_AREA  = 0 0 560 560" in mk and ("MACRO_PLACEMENT_TCL" in mk) == (g["macros"] > 0)
        assert (f / "macros.tcl").read_text().count("place_macro") == g["macros"]
        assert [tuple(x) for x in g["locations"]] == PLACEMENTS[g["macros"]][g["placement"]]


def test_label_only_outcome_never_enters_a_study():
    from backend.explore.study import Evaluation

    e = Evaluation("r1-0", 1, {}, [0.5], outcome={"kind": "label_only", "code": None, "detail": ""})
    with pytest.raises(ValueError):
        assert e.counts is None  # never reached: reading it raises


def test_pg_spice_solve_conserves_current(tmp_path):
    from backend.parsers import pg_spice as P

    (tmp_path / "t.sp").write_text("* t\nR0 a b R=1.0\nR1 b c R=2.0\nR2 a c R=2.0\n* Sink for u1/VPWR\n"
                                   "I0 c 0 DC 1.0e-3\nV0 a 0 DC 1.8\n.END\n")
    n = P.read(tmp_path / "t.sp")
    v, cur = P.solve(n)
    assert v[n.index["c"]] == pytest.approx(1.8 - 1.2e-3)  # 3 ohm || 2 ohm = 1.2 ohm at 1 mA
    k = P.kcl(n, v, cur)
    assert k["max_node_residual_rel"] < 1e-9 and k["supply_vs_sink_rel"] < 1e-9 and n.sink_term == ["u1/VPWR"]
