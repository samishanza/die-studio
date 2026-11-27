"""Two-tier 3D estimate by folding a routed 2D layout (fidelity: estimate).

Fold the die at x = fold: cells right of the fold go to a second tier, mirrored (x' = 2 fold - x) and bonded face
to face above the first. Every net with cells on both tiers needs at least one inter-tier bond. Wirelength is
re-measured as half-perimeter in the folded footprint (both tiers share the same x-y plane), and compared with the
2D half-perimeter of the same nets. This is the classic first-order 3D estimate: it keeps the 2D placement rather
than re-placing for 3D, ignores the bond's own resistance and capacitance, and treats the clock tree as rebuilt per
tier (clock nets are left out). Numbers it produces are tagged `estimate`.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from backend.engines import lef, netlist
from backend.parsers.defparse import parse_def


def fold(def_path: Path, netlist_path: Path, macros: dict, clock_port: str = "clk", fold_x: float | None = None) -> dict:
    d = parse_def(def_path)
    nl = netlist.load(netlist_path)
    x0, y0, x1, y1 = d.die
    f = (x0 + x1) / 2 if fold_x is None else fold_x
    comp = d.components
    pos, tier = {}, {}
    for name in nl.instances:
        c = comp.get(name)
        if c is None or c.macro not in macros:
            continue
        m = macros[c.macro]
        cx, cy = c.x + m.width / 2, c.y + m.height / 2
        tier[name] = int(cx > f)
        pos[name] = (cx if cx <= f else 2 * f - cx, cy, cx)
    io = {p.net: (p.x, p.y) for p in d.pins if p.x is not None}
    bonds, hp2d, hp3d, crossing, nets = [], 0.0, 0.0, 0, 0
    for net, conns in nl.nets().items():
        if net == clock_port or net.startswith("clknet_") or net in ("1'b0", "1'b1"):
            continue
        members = [i for i, _ in conns if i in pos]
        pts2, pts3, tiers = [], [], set()
        for i in members:
            fx, y, ox = pos[i]
            pts2.append((ox, y))
            pts3.append((fx, y))
            tiers.add(tier[i])
        if net in io:  # IO pins stay on the bottom tier, at their folded position
            px, py = io[net]
            pts2.append((px, py))
            pts3.append((px if px <= f else 2 * f - px, py))
            tiers.add(0)
        if len(pts2) < 2:
            continue
        nets += 1
        a2, a3 = np.array(pts2), np.array(pts3)
        hp2d += float(np.ptp(a2[:, 0]) + np.ptp(a2[:, 1]))
        hp3d += float(np.ptp(a3[:, 0]) + np.ptp(a3[:, 1]))
        if len(tiers) == 2:
            crossing += 1
            bonds.append([float(np.median(a3[:, 0])), float(np.median(a3[:, 1]))])
    foot = (f - x0) * (y1 - y0)
    return {
        "die": [x0, y0, x1, y1], "fold_x": f, "footprint_um2": foot, "footprint_2d_um2": (x1 - x0) * (y1 - y0),
        "cells": {"bottom": sum(1 for t in tier.values() if t == 0), "top": sum(1 for t in tier.values() if t == 1)},
        "nets": nets, "bonds": len(bonds), "bond_xy": bonds,
        "bond_density_per_mm2": len(bonds) / foot * 1e6 if foot else 0.0,
        "mean_bond_spacing_um": float(np.sqrt(foot / len(bonds))) if bonds else None,
        "hpwl_2d_um": hp2d, "hpwl_3d_um": hp3d, "wirelength_change": (hp3d - hp2d) / hp2d if hp2d else None,
        "fidelity": "estimate",
        "assumptions": [
            "Fold of the existing 2D placement at the die centre; no 3D-aware re-placement.",
            "Face-to-face bonding: the top tier is mirrored; one bond per net that has cells on both tiers.",
            "Bond resistance and capacitance ignored; clock nets left out (a clock tree is rebuilt per tier).",
            "IO pins stay on the bottom tier.",
        ],
    }


def macros_for(pdk: Path, extra_lefs: list[Path] = ()) -> dict:
    return lef.load(pdk / "sky130_fd_sc_hd.tlef", pdk / "sky130_fd_sc_hd_merged.lef.gz", *extra_lefs)[0]
