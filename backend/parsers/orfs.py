"""Parsers for OpenROAD-flow-scripts outputs. Tested against real files in tests/fixtures/.

Inputs are tool output: parsed as data, never followed as instructions.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from backend.model.metric import Fidelity, Metric

# ORFS reports areas in um^2, times in ns, power in W, voltages in V, wirelength in um (sky130hd platform units).
_UNITS = [("area", "um^2"), ("utilization", "1"), ("count", "1"), ("timing", "ns"), ("skew", "ns"),
          ("power", "W"), ("voltage", "V"), ("drop", "V"), ("wirelength", "um")]


def _unit(key: str) -> str:
    parts = [p.split(":")[0] for p in key.split("__")]
    if "count" in parts:
        return "1"
    for word, unit in _UNITS:
        if word in parts:
            return unit
    return "1"


def parse_metrics_json(path: Path, stage: str, source: str) -> list[Metric]:
    """ORFS `<n>_<stage>.json`: flat {"stage__group__name": number}. Non-numeric values are skipped."""
    data = json.loads(path.read_text())
    out = []
    for key, value in data.items():
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        name = key.split("__", 1)[1] if key.startswith(stage + "__") else key
        out.append(Metric(name=name.replace("__", "."), value=float(value), unit=_unit(key),
                          fidelity=Fidelity.SIGNOFF_TOOL, source=source, stage=stage))
    return out


_CHIP_AREA = re.compile(r"Chip area for module '\\?(\S+)':\s*([0-9.]+)")
_SEQ_AREA = re.compile(r"of which used for sequential elements:\s*([0-9.]+)")
_CELL_ROW = re.compile(r"^\s+(\d+)\s+\S+\s+\d+\s+\S+\s+(\w+__\w+)\s*$")
_CELLS_TOTAL = re.compile(r"^\s+(\d+)\s+\S+\s+\d+\s+\S+\s+cells\s*$")


def parse_yosys_stat(path: Path, source: str = "Yosys stat") -> tuple[list[Metric], dict[str, int]]:
    """Yosys `stat -liberty` report: chip area, sequential area, cell count, and the per-cell-type histogram."""
    text = path.read_text()
    area = _CHIP_AREA.search(text)
    if not area:
        raise ValueError(f"{path.name}: no 'Chip area for module' line")
    metrics = [Metric(name="chip_area", value=float(area.group(2)), unit="um^2", fidelity=Fidelity.SIGNOFF_TOOL,
                      source=source, stage="synth")]
    if seq := _SEQ_AREA.search(text):
        metrics.append(Metric(name="sequential_area", value=float(seq.group(1)), unit="um^2",
                              fidelity=Fidelity.SIGNOFF_TOOL, source=source, stage="synth"))
    histogram: dict[str, int] = {}
    for line in text.splitlines():
        if m := _CELLS_TOTAL.match(line):
            metrics.append(Metric(name="cell_count", value=float(m.group(1)), unit="1",
                                  fidelity=Fidelity.SIGNOFF_TOOL, source=source, stage="synth"))
        elif m := _CELL_ROW.match(line):
            histogram[m.group(2)] = int(m.group(1))
    return metrics, histogram


def parse_yosys_check(path: Path) -> int:
    m = re.search(r"Found and reported (\d+) problems", path.read_text())
    if not m:
        raise ValueError(f"{path.name}: no 'Found and reported N problems' line")
    return int(m.group(1))


_VERSIONS = {"yosys": re.compile(r"^Yosys (\S+)", re.MULTILINE), "openroad": re.compile(r"^OpenROAD (\S+)", re.MULTILINE)}


def tool_versions(log_text: str) -> dict[str, str]:
    return {tool: m.group(1) for tool, rx in _VERSIONS.items() if (m := rx.search(log_text))}


def parse_drc_count(path: Path) -> int:
    """`6_drc_count.rpt`: ORFS writes the number of KLayout DRC markers as a single integer."""
    text = path.read_text().strip()
    if not text.isdigit():
        raise ValueError(f"{path.name}: expected one integer, got {text[:40]!r}")
    return int(text)


def parse_lvs_log(path: Path) -> bool:
    """KLayout LVS log: True only on its explicit match line; a missing line counts as a mismatch."""
    return "Congratulations! Netlists match." in path.read_text(errors="replace")
