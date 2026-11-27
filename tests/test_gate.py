import shutil
from pathlib import Path

from backend.flow.collect import generic_parser, parse_drc, parse_finish, parse_lvs
from backend.gate.gate import check
from backend.model.metric import Fidelity, Metric
from backend.parsers.orfs import parse_drc_count, parse_lvs_log
from backend.store.run import Run, StageRecord

FX = Path(__file__).parent / "fixtures" / "orfs-mac8-full"


def real_run(tmp_path) -> Run:
    """A run folder laid out like ORFS, filled with the real mac8 outputs, stages parsed by the real parsers."""
    run = Run.create(tmp_path, "mac8", "sky130", library="sky130_fd_sc_hd", design_hash="x", executor="fake")
    logs, reports = (run.folder / f"orfs/{k}/sky130hd/mac8/base" for k in ("logs", "reports"))
    logs.mkdir(parents=True)
    reports.mkdir(parents=True)
    for f in ("6_report.json", "5_2_route.json", "5_1_grt.json", "6_lvs.log", "6_drc.log"):
        shutil.copy(FX / f, logs)
    shutil.copy(FX / "6_drc_count.rpt", reports)
    log = FX / "6_drc.log"
    for name, parser in [("route", generic_parser("route")), ("finish", parse_finish), ("drc", parse_drc),
                         ("lvs", parse_lvs)]:
        run.add_stage(StageRecord(name=name, command=[], status="ok", metrics=parser(log, run)))
    return run


def test_real_mac8_metrics():
    assert parse_drc_count(FX / "6_drc_count.rpt") == 0
    assert parse_lvs_log(FX / "6_lvs.log") is True


def test_real_mac8_finish_metrics_have_units(tmp_path):
    ms = {m.name: m for m in real_run(tmp_path).manifest.stages[1].metrics}
    assert ms["timing.setup.ws"].value == 10.4478 and ms["timing.setup.ws"].unit == "ns"
    assert ms["power.total"].unit == "W" and ms["design.instance.utilization"].unit == "1"
    assert ms["design.instance.count"].value == 1415


def test_real_mac8_is_admitted(tmp_path):
    assert check(real_run(tmp_path).manifest) is None


def _with(run, stage, name, value, fid=Fidelity.SIGNOFF_TOOL):
    st = next(s for s in run.manifest.stages if s.name == stage)
    st.metrics = [m for m in st.metrics if m.name != name] + [
        Metric(name=name, value=value, unit="1", fidelity=fid, source="test", stage=stage)]
    return run.manifest


def test_gate_refusals(tmp_path):
    assert check(_with(real_run(tmp_path / "a"), "drc", "drc_violations", 3)).code == "drc_violations"
    assert check(_with(real_run(tmp_path / "b"), "lvs", "lvs_match", 0)).code == "lvs_mismatch"
    assert check(_with(real_run(tmp_path / "c"), "finish", "timing.setup.ws", -0.1)).code == "timing_violated"
    assert check(_with(real_run(tmp_path / "d"), "route", "detailedroute.route.drc_errors", 2)).code == \
        "route_overflow"
    assert check(real_run(tmp_path / "e").manifest, budget_s=-1).code == "budget_exceeded"


def test_gate_never_admits_on_missing_or_non_signoff_metrics(tmp_path):
    run = real_run(tmp_path / "a")
    run.manifest.stages = [s for s in run.manifest.stages if s.name != "lvs"]
    assert check(run.manifest).code == "incomplete"
    est = _with(real_run(tmp_path / "b"), "drc", "drc_violations", 0, Fidelity.ESTIMATE)
    assert check(est).code == "incomplete"
