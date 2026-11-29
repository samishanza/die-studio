# ruff: noqa
# One-off analysis for docs/solutions/2026-11-29-psm-via-snapping.md (reads chip-tdl data files read-only).
import glob, re, json
import numpy as np, scipy.sparse as sp, scipy.sparse.linalg as spla
from scipy.spatial import cKDTree
from pathlib import Path
from backend.parsers import pg_spice as P
LAY = {"met1": 0, "met2": 1, "met3": 2, "met4": 3, "met5": 4}
def solve_c(nodes, e, g, inj, src):
    n = len(nodes); u, v = e[:, 0], e[:, 1]
    G = sp.coo_matrix((np.r_[g, g, -g, -g], (np.r_[u, v, u, v], np.r_[u, v, v, u])), shape=(n, n)).tocsr()
    free = ~src; d = np.zeros(n)
    d[free] = spla.spsolve(G[free][:, free].tocsc(), inj[free])  # drop formulation: G d = i, d = 0 at sources
    return d
out = []
for R in sorted(glob.glob("runs/farmshare/macro-dose/2026*"), key=lambda r: r.split("-")[1]):
    name = Path(R).name; dn = name.split("-")[1]
    c = np.load(f"/Users/shanzasami/chip-tdl/data/pdn/macro-dose__{name}.npz")
    nodes, e, g, inj, src = c["nodes"], c["edges"], c["g"], c["inj"], c["src"]
    n = P.read(Path(R) / "die_pg/BUMPS/pg_VDD.sp"); v, _ = P.solve(n)
    psm = float(n.src_volts.max() - v.min())
    d0 = solve_c(nodes, e, g, inj, src)
    # E1: add macro current at nearest chip-tdl met4 node to the PSM macro terminal's met4 neighbour
    met4 = np.where(nodes[:, 0] == 3)[0]; t4 = cKDTree(nodes[met4, 1:])
    met1 = np.where(nodes[:, 0] == 0)[0]; t1 = cKDTree(nodes[met1, 1:])
    xy = lambda nm: (float(nm.split("_")[2]) / 1000, float(nm.split("_")[3]) / 1000)
    inj1 = inj.copy(); mac = 0.0
    for node, term, a in zip(n.sink_node, n.sink_term, n.sink_amps):
        if term.startswith("u_cim"):
            inj1[met4[t4.query(xy(n.names[node]))[1]]] += a; mac += a
    d1 = solve_c(nodes, e, g, inj1, src)
    # E2: all currents from PSM's sinks at their pin positions (nearest met1 node for cells, met4 for macros)
    inj2 = np.zeros(len(nodes))
    for node, term, a in zip(n.sink_node, n.sink_term, n.sink_amps):
        p = xy(n.names[node])
        k = met4[t4.query(p)[1]] if term.startswith("u_cim") else met1[t1.query(p)[1]]
        inj2[k] += a
    d2 = solve_c(nodes, e, g, inj2, src)
    r = dict(design=dn, psm_uV=psm * 1e6, chip_uV=d0.max() * 1e6, chip_saved_uV=float(c["drop"].max()) * 1e6,
             ratio_chip=d0.max() / psm, ratio_plus_macro=d1.max() / psm, ratio_psm_currents=d2.max() / psm,
             chip_I_mA=inj.sum() * 1e3, psm_I_mA=n.sink_amps.sum() * 1e3, macro_mA=mac * 1e3)
    out.append(r)
    print(" ".join(f"{k}={v:.4g}" if isinstance(v, float) else f"{k}={v}" for k, v in r.items()))
json.dump(out, open("runs/farmshare/macro-dose/mismatch_decomp.json", "w"), indent=1)

print("--- met2/met3 stack pieces")
for r in out:
    R = glob.glob(f"runs/farmshare/macro-dose/*{r['design']}-sky130")[0]; name = Path(R).name
    c = np.load(f"/Users/shanzasami/chip-tdl/data/pdn/macro-dose__{name}.npz")
    nodes, e, g, inj, src, kind, L = c["nodes"], c["edges"], c["g"].copy(), c["inj"], c["src"], c["kind"], c["length"]
    m = np.isin(kind, [1, 2])
    g2 = g.copy(); g2[m] = 1e9  # short the met2/met3 pieces: a via stack becomes one point, as in PSM
    d = solve_c(nodes, e, g2, inj, src)
    print(r["design"], f"len med {np.median(L[m]):.3g} max {L[m].max():.3g}", f"ratio {r['ratio_chip']:.4f} -> shorted {d.max()*1e6/r['psm_uV']:.4f}")

print("--- via4 snapped as PSM does")
res = []
for r in out:
    R = glob.glob(f"runs/farmshare/macro-dose/*{r['design']}-sky130")[0]; name = Path(R).name
    c = np.load(f"/Users/shanzasami/chip-tdl/data/pdn/macro-dose__{name}.npz")
    nodes, e, g, inj, src, kind = c["nodes"], c["edges"].copy(), c["g"], c["inj"], c["src"], c["kind"]
    n = P.read(Path(R) / "die_pg/BUMPS/pg_VDD.sp")
    pp = lambda nm: (nm.split("_")[1], float(nm.split("_")[2]) / 1000, float(nm.split("_")[3]) / 1000)
    psm4 = []
    for u, v in zip(n.r_u, n.r_v):
        a, b = pp(n.names[u]), pp(n.names[v])
        if {a[0], b[0]} == {"met4", "met5"}:
            m4 = a if a[0] == "met4" else b; m5 = b if a[0] == "met4" else a
            psm4.append((m4[1], m5[2], m4[2]))  # strap x, via y (met5 centreline), PSM's met4 node y
    psm4 = np.array(psm4)
    met4 = np.where(nodes[:, 0] == 3)[0]; t4 = cKDTree(nodes[met4, 1:])
    moved = miss = 0
    for i in np.where(kind == 8)[0]:
        end = 0 if nodes[e[i, 0], 0] == 3 else 1
        x, y = nodes[e[i, end], 1:]
        k = np.where((np.abs(psm4[:, 0] - x) < 1e-3) & (np.abs(psm4[:, 1] - y) < 1e-3))[0]
        if not len(k): miss += 1; continue
        dist, j = t4.query([x, psm4[k[0], 2]])
        if dist < 1e-3: e[i, end] = met4[j]; moved += 1
        else: miss += 1
    d = solve_c(nodes, e, g, inj, src)
    rr = d.max() * 1e6 / r["psm_uV"]; res.append(rr)
    print(r["design"], f"moved {moved} missing {miss}", f"ratio {r['ratio_chip']:.4f} -> via4 snapped {rr:.4f}")
print("range after", min(res), max(res))
