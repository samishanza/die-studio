"""Run each educational engine on a finished flow run and put its numbers beside the real tool's.

Every number is a Metric with a fidelity tag. Our engines' results are `educational`. Tool reports are
`signoff-tool`. A number we measure from tool output (e.g. the wirelength of OpenROAD's placement, or the timing of
the Yosys netlist through our STA) is also `educational`: the tool did not report it. Pre-route tool estimates are
`estimate`. Results are cached per run and parameters under runs/.cache/<run>/engines/.
"""

from __future__ import annotations

import csv
import json
import re
import time
from pathlib import Path

import numpy as np

from backend.engines import lef, liberty, netlist, placer, power, router, spef, sta, synth
from backend.model.metric import Fidelity, Metric
from backend.parsers.defparse import parse_def
from backend.parsers.extract import parse_heatmap, parse_power_groups

PDK = Path(__file__).resolve().parents[1] / "pdk" / "sky130hd"
LIB = PDK / "sky130_fd_sc_hd__tt_025C_1v80.lib.gz"
ENGINE_VERSION = 1  # bump to invalidate cached results when an engine changes

EDU, SIGN, EST = Fidelity.EDUCATIONAL, Fidelity.SIGNOFF_TOOL, Fidelity.ESTIMATE


def m(name, value, unit, fid, source, stage=None) -> dict:
    return Metric(name=name, value=float(value), unit=unit, fidelity=fid, source=source, stage=stage).model_dump()


class RunFiles:
    def __init__(self, folder: Path, cache: Path):
        self.folder = folder
        base = sorted((folder / "orfs" / "results").glob("*/*/base"))
        if not base or not (base[0] / "6_final.v").exists():
            raise FileNotFoundError("this run has no final netlist (it did not reach finish)")
        self.results = base[0]
        self.design = self.results.parent.name
        self.logs = next(iter(sorted((folder / "orfs" / "logs").glob(f"*/{self.design}/base"))), None)
        self.extract = next(iter(sorted((folder / "orfs" / "reports").glob(f"*/{self.design}/base/die_extract"))),
                            None)
        from backend.store.macros import designs_dir_for, estimated_macro
        macro = estimated_macro(self.design, designs_dir_for(folder))
        if macro:
            raise ValueError(f"{self.design} contains the estimated macro {macro}; the engines read only the "
                             "standard-cell library, so they would not compare like with like")
        self.cache = cache / folder.name / "engines"
        self.lib_cache = cache / "liberty"

    def report(self, name: str) -> dict:
        p = self.logs / name if self.logs else None
        if p is None or not p.exists():
            raise FileNotFoundError(f"{name} missing from this run")
        return json.loads(p.read_text())

    def lib(self):
        return liberty.load(LIB, self.lib_cache)

    def cached(self, key: str, compute):
        f = self.cache / f"{key}.v{ENGINE_VERSION}.json"
        if f.exists():
            return json.loads(f.read_text())
        t0 = time.time()
        out = compute()
        out["seconds"] = round(time.time() - t0, 2)
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(out))
        tmp.replace(f)
        return out


def _agree(ours: float, ref: float) -> float | None:
    return None if ref == 0 else (ours - ref) / abs(ref)


# --- STA ------------------------------------------------------------------------------------------------------------


def sta_compare(rf: RunFiles) -> dict:
    def compute():
        lib = rf.lib()
        nl = netlist.load(rf.results / "6_final.v")
        sdc = sta.parse_sdc((rf.results / "6_final.sdc").read_text())
        r = sta.analyse(nl, lib, spef.load(rf.results / "6_final.spef"), sdc)
        rep = rf.report("6_report.json")
        src = "Die Studio educational STA (NLDM + Elmore on the final SPEF)"
        ref_src = "OpenSTA via ORFS 6_report.json"
        out = {
            "design": rf.design, "period_ns": sdc.period,
            "ours": {"setup_wns": m("setup WNS", r.setup_wns, "ns", EDU, src),
                     "hold_wns": m("hold WNS", r.hold_wns, "ns", EDU, src),
                     "setup_tns": m("setup TNS", r.setup_tns, "ns", EDU, src)},
            "ref": {"setup_wns": m("setup WNS", rep["finish__timing__setup__ws"], "ns", SIGN, ref_src, "finish"),
                    "hold_wns": m("hold WNS", rep["finish__timing__hold__ws"], "ns", SIGN, ref_src, "finish"),
                    "setup_tns": m("setup TNS", rep["finish__timing__setup__tns"], "ns", SIGN, ref_src, "finish")},
            "assumptions": [
                "Driver sees the full net capacitance (no effective-capacitance reduction).",
                "Wire delay is Elmore through the SPEF RC tree; coupling capacitors grounded at full value.",
                "One corner, no on-chip variation: launch and capture use the same clock arrival.",
                "Recovery/removal checks and latches are not timed.",
            ],
        }
        out["agreement"] = {k: _agree(out["ours"][k]["value"], out["ref"][k]["value"])
                            for k in ("setup_wns", "hold_wns")}
        worst = min((e for e in r.endpoints if e.kind == "setup"), key=lambda e: e.slack)
        out["worst_path"] = {"endpoint": worst.pin, "slack": worst.slack, "required": worst.required,
                             "steps": r.path(worst.pin, 0 if worst.edge == "rise" else 1)}
        ends = sorted((e for e in r.endpoints if e.kind == "setup"), key=lambda e: e.slack)[:25]
        out["endpoints"] = [{"pin": e.pin, "edge": e.edge, "slack": e.slack, "arrival": e.arrival,
                             "required": e.required} for e in ends]
        if rf.extract and (rf.extract / "instance_slack.tsv").exists():
            ours = r.instance_slack()
            pts = []
            for row in csv.DictReader((rf.extract / "instance_slack.tsv").open(), delimiter="\t"):
                if row["slack_max_ns"] and row["instance"] in ours and np.isfinite(ours[row["instance"]][0]):
                    pts.append((float(row["slack_max_ns"]), ours[row["instance"]][0]))
            if pts:
                diffs = np.abs(np.array([b - a for a, b in pts]))
                step = max(1, len(pts) // 4000)
                out["scatter"] = {"ref": [round(a, 4) for a, _ in pts[::step]],
                                  "ours": [round(b, 4) for _, b in pts[::step]],
                                  "n": len(pts), "median_abs_ns": float(np.median(diffs)),
                                  "p95_abs_ns": float(np.percentile(diffs, 95)), "max_abs_ns": float(diffs.max())}
        return out

    return rf.cached("sta", compute)


# --- power ----------------------------------------------------------------------------------------------------------


def power_compare(rf: RunFiles, model: str = "zero_delay") -> dict:
    if model not in ("zero_delay", "najm"):
        raise ValueError("model must be zero_delay or najm")

    def compute():
        lib = rf.lib()
        nl = netlist.load(rf.results / "6_final.v")
        sdc = sta.parse_sdc((rf.results / "6_final.sdc").read_text())
        timing = sta.analyse(nl, lib, spef.load(rf.results / "6_final.spef"), sdc)
        p = power.analyse(nl, lib, sdc, timing, comb_model=model)
        src = f"Die Studio educational power ({model.replace('_', '-')} activity)"
        out = {"design": rf.design, "model": model, "groups": {}, "ref_groups": {}}
        for g, v in p.groups.items():
            out["groups"][g] = {k: m(f"{g} {k}", x, "W", EDU, src) for k, x in v.items()}
        out["total"] = m("total power", p.total, "W", EDU, src)
        if rf.extract and (rf.extract / "power.txt").exists():
            ref = parse_power_groups(rf.extract / "power.txt")
            for g in p.groups:
                out["ref_groups"][g] = {k: m(f"{g} {k}", x, "W", SIGN, "OpenSTA report_power") for k, x in ref[g].items()}
            out["ref_total"] = m("total power", ref["Total"]["total"], "W", SIGN, "OpenSTA report_power")
            out["agreement"] = {g: _agree(p.groups[g]["total"], ref[g]["total"]) for g in p.groups}
            out["agreement"]["Total"] = _agree(p.total, ref["Total"]["total"])
        top = sorted(p.instances, key=lambda r: -r.total)[:15]
        out["top"] = [{"name": r.name, "cell": r.cell, "group": r.group, "total_w": r.total} for r in top]
        out["assumptions"] = [
            "Inputs toggle 0.1 times per clock period with probability 0.5 of being 1; the clock toggles twice.",
            "Inputs of a gate are independent." + (
                " Zero-delay: all inputs change together at the clock edge (no glitches)." if model == "zero_delay"
                else " Najm's transition density: inputs change at different times, so glitches count."),
            "Flip-flop output toggles at most once a cycle: D(Q) = min(D(D), 2P(1-P)).",
        ]
        return out

    return rf.cached(f"power-{model}", compute)


# --- placement -------------------------------------------------------------------------------------------------------

MAX_PLACE_CELLS = 20_000


def _macros():
    return lef.load(PDK / "sky130_fd_sc_hd.tlef", PDK / "sky130_fd_sc_hd_merged.lef.gz")[0]


def placer_compare(rf: RunFiles) -> dict:
    def compute():
        nl = netlist.load(rf.results / "6_final.v")
        d = parse_def(rf.results / "6_final.def")
        sdc = sta.parse_sdc((rf.results / "6_final.sdc").read_text())
        prob, ref = placer.problem_from_design(nl, d, _macros(), sdc.clock_port)
        if len(prob.names) > MAX_PLACE_CELLS:
            raise ValueError(f"{len(prob.names)} cells: the educational placer is limited to {MAX_PLACE_CELLS}")
        pl = placer.place(prob)
        rx = np.array([ref[n][0] for n in prob.names])
        ry = np.array([ref[n][1] for n in prob.names])
        ref_h = placer.hpwl(prob, rx, ry)

        def r2(a):
            return [round(float(v), 2) for v in a]

        return {
            "design": rf.design, "core": prob.core, "row_height": prob.height, "width": r2(prob.width),
            "names": prob.names, "rows": len(prob.rows), "cells": len(prob.names), "nets": len(prob.nets),
            "blockages": prob.blockages, "io": [list(p) for p in prob.fixed_xy.tolist()],
            "snapshots": [{"label": s.label, "hpwl": s.hpwl, "overflow": s.overflow, "x": r2(s.x), "y": r2(s.y)}
                          for s in pl.snapshots],
            "ref_xy": {"x": r2(rx), "y": r2(ry)},
            "ours": m("HPWL", pl.hpwl, "um", EDU, "Die Studio educational placer"),
            "ref": m("HPWL", ref_h, "um", EDU, "Die Studio HPWL of OpenROAD's placement (6_final.def), "
                     "clock-tree cells excluded"),
            "ratio": pl.hpwl / ref_h if ref_h else None,
            "log": pl.log,
            "assumptions": ["Pins at cell centres; clock nets and clock-tree cells left out (built after placement).",
                            "OpenROAD's positions are after timing repair and detailed placement."],
        }

    return rf.cached("placer", compute)


# --- routing ---------------------------------------------------------------------------------------------------------


def router_compare(rf: RunFiles, adjustment: float = 0.5) -> dict:
    if not 0.0 <= adjustment < 0.95:
        raise ValueError("adjustment must be in [0, 0.95)")

    def compute():
        nl = netlist.load(rf.results / "6_final.v")
        def_path = rf.results / "6_final.def"
        d = parse_def(def_path)
        gc = re.search(r"GCELLGRID X \S+ DO \d+ STEP (\d+)", def_path.read_text())
        size = int(gc.group(1)) / d.dbu if gc else 6.9
        layers = router.layer_tracks((PDK / "sky130_fd_sc_hd.tlef").read_text())
        grid = router.make_grid(d.die, size, layers, adjustment)
        r = router.route(grid, router.nets_from_design(nl, d, _macros()))

        def cong(uh, uv):
            out = np.zeros((grid.ny, grid.nx))
            h = uh / np.maximum(grid.cap_h, 1e-9)
            v = uv / np.maximum(grid.cap_v, 1e-9)
            out[:, :-1] = np.maximum(out[:, :-1], h)
            out[:, 1:] = np.maximum(out[:, 1:], h)
            out[:-1, :] = np.maximum(out[:-1, :], v)
            out[1:, :] = np.maximum(out[1:, :], v)
            return [[round(float(x), 3) for x in row] for row in out]

        out = {
            "design": rf.design, "adjustment": adjustment,
            "grid": {"x0": grid.x0, "y0": grid.y0, "size": grid.size, "nx": grid.nx, "ny": grid.ny,
                     "cap_h": float(grid.cap_h.max()) if grid.cap_h.size else 0,
                     "cap_v": float(grid.cap_v.max()) if grid.cap_v.size else 0},
            "snapshots": [{"label": s.label, "overflow": s.overflow, "wirelength": s.wirelength,
                           "congestion": cong(s.usage_h, s.usage_v)} for s in r.snapshots],
            "ours": {"wirelength": m("wirelength", r.wirelength, "um", EDU, "Die Studio educational global router"),
                     "overflow": m("overflow", r.overflow, "edges", EDU, "Die Studio educational global router")},
            "nets": r.nets_routed, "connections": r.connections, "log": r.log,
            "assumptions": [(f"Edge capacity = tracks of met1-met5 in the crossing direction x (1 - {adjustment}); "
                            "0.5 is assumed as the ORFS default layer adjustment (unverified)."),
                            "Pins at cell centres; nets split by a minimum spanning tree (no Steiner points)."],
        }
        try:
            grt = rf.report("5_1_grt.json")
            out["ref_grt"] = m("wirelength", grt["globalroute__global_route__wirelength"], "um", EST,
                               "OpenROAD global route estimate (5_1_grt.json)", "grt")
            out["ref_routed"] = m("wirelength", rf.report("5_2_route.json")["detailedroute__route__wirelength"],
                                  "um", SIGN, "OpenROAD detailed route (5_2_route.json)", "route")
        except FileNotFoundError:
            pass
        if rf.extract and (rf.extract / "heatmap_Routing.csv").exists():
            hm = parse_heatmap(rf.extract / "heatmap_Routing.csv")
            c = r.congestion()
            ours = [c[grid.cell((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)[::-1]] for b in hm.bins]
            if len(ours) > 2 and np.std(ours) > 0:
                out["heatmap_correlation"] = float(np.corrcoef(ours, [b[4] for b in hm.bins])[0, 1])
        return out

    return rf.cached(f"router-{adjustment:.2f}", compute)


# --- synthesis -------------------------------------------------------------------------------------------------------


def synth_compare(rf: RunFiles, design_dir: Path, sources: list[str], top: str, adder: str = "prefix",
                  goal: str = "delay") -> dict:
    if adder not in ("ripple", "prefix") or goal not in ("area", "delay"):
        raise ValueError("adder must be ripple|prefix and goal area|delay")

    def compute():
        lib = rf.lib()
        ports, cells = synth.flatten(synth.read_rtl([design_dir / s for s in sources], top), top)
        d = synth.bitblast(ports, cells, adder=adder)
        mp = synth.tech_map(d, lib, goal=goal)
        bad = synth.check_mapping(d, mp, lib)
        sdc = sta.parse_sdc((rf.results / "1_synth.sdc").read_text())
        empty = spef.Spef(top, {})
        ours_t = sta.analyse(synth.to_netlist(d, mp, lib, top), lib, empty, sdc)
        abc = netlist.load(rf.results / "1_2_yosys.v")
        abc_t = sta.analyse(abc, lib, empty, sdc)
        abc_area = sum(lib.cells[i.cell].area for i in abc.instances.values())
        src = f"Die Studio synthesis ({adder} adders, {goal}-oriented mapping)"
        zw = "Die Studio STA, no wires (both netlists timed the same way)"
        return {
            "design": rf.design, "adder": adder, "goal": goal, "period_ns": sdc.period,
            "steps": mp.steps,
            "ours": {"cells": m("cells", sum(mp.cells.values()), "1", EDU, src),
                     "area": m("cell area", mp.area, "um^2", EDU, src),
                     "wns": m("setup WNS, no wires", ours_t.setup_wns, "ns", EDU, zw)},
            "ref": {"cells": m("cells", len(abc.instances), "1", SIGN, "Yosys + ABC netlist (1_2_yosys.v)", "synth"),
                    "area": m("cell area", abc_area, "um^2", SIGN, "Yosys + ABC netlist, Liberty areas", "synth"),
                    "wns": m("setup WNS, no wires", abc_t.setup_wns, "ns", EDU, zw)},
            "cell_mix": sorted(([k.split("__")[-1], v] for k, v in mp.cells.items()), key=lambda kv: -kv[1]),
            "ref_mix": sorted(([k.split("__")[-1], v] for k, v in _counts(abc).items()), key=lambda kv: -kv[1]),
            "equivalence": {"vectors": 256, "mismatches": bad,
                            "method": "random simulation of the mapped cells against the AND-inverter graph"},
            "assumptions": [("Yosys (amaranth-yosys build) parses the Verilog and lowers processes; everything after "
                            "is Die Studio's."), "Flip-flops map to dfxtp_1; enables and resets stay as logic.",
                            "Timing uses typical cell delays without wires, for both netlists."],
        }

    return rf.cached(f"synth-{adder}-{goal}", compute)


def _counts(nl) -> dict[str, int]:
    out: dict[str, int] = {}
    for i in nl.instances.values():
        out[i.cell] = out.get(i.cell, 0) + 1
    return out
