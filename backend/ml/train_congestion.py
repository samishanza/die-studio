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


def collect(repo: Path):
    macros = load_macros(repo / "backend/pdk/sky130hd")
    graphs = []
    for rid, folder in sorted(find_runs(repo / "runs").items()):
        base = sorted((folder / "orfs" / "results").glob("*/*/base"))
        ext = sorted((folder / "orfs" / "reports").glob("*/*/base/die_extract/heatmap_Routing.csv"))
        if not base or not ext or not (base[0] / "6_final.def").exists():
            continue
        design = base[0].parent.name
        if design == "ws16x16":
            continue  # 135k cells: too large for the NumPy model's memory budget here
        g = build_graph(f"{design}:{rid}", base[0] / "6_final.def", base[0] / "6_final.v", ext[0], macros)
        g.meta["design"] = design
        graphs.append(g)
    return graphs


def train_eval(graphs, seed: int = 0, epochs: int = 400, weight_decay: float = 1e-3):
    rng = np.random.default_rng(seed)
    test = [g for g in graphs if g.meta["design"] in TEST_DESIGNS]
    pool = [g for g in graphs if g.meta["design"] not in TEST_DESIGNS]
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
                 "test": {g.meta["design"]: gcell_scores(g, coef[0] * g.X[:, ri] + coef[1]) for g in test}})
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
                     "test": {g.meta["design"]: gcell_scores(g, net.predict(g, sel(sc(g.X)))) for g in test}})
    return {"train": sorted({g.meta["design"] for g in train}), "train_runs": len(train), "val_runs": len(val),
            "test": [g.meta["design"] for g in test], "rows": rows}


def main() -> int:
    graphs = collect(REPO)
    if not any(g.meta["design"] in TEST_DESIGNS for g in graphs):
        sys.exit("no test-design runs with an extract step")
    seeds = [train_eval(graphs, seed=s) for s in range(3)]
    out = seeds[0]
    for r, row in enumerate(out["rows"]):  # average the three seeds; keep the spread
        for d in out["test"]:
            for k in ("pearson", "spearman", "mae", "top10_hit"):
                vals = [s["rows"][r]["test"][d][k] for s in seeds]
                row["test"][d][k] = float(np.mean(vals))
                row["test"][d][f"{k}_sd"] = float(np.std(vals))
    out.update(fidelity="estimate", seeds=3,
               label_source="Routing heatmap after detailed routing, gui::dump_heatmap",
               notes=[])
    path = REPO / "explore" / "ml" / "congestion.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, indent=1))
    print(json.dumps({r["model"]: {d: round(r["test"][d]["pearson"], 3) for d in out["test"]} for r in out["rows"]}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
