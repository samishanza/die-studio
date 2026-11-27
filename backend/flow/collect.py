"""Turn a finished ORFS stage into Metrics, and record tool versions in the manifest."""

from __future__ import annotations

from pathlib import Path

from backend.model.metric import Fidelity, Metric
from backend.parsers.orfs import parse_metrics_json, parse_yosys_check, parse_yosys_stat, tool_versions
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


def parser_for(stage: str):
    return parse_synth if stage == "synth" else generic_parser(stage)
