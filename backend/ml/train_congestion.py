"""Train and compare the congestion predictors on every routed run with an extract step; write the results.

Split by design, so the test measures generalisation to designs the model never saw: ws4x4 and ws8x8 are test;
everything else (mac8 under many flow settings, array4x4) trains, with a fifth of the training runs held out for early
stopping. Output: explore/ml/congestion.json.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

from backend.ml.congestion import FEATURES, LOCATION, Net, Scaler, build_graph, gcell_scores, load_macros
from backend.store.index import find_runs

REPO = Path(__file__).resolve().parents[2]
TEST_DESIGNS = ("ws4x4", "ws8x8")


TRAIN_CAP = 60  # runs per training design, sampled with a fixed seed, so no one design dominates


def collect(repo: Path):
    macros = load_macros(repo / "backend/pdk/sky130hd")
    graphs = []
    found = {}
    for rid, folder in sorted(find_runs(repo / "runs").items()):
        ext = sorted((folder / "orfs" / "reports").glob("*/*/base/die_extract/heatmap_Routing.csv"))
        if ext:
            found.setdefault(ext[0].parent.parent.parent.name, []).append((rid, folder))
    keep = []
    for design, runs in sorted(found.items()):
        if design not in TEST_DESIGNS and len(runs) > TRAIN_CAP:
            pick = np.random.default_rng(0).choice(len(runs), TRAIN_CAP, replace=False)
            runs = [runs[i] for i in sorted(pick)]
        keep += runs
    for rid, folder in keep:
        base = sorted((folder / "orfs" / "results").glob("*/*/base"))
        ext = sorted((folder / "orfs" / "reports").glob("*/*/base/die_extract/heatmap_Routing.csv"))
        if not base or not ext or not (base[0] / "6_final.def").exists():
            continue
        design = base[0].parent.name
        if design == "ws16x16":
            continue  # 135k cells: too large for the NumPy model's memory budget here
        if design == "cim16x4":
            continue  # its macro is an estimated abstract with no layout: no real routing under it
        g = build_graph(f"{design}:{rid}", base[0] / "6_final.def", base[0] / "6_final.v", ext[0], macros)
        g.meta["design"] = design
        graphs.append(g)
    return graphs


def per_design(test, predict) -> dict:
    """Scores averaged over every run of each test design (each run is one placement of that design)."""
    out = {}
    for d in sorted({g.meta["design"] for g in test}):
        runs = [gcell_scores(g, predict(g)) for g in test if g.meta["design"] == d]
        out[d] = {k: float(np.mean([r[k] for r in runs])) for k in runs[0]} | {"runs": len(runs)}
    return out


def train_eval(graphs, seed: int = 0, epochs: int = 400, weight_decay: float = 1e-3, train_designs=None):
    rng = np.random.default_rng(seed)
    test = [g for g in graphs if g.meta["design"] in TEST_DESIGNS]
    pool = [g for g in graphs if g.meta["design"] not in TEST_DESIGNS
            and (train_designs is None or g.meta["design"] in train_designs)]
    idx = rng.permutation(len(pool))
    nval = max(1, len(pool) // 5)
    val = [pool[i] for i in idx[:nval]]
    train = [pool[i] for i in idx[nval:]]
    sc = Scaler([g.X for g in train])
    rows = []
    ri = FEATURES.index("rudy")
    a = np.concatenate([g.X[:, ri] for g in train])
    b = np.concatenate([g.y for g in train])
    coef = np.linalg.lstsq(np.column_stack([a, np.ones_like(a)]), b, rcond=None)[0]
    rows.append({"model": "RUDY (scaled, no learning)",
                 "test": per_design(test, lambda g: coef[0] * g.X[:, ri] + coef[1])})
    nolocs = [i for i, f in enumerate(FEATURES) if f not in LOCATION]
    for name, graph, cols in (("MLP, cell features", False, None), ("HGNN (hypergraph)", True, None),
                              ("HGNN without location features", True, nolocs)):
        def sel(X, c=cols):
            return X if c is None else X[:, c]
        net = Net(len(cols) if cols else len(FEATURES), graph=graph, seed=seed)
        best, best_p, state = np.inf, None, {}
        from backend.ml.congestion import _adam
        for t in range(1, epochs + 1):
            for g in train:
                _, gr = net.grads(g, sel(sc(g.X)), g.y)
                for k in ("W1", "W2", "w"):
                    gr[k] = gr[k] + weight_decay * net.p[k]
                _adam(net.p, gr, state, 2e-3, t)
            if t % 10 == 0:
                v = np.mean([np.mean((net.predict(g, sel(sc(g.X))) - g.y) ** 2) for g in val])
                if v < best:
                    best, best_p = v, {k: x.copy() for k, x in net.p.items()}
        net.p = best_p
        rows.append({"model": name, "val_mse": float(best),
                     "test": per_design(test, lambda g, n=net, f=sel: n.predict(g, f(sc(g.X))))})
    return {"train": sorted({g.meta["design"] for g in train}), "train_runs": len(train), "val_runs": len(val),
            "test": sorted({g.meta["design"] for g in test}), "test_runs": len(test), "rows": rows}


def main() -> int:
    graphs = collect(REPO)
    if not any(g.meta["design"] in TEST_DESIGNS for g in graphs):
        sys.exit("no test-design runs with an extract step")
    def three_seeds(train_designs=None):
        seeds = [train_eval(graphs, seed=s, train_designs=train_designs) for s in range(3)]
        res = seeds[0]
        for r, row in enumerate(res["rows"]):  # average the three seeds; keep the spread
            for d in res["test"]:
                for k in ("pearson", "spearman", "mae", "top10_hit"):
                    vals = [s["rows"][r]["test"][d][k] for s in seeds]
                    row["test"][d][k] = float(np.mean(vals))
                    row["test"][d][f"{k}_sd"] = float(np.std(vals))
        return res

    out = three_seeds()
    # the same test, trained only on the two designs of the first experiment, to separate the effect of more designs
    first = three_seeds(("mac8", "array4x4"))
    out["first_training_set"] = {"train": first["train"], "train_runs": first["train_runs"],
                                 "rows": [{"model": r["model"], "test": r["test"]} for r in first["rows"]]}
    out.update(fidelity="estimate", seeds=3,
               label_source=("OpenROAD 'Routing' heatmap = global-routing congestion (max H/V usage/capacity per "
                             "GCell, written by grt), dumped with gui::dump_heatmap from 6_final.odb"),
               notes=[
                   ("Test scores are averaged over every routed run of each test design (each run is a placement under "
                   "different flow settings)."),
                   ("ws2x2 and ws3x3 come from the same array generator as the ws4x4 and ws8x8 test designs: with them "
                   "in training, the test measures an unseen size of a seen design family, not an unseen design. "
                   "first_training_set (mac8 and array4x4 only) is the stricter test on the same runs."),
                   f"Training designs capped at {TRAIN_CAP} runs each, sampled with a fixed seed.",
               ])
    path = REPO / "explore" / "ml" / "congestion.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, indent=1))
    print(json.dumps({r["model"]: {d: round(r["test"][d]["pearson"], 3) for d in out["test"]} for r in out["rows"]}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
