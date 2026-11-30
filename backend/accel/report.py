"""PPA across generated arrays and the roofline for one array, from admitted runs only."""

from __future__ import annotations

import json
import math
from pathlib import Path

from backend.accel.mapping import WORKLOADS, map_gemm
from backend.gate.gate import check
from backend.store.index import find_runs
from backend.store.run import Manifest

FINISH_KEYS = {"timing.setup.ws": "setup_wns", "timing.hold.ws": "hold_wns", "design.instance.area": "cell_area",
               "design.instance.count": "instances", "power.total": "power", "design.die.area": "die_area",
               "design.instance.utilization": "utilization"}


def admitted_array_runs(repo: Path, include_unsigned: bool = False) -> dict[str, tuple[Manifest, dict]]:
    """Latest admitted run per generated design (design.json has a "generator" block).

    With include_unsigned, a finished run that reached `finish` but skipped DRC/LVS is used for a design that has no
    admitted run; callers must show it as not admitted.
    """
    out: dict[str, tuple[Manifest, dict]] = {}
    for folder in find_runs(repo / "runs").values():
        m = Manifest.model_validate_json((folder / "manifest.json").read_text())
        dj = repo / "designs" / m.design / "design.json"
        if m.finished_at is None or m.refusal is not None or not dj.exists():
            continue
        admitted = check(m) is None
        reached_finish = any(s.name == "finish" and s.status == "ok" for s in m.stages)
        if not admitted and not (include_unsigned and reached_finish and not any(s.name == "lvs" for s in m.stages)):
            continue
        design = json.loads(dj.read_text())
        if "generator" not in design:
            continue
        if m.design in out:
            prev = out[m.design][0]
            prev_admitted = check(prev) is None
            if prev_admitted != admitted:  # an admitted run always wins over an unsigned one
                if prev_admitted:
                    continue
            elif m.started_at <= prev.started_at:  # otherwise the latest wins
                continue
        out[m.design] = (m, design)
    return out


def compare(repo: Path) -> list[dict]:
    rows = []
    for name, (m, d) in admitted_array_runs(repo, include_unsigned=True).items():
        g = d["generator"]
        if not all(k in g for k in ("rows", "cols", "dataflow")):
            continue  # other generators (macro dose, accelerator v2 spaces) are not single systolic arrays
        finish = next(s for s in m.stages if s.name == "finish")
        metrics = {FINISH_KEYS[x.name]: x.model_dump() for x in finish.metrics if x.name in FINISH_KEYS}
        period = d["clock_period_ns"]
        wns = metrics["setup_wns"]["value"]
        verdict = check(m)
        met = wns >= 0 and metrics["hold_wns"]["value"] >= 0
        skipped = (m.parameters or {}).get("skipped_stages", "")
        if verdict is None:
            status = "admitted"
        elif met and skipped:
            status = f"timing closed; {skipped.upper().replace(',', ' and ')} not run, not admitted"
        else:
            status = f"not admitted: {verdict.code}"
        derived = {
            "clock_mhz": {"value": 1000 / period, "unit": "MHz", "fidelity": "signoff-tool",
                          "source": "constrained clock; OpenSTA setup and hold slack >= 0 after finish"},
            "fmax_mhz": {"value": 1000 / (period - wns), "unit": "MHz", "fidelity": "estimate",
                         "source": "1 / (period - setup WNS); not re-run at that clock"},
            "peak_gops": {"value": 2 * g["rows"] * g["cols"] * 1000 / period / 1000, "unit": "GOP/s",
                          "fidelity": "estimate", "source": "2 ops per MAC x PEs x constrained clock"},
        }
        if not met:
            derived["clock_mhz"]["source"] = "constrained clock; NOT met (negative setup or hold slack)"
        rows.append({"design": name, "run_id": m.run_id,
                     "admitted": verdict is None,
                     "status": status, "rows": g["rows"], "cols": g["cols"],
                     "pes": g["rows"] * g["cols"], "dataflow": g["dataflow"], "metrics": metrics, "derived": derived,
                     "flow_wall_s": round(sum(s.wall_s or 0 for s in m.stages), 1)})
    return sorted(rows, key=lambda r: r["pes"])


def roofline(repo: Path, design: str) -> dict:
    runs = admitted_array_runs(repo, include_unsigned=True)  # the roofline needs only a met clock (finish STA)
    if design not in runs:
        raise LookupError(f"no admitted or timing-closed run of {design}")
    _, d = runs[design]
    g = d["generator"]
    R, C, acc_bytes = g["rows"], g["cols"], math.ceil(g["acc_width"] / 8)
    f = 1e9 / d["clock_period_ns"]
    peak = 2 * R * C * f
    edge_bw = (R + C * acc_bytes) * f  # bytes/s the array edge can take in and give out each cycle
    points = []
    for wname, shapes in WORKLOADS.items():
        maps = [map_gemm(s, R, C, acc_bytes) for s in shapes]
        macs, cyc, byt = sum(x.shape.macs for x in maps), sum(x.cycles for x in maps), sum(x.bytes_moved for x in maps)
        points.append({"workload": wname, "gemms": len(maps), "macs": macs, "cycles": cyc, "bytes": byt,
                       "intensity": 2 * macs / byt, "achieved_ops": 2 * macs * f / cyc,
                       "utilization": macs / (cyc * R * C), "fidelity": "estimate"})
    return {"design": design, "rows": R, "cols": C, "clock_hz": f, "peak_ops": peak, "edge_bw_bytes": edge_bw,
            "ridge_intensity": peak / edge_bw, "fidelity": "estimate",
            "assumptions": "int8 operands in, accumulator-width partial sums out; each GEMM tile reloads its weights and "
                           "streams all of A; K-tile partial sums are added off-array; no overlap of load and compute; "
                           "softmax for attention runs off-array; clock is the constrained (met) clock",
            "points": points}
