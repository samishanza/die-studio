"""Readers for the files backend/flow/tcl/extract.tcl writes (OpenROAD/OpenSTA output). Data only."""

from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass
from pathlib import Path

# Which heatmaps are measurements of the design and which are models of it.
HEATMAP_FIDELITY = {
    "Placement": "signoff-tool",  # cell area per bin, from placement
    "Routing": "signoff-tool",  # global-route usage per bin
    "Pin": "signoff-tool",  # pin count per bin
    "Power": "signoff-tool",  # OpenSTA power per bin, with the flow's default switching activity
    "IRDrop": "signoff-tool",  # PDNSim static IR drop
    "RUDY": "estimate",  # Rectangular Uniform wire DensitY: a routing-demand estimate
}
_UNIT = re.compile(r"value \((.*)\)")


@dataclass
class Heatmap:
    name: str
    unit: str
    bins: list[tuple[float, float, float, float, float]]  # x0 y0 x1 y1 value, microns

    @property
    def fidelity(self) -> str:
        return HEATMAP_FIDELITY.get(self.name, "estimate")


def parse_heatmap(path: Path) -> Heatmap:
    rows = list(csv.reader(path.open()))
    if not rows or len(rows[0]) != 5 or not (m := _UNIT.match(rows[0][4])):
        raise ValueError(f"{path.name}: unexpected heatmap header {rows[:1]}")
    name = path.stem.removeprefix("heatmap_")
    return Heatmap(name, m.group(1), [tuple(float(x) for x in r) for r in rows[1:] if r])


def parse_instance_slack(path: Path) -> dict[str, tuple[float | None, float | None]]:
    out = {}
    for r in list(csv.reader(path.open(), delimiter="\t"))[1:]:
        if r:
            out[r[0]] = (float(r[1]) if r[1] else None, float(r[2]) if r[2] else None)
    return out


_POWER_ROW = re.compile(r"^\s*([0-9.eE+-]+)\s+([0-9.eE+-]+)\s+([0-9.eE+-]+)\s+([0-9.eE+-]+)\s+(\S+)\s*$")


def parse_instance_power(path: Path) -> dict[str, float]:
    """`report_power -instances`: total watts per instance (the 4th number on each row)."""
    out = {}
    for line in path.read_text().splitlines():
        if m := _POWER_ROW.match(line):
            out[m.group(5).replace("\\", "")] = float(m.group(4))
    return out


def parse_power_groups(path: Path) -> dict[str, dict[str, float]]:
    """`report_power`: internal, switching, leakage and total watts per group, including Total."""
    out = {}
    for line in path.read_text().splitlines():
        parts = line.split()
        if len(parts) >= 5 and parts[0] in ("Sequential", "Combinational", "Clock", "Macro", "Pad", "Total"):
            out[parts[0]] = dict(zip(("internal", "switching", "leakage", "total"), map(float, parts[1:5])))
    return out


_TEXT_SLACK = re.compile(r"^\s*(-?[0-9.]+)\s+slack \((MET|VIOLATED)\)", re.MULTILINE)
_TEXT_ENDS = re.compile(r"^Startpoint: (\S+).*?^Endpoint: (\S+)", re.MULTILINE | re.DOTALL)


def parse_paths(json_path: Path, text_path: Path | None = None) -> list[dict]:
    """Critical paths with each pin's position (um) and arrival (ns).

    The JSON report carries geometry; at default precision its slack has 3 significant digits, so when the text
    report is given (same paths, same order) its slack is used instead and the endpoints are checked to match.
    """
    checks = json.loads(json_path.read_text())["checks"]
    text_slack: list[float] | None = None
    if text_path is not None:
        text = text_path.read_text()
        ends = _TEXT_ENDS.findall(text)
        # the text report names the endpoint instance, the JSON its pin ("inst/D")
        json_ends = [(c["startpoint"], c["endpoint"].rsplit("/", 1)[0]) for c in checks]
        if json_ends != [(a, b.replace("\\", "")) for a, b in ends][: len(checks)]:
            raise ValueError("JSON and text timing reports list different paths")
        text_slack = [float(s) for s, _ in _TEXT_SLACK.findall(text)][:len(checks)]
    out = []
    for i, c in enumerate(checks):
        pins = [{"pin": p["pin"], "instance": p.get("instance", ""), "cell": p.get("cell", ""), "net": p.get("net"),
                 "x": p["x"] * 1e6, "y": p["y"] * 1e6, "arrival_ns": p["arrival"] * 1e9}
                for p in c["source_path"]]
        out.append({"startpoint": c["startpoint"], "endpoint": c["endpoint"], "type": c["path_type"],
                    "slack_ns": text_slack[i] if text_slack else c["slack"] * 1e9,
                    "arrival_ns": c["data_arrival_time"] * 1e9, "required_ns": c["required_time"] * 1e9,
                    "pins": pins})
    return out
