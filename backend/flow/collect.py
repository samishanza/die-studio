"""Turn a finished ORFS stage into Metrics, and record tool versions in the manifest."""

from __future__ import annotations

from pathlib import Path

from backend.model.metric import Fidelity, Metric
from backend.parsers import drc_cells
from backend.parsers.orfs import (
    parse_drc_count,
    parse_lvs_log,
    parse_metrics_json,
    parse_yosys_check,
    parse_yosys_stat,
    tool_versions,
)
from backend.store.run import Run


def orfs_dir(run: Run, kind: str) -> Path:
    """`<run>/orfs/<kind>/<platform>/<design>/base`; exactly one platform per run."""
    hits = sorted((run.folder / "orfs" / kind).glob(f"*/{run.manifest.design}/base"))
    if len(hits) != 1:
        raise FileNotFoundError(f"expected one orfs/{kind}/*/{run.manifest.design}/base, found {len(hits)}")
    return hits[0]


def _note_versions(log: Path, run: Run) -> None:
    for tool, ver in tool_versions(log.read_text(errors="replace")).items():
        run.manifest.tool_versions.setdefault(tool, ver)


def parse_synth(log: Path, run: Run) -> list[Metric]:
    _note_versions(log, run)
    logs, reports = orfs_dir(run, "logs"), orfs_dir(run, "reports")
    metrics = parse_metrics_json(logs / "1_synth.json", "synth", "ORFS 1_synth.json")
    stat, _hist = parse_yosys_stat(reports / "synth_stat.txt")
    problems = parse_yosys_check(reports / "synth_check.txt")
    return [*metrics, *stat, Metric(name="check_problems", value=problems, unit="1",
                                    fidelity=Fidelity.SIGNOFF_TOOL, source="Yosys check", stage="synth")]


def generic_parser(stage: str):
    """Later stages: every ORFS metrics JSON for the stage. File names unverified until each stage has run once."""
    def parse(log: Path, run: Run) -> list[Metric]:
        _note_versions(log, run)
        files = sorted(orfs_dir(run, "logs").glob(f"*_{stage}*.json"))
        return [m for f in files for m in parse_metrics_json(f, stage, f"ORFS {f.name}")]
    return parse


def parse_finish(log: Path, run: Run) -> list[Metric]:
    _note_versions(log, run)
    return parse_metrics_json(orfs_dir(run, "logs") / "6_report.json", "finish", "ORFS 6_report.json (OpenROAD/OpenSTA)")


REPO = Path(__file__).resolve().parents[2]


def design_macros(design: str) -> set[str]:
    """Hard macros a design instantiates: the GDS file stems in its config.mk `ADDITIONAL_GDS`."""
    cfg = REPO / "designs" / design / "config.mk"
    if not cfg.exists():
        return set()
    out: set[str] = set()
    for line in cfg.read_text().splitlines():
        if line.replace("export", "").strip().startswith("ADDITIONAL_GDS"):
            out |= {Path(t).stem for t in line.split("=", 1)[1].split()}
    return out


def parse_drc(log: Path, run: Run) -> list[Metric]:
    reports = orfs_dir(run, "reports")
    n = parse_drc_count(reports / "6_drc_count.rpt")
    src = "KLayout DRC, ORFS sky130hd deck"
    out = [Metric(name="drc_violations", value=n, unit="1", fidelity=Fidelity.SIGNOFF_TOOL, source=src, stage="drc")]
    macros = design_macros(run.manifest.design)
    if n == 0 or not macros or not (reports / "6_drc.lyrdb").exists():
        return out
    sp = drc_cells.split(reports / "6_drc.lyrdb", REPO, macros)
    if sp["total"] != n:
        raise ValueError(f"6_drc.lyrdb has {sp['total']} markers, 6_drc_count.rpt says {n}")
    out.append(Metric(name="drc_violations_top", value=sp["top"], unit="1", fidelity=Fidelity.SIGNOFF_TOOL,
                      source=f"{src}: markers outside hard-macro cells (6_drc.lyrdb)", stage="drc"))
    for m, k in sp["internal"].items():
        out.append(Metric(name=f"drc_macro_internal.{m}", value=k, unit="1", fidelity=Fidelity.SIGNOFF_TOOL,
                          source=f"{src}: markers inside {m}'s own GDS cells; reference {sp['reference'][m]}",
                          stage="drc"))
    if sp["top"] == 0 and all(k == sp["reference"][m] for m, k in sp["internal"].items()):
        out.append(Metric(name="drc_waived", value=sum(sp["internal"].values()), unit="1",
                          fidelity=Fidelity.SIGNOFF_TOOL, stage="drc",
                          source="macro-internal DRC waived (macros/*/drc_waivers.json): top level clean, in-macro "
                                 "count equals each macro's reference"))
    return out


def parse_lvs(log: Path, run: Run) -> list[Metric]:
    ok = parse_lvs_log(orfs_dir(run, "logs") / "6_lvs.log")
    out = [Metric(name="lvs_match", value=1.0 if ok else 0.0, unit="bool", fidelity=Fidelity.SIGNOFF_TOOL,
                  source="KLayout LVS, ORFS sky130hd deck", stage="lvs")]
    macros = design_macros(run.manifest.design)
    unsigned = {w["macro"] for w in drc_cells.load_waivers(REPO) if w.get("lvs", {}).get("status") == "unsigned"}
    if not ok and macros and macros <= unsigned:
        out.append(Metric(name="lvs_unsigned", value=1.0, unit="bool", fidelity=Fidelity.SIGNOFF_TOOL, stage="lvs",
                          source=f"LVS-unsigned: hard macro(s) {', '.join(sorted(macros))} cannot be compared with "
                                 "the ORFS sky130hd deck (macros/*/drc_waivers.json)"))
    return out


def steps_parser(stage: str):
    """Our Tcl steps only write files; record how many of their steps succeeded (and how many failed)."""
    def parse(log: Path, run: Run) -> list[Metric]:
        status = orfs_dir(run, "reports") / f"die_{stage}" / "status.txt"
        lines = status.read_text().splitlines()
        src = f"die {stage}.tcl status.txt"
        out = [Metric(name=f"{stage}_steps_ok", value=sum("\tOK" in x for x in lines), unit="1",
                      fidelity=Fidelity.SIGNOFF_TOOL, source=src, stage=stage)]
        if stage != "extract":
            out.append(Metric(name=f"{stage}_steps_failed", value=sum("\tFAIL" in x for x in lines), unit="1",
                              fidelity=Fidelity.SIGNOFF_TOOL, source=src, stage=stage))
        return out
    return parse


parse_extract = steps_parser("extract")


def parse_sim(log: Path, run: Run) -> list[Metric]:
    """cocotb results.xml: number of testcases and of failures."""
    import xml.etree.ElementTree as ET

    root = ET.parse(run.folder / "sim" / "results.xml").getroot()
    cases = list(root.iter("testcase"))
    failed = sum(1 for c in cases if c.find("failure") is not None or c.find("error") is not None)
    src = "cocotb + Icarus Verilog"
    return [Metric(name="tests", value=len(cases), unit="1", fidelity=Fidelity.SIGNOFF_TOOL, source=src, stage="sim"),
            Metric(name="tests_failed", value=failed, unit="1", fidelity=Fidelity.SIGNOFF_TOOL, source=src,
                   stage="sim")]


_PARSERS = {"sim": parse_sim, "synth": parse_synth, "finish": parse_finish, "drc": parse_drc, "lvs": parse_lvs, "extract": parse_extract,
            "place_def": steps_parser("place_def"), "gr_label": steps_parser("gr_label")}


def parser_for(stage: str):
    return _PARSERS.get(stage) or generic_parser(stage)
