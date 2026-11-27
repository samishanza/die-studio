from pathlib import Path

from backend.model.metric import Fidelity
from backend.parsers.orfs import parse_metrics_json, parse_yosys_check, parse_yosys_stat, tool_versions

FX = Path(__file__).parent / "fixtures" / "orfs-mac8-synth"


def test_metrics_json_strips_stage_prefix_and_tags_signoff():
    ms = {m.name: m for m in parse_metrics_json(FX / "1_synth.json", "synth", "ORFS 1_synth.json")}
    assert ms["design.instance.area"].value == 3762.36 and ms["design.instance.area"].unit == "um^2"
    assert ms["design.instance.count"].value == 377
    assert ms["flow.errors.count"].value == 0
    assert all(m.fidelity is Fidelity.SIGNOFF_TOOL and m.stage == "synth" for m in ms.values())


def test_yosys_stat_area_cells_and_histogram():
    ms, hist = parse_yosys_stat(FX / "synth_stat.txt")
    by = {m.name: m.value for m in ms}
    assert by == {"chip_area": 3762.3584, "sequential_area": 400.384, "cell_count": 377}
    assert hist["sky130_fd_sc_hd__dfxtp_1"] == 20  # one flop per accumulator bit
    assert sum(hist.values()) == 377 and len(hist) == 44


def test_yosys_stat_and_metrics_json_agree():
    ms, _ = parse_yosys_stat(FX / "synth_stat.txt")
    js = {m.name: m.value for m in parse_metrics_json(FX / "1_synth.json", "synth", "x")}
    assert abs(ms[0].value - js["design.instance.area"]) < 0.01


def test_yosys_check_problem_count():
    assert parse_yosys_check(FX / "synth_check.txt") == 0


def test_tool_versions_from_stage_log():
    assert tool_versions((FX / "stage-synth.log").read_text()) == {"yosys": "0.68+post", "openroad": "unknown"}


def test_parse_synth_on_a_run_folder_laid_out_like_orfs(tmp_path):
    import shutil

    from backend.flow.collect import parse_synth
    from backend.store.run import Run

    run = Run.create(tmp_path, "mac8", "sky130", library="sky130_fd_sc_hd", design_hash="x", executor="fake")
    logs = run.folder / "orfs/logs/sky130hd/mac8/base"
    reports = run.folder / "orfs/reports/sky130hd/mac8/base"
    logs.mkdir(parents=True)
    reports.mkdir(parents=True)
    shutil.copy(FX / "1_synth.json", logs)
    shutil.copy(FX / "synth_stat.txt", reports)
    shutil.copy(FX / "synth_check.txt", reports)
    ms = {m.name: m.value for m in parse_synth(FX / "stage-synth.log", run)}
    assert ms["chip_area"] == 3762.3584 and ms["check_problems"] == 0
    assert run.manifest.tool_versions["yosys"] == "0.68+post"
