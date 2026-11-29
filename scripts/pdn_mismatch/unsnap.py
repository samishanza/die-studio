# ruff: noqa
# One-off analysis for docs/solutions/2026-11-29-psm-via-snapping.md (reads chip-tdl data files read-only).
import glob, json, numpy as np
from pathlib import Path
from collections import defaultdict
from backend.parsers import pg_spice as P
dec = {d["design"]: d for d in json.load(open("runs/farmshare/macro-dose/mismatch_decomp.json"))}
ORDER = ["li1", "met1", "met2", "met3", "met4", "met5"]
res = []
for R in sorted(glob.glob("runs/farmshare/macro-dose/2026*"), key=lambda r: r.split("-")[1]):
    dn = Path(R).name.split("-")[1]
    n = P.read(Path(R) / "die_pg/BUMPS/pg_VDD.sp")
    names = list(n.names); idx = dict(n.index)
    ru, rv, oh = list(n.r_u), list(n.r_v), list(n.ohms)
    def pp(i): t = names[i].split("_"); return t[1], int(t[2]), int(t[3])
    # wire pieces per (layer, line) for splitting
    pieces = defaultdict(list)
    for k in range(len(ru)):
        a, b = pp(ru[k]), pp(rv[k])
        if a[0] == b[0] and a[0] != "li1": pieces[a[0]].append(k)
    moved = 0; stats = defaultdict(int)
    for k in range(len(ru)):
        a, b = pp(ru[k]), pp(rv[k])
        if a[0] == b[0] or "li1" in (a[0], b[0]): continue
        lo, hi = (a, b) if ORDER.index(a[0]) < ORDER.index(b[0]) else (b, a)
        loi = ru[k] if lo is a else rv[k]
        true = (hi[1], hi[2]) if hi[0] != "met5" else (lo[1], hi[2])
        if (lo[1], lo[2]) == true: continue
        stats[(lo[0], hi[0])] += 1
        key = f"Node_{lo[0]}_{true[0]}_{true[1]}"
        if key not in idx:  # split the lower-layer piece that passes through the true point
            hit = None
            for p in pieces[lo[0]]:
                pa, pb = pp(ru[p]), pp(rv[p])
                if (pa[1] == pb[1] == true[0] and min(pa[2], pb[2]) < true[1] < max(pa[2], pb[2])) or \
                   (pa[2] == pb[2] == true[1] and min(pa[1], pb[1]) < true[0] < max(pa[1], pb[1])):
                    hit = p; break
            if hit is None: continue
            pa, pb = pp(ru[hit]), pp(rv[hit])
            L = abs(pa[1] - pb[1]) + abs(pa[2] - pb[2]); f = (abs(true[0] - pa[1]) + abs(true[1] - pa[2])) / L
            idx[key] = len(names); names.append(key); new = idx[key]
            u0, v0, r0 = ru[hit], rv[hit], oh[hit]
            rv[hit], oh[hit] = new, r0 * f
            ru.append(new); rv.append(v0); oh.append(r0 * (1 - f)); pieces[lo[0]].append(len(ru) - 1)
        tgt = idx[key]
        if ru[k] == loi: ru[k] = tgt
        else: rv[k] = tgt
        moved += 1
    m = P.PGNetwork(names, np.array(ru), np.array(rv), np.array(oh), n.sink_node, n.sink_amps, n.sink_term, n.src_node, n.src_volts)
    v, cur = P.solve(m); un = float(m.src_volts.max() - v.min()) * 1e6
    r = dec[dn]["chip_uV"] / un; res.append(r)
    print(dn, dict(stats), f"moved {moved}", f"PSM {dec[dn]['psm_uV']:.2f} -> unsnapped {un:.2f} uV; chip/PSM {dec[dn]['ratio_chip']:.4f} -> chip/unsnapped {r:.4f}")
print("chip/unsnapped range", round(min(res), 4), round(max(res), 4))
