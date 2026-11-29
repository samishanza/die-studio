"""b1 candidates for macro dose v2 (design note section 4): design folders `designs/dv2k_<set>_<nnn>` that run synth and
floorplan only (`die fs-run ... --until floorplan --skip drc,lvs`) and write the as-built grid to `2_pdn.def`
(`--pdn-def`). b1 is then computed from that DEF with chip-tdl's rule (read-only CLI). Placement seed and density do
not change the PDN, so they are drawn later, per selected layout.

Every candidate uses the C1 pick PDN (met4 and met5 1.6 um at 400 um). The plan for each set is written to
`designs/dv2k_<set>.json` before anything runs.

    python -m generators.macro_dose_v2_candidates --set pilot
    python -m generators.macro_dose_v2_candidates --set main --seed 0
"""

from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path

import numpy as np

from generators import macro_dose_v2 as G

PDN = {"m4": (1.6, 400.0), "m5": (1.6, 400.0)}
PERIOD = 10.0  # irrelevant to b1; candidates stop after floorplan
# VDD met4 stripes of the pick grid (x, y0, y1 in um) and met5 crossings, read from the q4 k0 final DEF
VDD_M4_X = (410.12, 810.12)
VDD_M4_Y = (13.36, 1188.88)
VDD_M5_Y = (410.88, 810.88)
MARGIN = 5.0  # cuts stay this far from met5 crossings and strap ends, so no met4-met5 via is removed


def spans() -> list[tuple[float, float]]:
    ys = [VDD_M4_Y[0], *VDD_M5_Y, VDD_M4_Y[1]]
    return [(ys[i] + MARGIN, ys[i + 1] - MARGIN) for i in range(len(ys) - 1)]


def random_srams(rng: np.random.Generator, k: int, tries: int = 20000) -> list[tuple[float, float]]:
    for _ in range(tries):
        pts = [G.snap(rng.uniform(G.CORE[0], G.CORE[2] - G.SRAM_W - 1.0), rng.uniform(G.CORE[1], G.CORE[3] - G.SRAM_H - 3.0))
               for _ in range(k)]
        try:
            G.check([(x, y, G.SRAM_W, G.SRAM_H) for x, y in pts])
            return pts
        except ValueError:
            continue
    raise RuntimeError(f"no legal placement of {k} SRAMs in {tries} draws")


def random_cuts(rng: np.random.Generator, n: int) -> list[tuple[float, float, float]]:
    """n non-overlapping cut intervals (x, y0, y1) on the VDD met4 stripes, each inside one span."""
    slots = [(x, a, b) for x in VDD_M4_X for a, b in spans()]
    pick = rng.choice(len(slots), size=min(n, len(slots)), replace=False)
    out = []
    for i in sorted(pick):
        x, a, b = slots[i]
        length = rng.uniform(10.0, b - a)
        y0 = rng.uniform(a, b - length)
        out.append((x, round(y0, 2), round(y0 + length, 2)))
    return out


def crossing_cuts(rng: np.random.Generator) -> list[tuple[float, float, float]]:
    """One cut through a met5 crossing (it removes that met4-met5 via); kept only if the grid stays connected (b0 = 1
    here, PSM's connectivity check in the full run)."""
    x = float(rng.choice(VDD_M4_X))
    yc = float(rng.choice(VDD_M5_Y))
    lo, hi = rng.uniform(10.0, 390.0, 2)
    return [(x, round(max(VDD_M4_Y[0] + MARGIN, yc - lo), 2), round(min(VDD_M4_Y[1] - MARGIN, yc + hi), 2))]


def plan(which: str, seed: int) -> list[dict]:
    rng = np.random.default_rng(seed)
    four = [(19.78, 19.04), (690.0, 19.04), (19.78, 772.48), (690.0, 772.48)]
    c: list[dict] = []
    if which == "pilot":
        c += [{"kind": "replica", "of": "dv2c_q4_k0", "srams": [], "cuts": [], **PDN},
              {"kind": "replica", "of": "dv2c_q4_k4", "srams": four, "cuts": [], **PDN},
              {"kind": "replica", "of": "dv2c_q3_k4", "srams": four, "cuts": [], "m4": (1.6, 200.0),
               "m5": (1.6, 400.0)},
              {"kind": "k1", "srams": [G.snap(10, 10)], "cuts": [], **PDN},
              {"kind": "k1", "srams": [G.snap(360, 400)], "cuts": [], **PDN},
              {"kind": "cut", "srams": [], "cuts": [(VDD_M4_X[0], 420.0, 800.0)], **PDN},
              {"kind": "cut", "srams": [], "cuts": [(VDD_M4_X[0], 420.0, 600.0), (VDD_M4_X[1], 100.0, 300.0)],
               **PDN}]
        return c
    if which == "armc":
        # arm (c) search: combinations of single-SRAM positions that gave b1 = 0 in the main set (core edges)
        bl, bm, br = (10.12, 10.88), (309.58, 10.88), (709.32, 10.88)
        ml, mr = (10.12, 342.72), (709.32, 342.72)
        tl, tr = (10.12, 788.8), (709.32, 788.8)
        combos = [[bl, br], [bl, tl], [br, tr], [tl, tr], [bl, tr], [br, tl], [ml, mr], [bl, mr], [ml, br],
                  [bm, tl], [bm, tr], [bl, br, tl], [bl, br, tr], [bl, tl, tr], [br, tl, tr], [bm, tl, tr],
                  [bl, br, ml], [bl, br, mr]]
        legal = []
        for s in combos:
            try:
                G.check([(x, y, G.SRAM_W, G.SRAM_H) for x, y in s])
                legal.append(s)
            except ValueError:
                continue
        return [{"kind": f"c{len(s)}", "srams": s, "cuts": [], **PDN} for s in legal]
    xs = np.linspace(G.CORE[0], G.CORE[2] - G.SRAM_W - 1.0, 8)
    ys = np.linspace(G.CORE[1], G.CORE[3] - G.SRAM_H - 3.0, 8)
    c += [{"kind": "k1", "srams": [G.snap(x, y)], "cuts": [], **PDN} for y in ys for x in xs]
    for k, n in ((1, 10), (2, 25), (3, 10), (4, 25)):
        c += [{"kind": f"k{k}", "srams": random_srams(rng, k), "cuts": [], **PDN} for _ in range(n)]
    c += [{"kind": "cut", "srams": [], "cuts": random_cuts(rng, int(rng.integers(1, 7))), **PDN} for _ in range(30)]
    c += [{"kind": "cut_cross", "srams": [], "cuts": crossing_cuts(rng), **PDN} for _ in range(10)]
    return c


def main() -> None:
    p = argparse.ArgumentParser(prog="python -m generators.macro_dose_v2_candidates")
    p.add_argument("--set", required=True)
    p.add_argument("--seed", type=int, default=0)
    a = p.parse_args()
    cands = plan(a.set, a.seed)
    out = G.REPO / "designs" / f"dv2k_{a.set}.json"
    if out.exists():
        raise FileExistsError(f"{out} exists; a candidate set is never rewritten")
    for i, c in enumerate(cands):
        c["name"] = f"dv2k_{a.set}_{i:03d}"
        cuts = None
        if c["cuts"]:
            f = Path(tempfile.mkdtemp()) / "cuts.txt"
            f.write_text("".join(f"{round(x * 1000)} {round(y0 * 1000)} {round(y1 * 1000)}\n"
                                 for x, y0, y1 in c["cuts"]))
            cuts = f
        G.write(c["name"], c["srams"], [], period_ns=PERIOD, m4=tuple(c["m4"]), m5=tuple(c["m5"]), density=0.6,
                seed=0, arm="cand", cuts=cuts, note=f"b1 candidate ({c['kind']})", pdn_def=True)
    out.write_text(json.dumps({"set": a.set, "seed": a.seed, "candidates": cands}, indent=1) + "\n")
    print(f"{len(cands)} candidates -> designs/dv2k_{a.set}_*, plan {out.relative_to(G.REPO)}")


if __name__ == "__main__":
    main()
