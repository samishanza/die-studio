# ruff: noqa
# Node-by-node comparison of chip-tdl's v1 network (data/pdn/*.npz, read-only) with PSM's exported network
# (pg_VDD.sp) for the same run. Reports source sets, matched-edge resistances, via attachment and current attachment.
import json, sys
import numpy as np, scipy.sparse as sp, scipy.sparse.linalg as spla
from scipy.spatial import cKDTree
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backend.parsers import pg_spice as P
LAYN = {"met1": 0, "met2": 1, "met3": 2, "met4": 3, "met5": 4}

def run(name):
    c = np.load(f"/Users/shanzasami/chip-tdl/data/pdn/macro-dose__{name}.npz")
    cn, ce, cg, ck, cinj, csrc = c["nodes"], c["edges"], c["g"], c["kind"], c["inj"], c["src"]
    cd = c["drop"]
    n = P.read(Path(f"runs/farmshare/macro-dose/{name}/die_pg/BUMPS/pg_VDD.sp")); v, cur = P.solve(n)
    pd = n.src_volts.max() - v
    xy = [P.node_xy(s) for s in n.names]
    grid = np.array([s.startswith("Node_") for s in n.names])
    pl = np.array([LAYN.get(t[0], -1) if t else -1 for t in xy]); px = np.array([t[1] / 1000 for t in xy]); py = np.array([t[2] / 1000 for t in xy])
    out = {"run": name, "psm_worst_mV": float(pd.max() * 1e3), "chip_worst_mV": float(cd.max() * 1e3),
           "ratio": float(cd.max() / pd.max())}
    # 1. node matching on (layer, x, y)
    key = lambda l, x, y: (int(l), round(x * 1000), round(y * 1000))
    pidx = {key(pl[i], px[i], py[i]): i for i in np.where(grid)[0]}
    cm = np.array([pidx.get(key(*cn[i]), -1) for i in range(len(cn))])
    out["nodes"] = {"chip": len(cn), "psm_grid": int(grid.sum()), "chip_matched": int((cm >= 0).sum()),
                    "chip_matched_by_layer": {f"met{l+1}": [int(((cn[:, 0] == l) & (cm >= 0)).sum()), int((cn[:, 0] == l).sum())] for l in range(5)}}
    ok = cm >= 0
    dd = cd[ok] - pd[cm[ok]]
    out["matched_node_drop_diff_uV"] = {"mean": float(dd.mean() * 1e6), "max": float(dd.max() * 1e6), "min": float(dd.min() * 1e6)}
    # 2. sources
    ps = {key(pl[i], px[i], py[i]) for i in n.src_node}; cs = {key(*cn[i]) for i in np.where(csrc)[0]}
    out["sources"] = {"chip": len(cs), "psm": len(ps), "common": len(cs & ps), "chip_only": len(cs - ps), "psm_only": len(ps - cs),
                      "psm_volts": sorted(set(np.round(n.src_volts, 6).tolist()))}
    # 3. resistances on edges whose ends both matched (same layers, same endpoints)
    pe = {}
    for u, w, o in zip(n.r_u, n.r_v, n.ohms):
        pe[(min(u, w), max(u, w))] = o
    rows = {}
    for (a, b), g, k in zip(ce, cg, ck):
        if cm[a] < 0 or cm[b] < 0: continue
        o = pe.get((min(cm[a], cm[b]), max(cm[a], cm[b])))
        if o is None: continue
        r = rows.setdefault(int(k), [])
        r.append((1 / g, o))
    out["matched_edges"] = {}
    for k, r in sorted(rows.items()):
        r = np.array(r); rel = r[:, 0] / r[:, 1] - 1
        out["matched_edges"][("wire met%d" % (k + 1)) if k < 5 else ("via met%d-met%d" % (k - 4, k - 3))] = {
            "n": len(r), "chip_ohm_median": float(np.median(r[:, 0])), "psm_ohm_median": float(np.median(r[:, 1])),
            "max_rel_diff": float(np.abs(rel).max())}
    # 3b. vias: chip via edges whose endpoints are not both PSM nodes -> where PSM attached that via
    out["vias_unmatched"] = {}
    pv = {}
    for u, w, o in zip(n.r_u, n.r_v, n.ohms):
        if grid[u] and grid[w] and pl[u] != pl[w]:
            lo, hi = (u, w) if pl[u] < pl[w] else (w, u)
            pv.setdefault((int(pl[lo]), int(pl[hi])), []).append((px[lo], py[lo], px[hi], py[hi]))
    for k in range(5, 9):
        m = ck == k; lo, hi = k - 5, k - 4
        tot = int(m.sum()); miss = []
        P5 = np.array(pv.get((lo, hi), [])); tree = cKDTree(P5[:, 2:4]) if len(P5) else None
        for a, b in ce[m]:
            if cm[a] >= 0 and cm[b] >= 0 and pe.get((min(cm[a], cm[b]), max(cm[a], cm[b]))) is not None: continue
            top = b if cn[b, 0] == hi else a; bot = a if top == b else b
            if tree is None: miss.append(np.nan); continue
            dist, j = tree.query(cn[top, 1:]); 
            miss.append(float(np.hypot(P5[j, 0] - cn[bot, 1], P5[j, 1] - cn[bot, 2])) if dist < 0.01 else np.nan)
        miss = np.array(miss)
        out["vias_unmatched"][f"met{lo+1}-met{hi+1}"] = {"chip_vias": tot, "not_at_same_nodes_in_psm": len(miss),
            "psm_lower_end_displacement_um_median": float(np.nanmedian(miss)) if np.isfinite(miss).any() else None,
            "max": float(np.nanmax(miss)) if np.isfinite(miss).any() else None,
            "top_end_not_found": int(np.isnan(miss).sum())}
    # 4. current attachment: PSM sinks go to an ITerm node -> 1 mOhm -> met1 node at the same xy
    pin = np.zeros(len(n.names)); np.add.at(pin, n.sink_node, n.sink_amps)
    item = {i for i, s in enumerate(n.names) if s.startswith("ITermNode_")}
    attach = {}
    for u, w in zip(n.r_u, n.r_v):
        if u in item and grid[w]: attach[u] = w
        elif w in item and grid[u]: attach[w] = u
    pinj = np.zeros(len(n.names))
    for i in np.where(pin != 0)[0]:
        pinj[attach.get(i, i)] += pin[i]
    pin_on_grid = {key(pl[i], px[i], py[i]): pinj[i] for i in np.where(pinj != 0)[0] if grid[i]}
    cin = {key(*cn[i]): cinj[i] for i in np.where(cinj != 0)[0]}
    common = set(pin_on_grid) & set(cin)
    tot_p, tot_c = float(n.sink_amps.sum()), float(cinj.sum())
    off_grid = float(sum(pinj[i] for i in np.where(pinj != 0)[0] if not grid[i]))
    out["currents"] = {"total_psm_mA": tot_p * 1e3, "total_chip_mA": tot_c * 1e3,
        "psm_current_not_on_a_grid_node_mA": off_grid * 1e3,
        "attachment_nodes_psm": len(pin_on_grid), "attachment_nodes_chip": len(cin), "same_attachment_nodes": len(common),
        "current_at_same_nodes_frac_chip": float(sum(cin[k] for k in common) / tot_c),
        "abs_diff_at_same_nodes_frac": float(sum(abs(cin[k] - pin_on_grid[k]) for k in common) / tot_c)}
    # 5. worst node of each solve, and the diff there
    wc = int(np.argmax(cd)); wp = int(np.argmax(pd))
    out["worst"] = {"chip_node": cn[wc].tolist(), "chip_drop_uV": float(cd[wc] * 1e6),
                    "psm_at_same_node_uV": float(pd[cm[wc]] * 1e6) if cm[wc] >= 0 else None,
                    "psm_node": n.names[wp], "psm_drop_uV": float(pd[wp] * 1e6)}
    return out

res = [run(r) for r in sys.argv[1:]]
Path("runs/farmshare/macro-dose/mismatch_nodewise.json").write_text(json.dumps(res, indent=1))
print(json.dumps(res, indent=1))
