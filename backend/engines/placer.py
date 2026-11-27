"""Educational standard-cell placer: quadratic global placement, cell shifting, Tetris legalisation.

1. Global placement minimises squared wirelength with the Bound2Bound net model (each pin connects to the net's
   leftmost and rightmost pins, weight 2 / ((p - 1) |dx|)), solved with Jacobi-preconditioned conjugate gradient.
   IO pins and fixed cells (well taps) are anchors.
2. Spreading (FastPlace-style cell shifting): bins of about 4 x 4 rows; within each row of bins the boundaries move
   so that dense bins grow and sparse ones shrink, cells move with their bin, then the same in y. The shifted
   positions become anchors (pseudo-nets, weight rising each round) for the next quadratic solve. Stops when no bin
   is more than `target_density` full, or after `max_rounds`.
3. Legalisation (Tetris): cells in order of x go to the nearest free site in nearby rows, never over fixed cells.

Wirelength is half-perimeter (HPWL) over cell centres and IO pins, the same measure we apply to OpenROAD's result.
Snapshots of every round are kept for the animation. Written from the published methods (Spindler et al. 2008,
Viswanathan and Chu 2005, Hill's Tetris legaliser), no OpenROAD code.
"""

from __future__ import annotations

import time
from bisect import bisect_left
from dataclasses import dataclass, field

import numpy as np


@dataclass
class Problem:
    names: list[str]  # movable cells
    width: np.ndarray  # microns
    height: float  # row height
    nets: list[np.ndarray]  # per net: pin indices; >= 0 movable cell, < 0 fixed point -(k + 1)
    fixed_xy: np.ndarray  # (k, 2) fixed points (IO pins, fixed cell centres)
    core: tuple[float, float, float, float]  # x0, y0, x1, y1
    rows: list[tuple[float, float, float]]  # (y, x start, x end)
    site: float
    blockages: list[tuple[float, float, float, float]] = field(default_factory=list)  # fixed cells (x0, y0, x1, y1)


@dataclass
class Snapshot:
    label: str
    x: np.ndarray
    y: np.ndarray
    hpwl: float
    overflow: float


@dataclass
class Placement:
    x: np.ndarray  # cell centres
    y: np.ndarray
    hpwl: float
    snapshots: list[Snapshot]
    log: list[str]
    seconds: float


def hpwl(prob: Problem, x: np.ndarray, y: np.ndarray) -> float:
    total = 0.0
    for pins in prob.nets:
        xs = np.where(pins >= 0, x[np.maximum(pins, 0)], prob.fixed_xy[np.maximum(-pins - 1, 0), 0])
        ys = np.where(pins >= 0, y[np.maximum(pins, 0)], prob.fixed_xy[np.maximum(-pins - 1, 0), 1])
        total += xs.max() - xs.min() + ys.max() - ys.min()
    return float(total)


def _b2b_system(prob: Problem, pos: np.ndarray, fixed: np.ndarray, n: int):
    """Assemble the Bound2Bound system for one axis: off-diagonal (i, j, w), diagonal and right-hand side."""
    ii, jj, ww = [], [], []
    diag = np.zeros(n)
    rhs = np.zeros(n)
    eps = 1e-3
    for pins in prob.nets:
        p = len(pins)
        if p < 2:
            continue
        coords = np.where(pins >= 0, pos[np.maximum(pins, 0)], fixed[np.maximum(-pins - 1, 0)])
        lo, hi = int(np.argmin(coords)), int(np.argmax(coords))
        if lo == hi:
            hi = (lo + 1) % p
        for k in range(p):
            for b in (lo, hi):
                if k == b or (k == hi and b == lo):
                    continue
                w = 2.0 / ((p - 1) * max(abs(coords[k] - coords[b]), eps))
                a, c = pins[k], pins[b]
                if a >= 0 and c >= 0:
                    ii.append(a)
                    jj.append(c)
                    ww.append(w)
                    diag[a] += w
                    diag[c] += w
                elif a >= 0:
                    diag[a] += w
                    rhs[a] += w * fixed[-c - 1]
                elif c >= 0:
                    diag[c] += w
                    rhs[c] += w * fixed[-a - 1]
    return np.array(ii, dtype=np.int64), np.array(jj, dtype=np.int64), np.array(ww), diag, rhs


def _cg(ii, jj, ww, diag, rhs, x0, iters=200, tol=1e-6):
    """Solve (D - W) x = rhs, W symmetric off-diagonal given once per pair, by preconditioned conjugate gradient."""
    n = len(diag)

    def mat(v):
        out = diag * v
        out -= np.bincount(ii, ww * v[jj], minlength=n)
        out -= np.bincount(jj, ww * v[ii], minlength=n)
        return out

    x = x0.copy()
    r = rhs - mat(x)
    m = np.where(diag > 0, 1.0 / np.maximum(diag, 1e-12), 1.0)
    z = m * r
    p = z.copy()
    rz = r @ z
    norm = np.linalg.norm(rhs) or 1.0
    for _ in range(iters):
        ap = mat(p)
        alpha = rz / (p @ ap)
        x += alpha * p
        r -= alpha * ap
        if np.linalg.norm(r) < tol * norm:
            break
        z = m * r
        rz_new = r @ z
        p = z + (rz_new / rz) * p
        rz = rz_new
    return x


def _density(prob: Problem, x, y, nbx, nby):
    x0, y0, x1, y1 = prob.core
    bw, bh = (x1 - x0) / nbx, (y1 - y0) / nby
    bx = np.clip(((x - x0) / bw).astype(int), 0, nbx - 1)
    by = np.clip(((y - y0) / bh).astype(int), 0, nby - 1)
    area = np.zeros((nby, nbx))
    np.add.at(area, (by, bx), prob.width * prob.height)
    cap = np.full((nby, nbx), bw * bh)
    for bx0, by0, bx1, by1 in prob.blockages:  # fixed cells (small well taps) take capacity from their bin
        i = min(max(int(((bx0 + bx1) / 2 - x0) / bw), 0), nbx - 1)
        j = min(max(int(((by0 + by1) / 2 - y0) / bh), 0), nby - 1)
        cap[j, i] -= (bx1 - bx0) * (by1 - by0)
    return area, np.maximum(cap, 1e-9), bx, by, bw, bh


def _shift(coord, bins, nb, lo, size, util, delta=0.5):
    """FastPlace cell shifting along one axis for one strip of bins. Returns new coordinates."""
    bounds = lo + size * np.arange(nb + 1)
    new = bounds.copy()
    for i in range(1, nb):
        ui, uj = util[i - 1], util[i]
        new[i] = (bounds[i - 1] * (uj + delta) + bounds[i + 1] * (ui + delta)) / (ui + uj + 2 * delta)
    b = bins
    frac = (coord - bounds[b]) / size
    return new[b] + frac * (new[b + 1] - new[b])


def _spread(prob: Problem, x, y, nbx, nby, target):
    area, cap, bx, by, bw, bh = _density(prob, x, y, nbx, nby)
    util = np.maximum(area / cap, target)  # bins at or under the target density neither push nor pull
    nx, ny = x.copy(), y.copy()
    for j in range(nby):
        sel = by == j
        if sel.any():
            nx[sel] = _shift(x[sel], bx[sel], nbx, prob.core[0], bw, util[j])
    for i in range(nbx):
        sel = bx == i
        if sel.any():
            ny[sel] = _shift(y[sel], by[sel], nby, prob.core[1], bh, util[:, i])
    return nx, ny


def _bisect(prob: Problem, cells, x, y, region, ax, ay):
    """Recursive bisection inside a window: split the region in half along its longer side, give each half the
    cells (in coordinate order) whose area matches its share, recurse; small leaves spread cells evenly."""
    rx0, ry0, rx1, ry1 = region
    if len(cells) == 0:
        return
    if len(cells) <= 2 or (rx1 - rx0 < 2 * prob.height and ry1 - ry0 < 2 * prob.height):
        order = cells[np.argsort(x[cells])]
        k = len(order)
        ax[order] = rx0 + (np.arange(k) + 0.5) * (rx1 - rx0) / k
        ay[order] = np.clip(y[order], ry0, ry1)
        return
    horizontal = (rx1 - rx0) >= (ry1 - ry0)
    key = x[cells] if horizontal else y[cells]
    order = cells[np.argsort(key, kind="stable")]
    area = prob.width[order] * prob.height
    split = int(np.searchsorted(np.cumsum(area), area.sum() / 2))
    left, right = order[:split + 1], order[split + 1:]
    if horizontal:
        mid = (rx0 + rx1) / 2
        _bisect(prob, left, x, y, (rx0, ry0, mid, ry1), ax, ay)
        _bisect(prob, right, x, y, (mid, ry0, rx1, ry1), ax, ay)
    else:
        mid = (ry0 + ry1) / 2
        _bisect(prob, left, x, y, (rx0, ry0, rx1, mid), ax, ay)
        _bisect(prob, right, x, y, (rx0, mid, rx1, ry1), ax, ay)


def rough_legalise(prob: Problem, x, y, nbx, nby, target):
    """SimPL look-ahead legalisation: around each over-full bin, grow a window until the cells in it fit at the
    target density, then spread them inside the window by recursive bisection. Cells elsewhere stay put."""
    area, cap, bx, by, bw, bh = _density(prob, x, y, nbx, nby)
    ax, ay = x.copy(), y.copy()
    done = np.zeros((nby, nbx), dtype=bool)
    x0, y0 = prob.core[0], prob.core[1]
    for flat in np.argsort(-(area / cap), axis=None):
        j, i = divmod(int(flat), nbx)
        if done[j, i] or area[j, i] <= target * cap[j, i]:
            continue
        i0 = i1 = i
        j0 = j1 = j
        while True:
            a = area[j0:j1 + 1, i0:i1 + 1].sum()
            c = cap[j0:j1 + 1, i0:i1 + 1].sum()
            if a <= target * c or (i0 == 0 and j0 == 0 and i1 == nbx - 1 and j1 == nby - 1):
                break
            i0, j0, i1, j1 = max(i0 - 1, 0), max(j0 - 1, 0), min(i1 + 1, nbx - 1), min(j1 + 1, nby - 1)
        done[j0:j1 + 1, i0:i1 + 1] = True
        cells = np.nonzero((bx >= i0) & (bx <= i1) & (by >= j0) & (by <= j1))[0]
        _bisect(prob, cells, x, y, (x0 + i0 * bw, y0 + j0 * bh, x0 + (i1 + 1) * bw, y0 + (j1 + 1) * bh), ax, ay)
    return ax, ay


def overflow(prob: Problem, x, y, nbx, nby, target):
    area, cap, *_ = _density(prob, x, y, nbx, nby)
    return float(np.maximum(area - target * cap, 0).sum() / max(area.sum(), 1e-9))


def legalise(prob: Problem, x, y, search_rows: int = 6):
    """Tetris: each row is split by fixed cells into segments with a moving frontier; cells (sorted by left edge)
    go where they move least. Returns legal centres."""
    rows = sorted(prob.rows)
    row_y = [r[0] for r in rows]
    segs = []  # per row: list of [start, end, frontier]
    for ry, xs, xe in rows:
        blocks = sorted((b[0], b[2]) for b in prob.blockages if b[1] <= ry + 1e-6 < b[3])
        cur = xs
        row_segs = []
        for b0, b1 in blocks:
            if b0 > cur + 1e-9:
                row_segs.append([cur, b0, cur])
            cur = max(cur, b1)
        if xe > cur + 1e-9:
            row_segs.append([cur, xe, cur])
        segs.append(row_segs)
    lx, ly = np.empty_like(x), np.empty_like(y)
    order = np.argsort(x - prob.width / 2)
    snap = prob.site
    for c in order:
        w = prob.width[c]
        want_x = x[c] - w / 2
        want_y = y[c] - prob.height / 2
        r0 = min(max(bisect_left(row_y, want_y), 0), len(rows) - 1)
        best = None
        for r in range(max(0, r0 - search_rows), min(len(rows), r0 + search_rows + 1)):
            dy = abs(row_y[r] - want_y)
            if best and dy >= best[0]:
                continue
            for s in segs[r]:
                start = max(s[2], s[0] + round((want_x - s[0]) / snap) * snap) if want_x > s[2] else s[2]
                start = s[0] + np.ceil((start - s[0]) / snap - 1e-9) * snap
                if start + w > s[1] + 1e-9:
                    continue
                cost = abs(start - want_x) + dy
                if best is None or cost < best[0]:
                    best = (cost, r, s, start)
        if best is None:  # widen the search once before giving up
            for r in range(len(rows)):
                for s in segs[r]:
                    start = s[0] + np.ceil((s[2] - s[0]) / snap - 1e-9) * snap
                    if start + w <= s[1] + 1e-9:
                        cost = abs(start - want_x) + abs(row_y[r] - want_y)
                        if best is None or cost < best[0]:
                            best = (cost, r, s, start)
        if best is None:
            raise ValueError("legalisation failed: the core is too full")
        _, r, s, start = best
        s[2] = start + w
        lx[c] = start + w / 2
        ly[c] = row_y[r] + prob.height / 2
    return lx, ly


def _net_cost(prob, pins, x, y):
    xs = np.where(pins >= 0, x[np.maximum(pins, 0)], prob.fixed_xy[np.maximum(-pins - 1, 0), 0])
    ys = np.where(pins >= 0, y[np.maximum(pins, 0)], prob.fixed_xy[np.maximum(-pins - 1, 0), 1])
    return xs.max() - xs.min() + ys.max() - ys.min()


def detailed(prob: Problem, x, y, passes: int = 3, radius: float = 3.0):
    """Greedy detailed placement on a legal placement, keeping it legal:
    global swap: for each cell, find its optimal point (median of its nets' boxes without it) and try swapping with
    each same-width cell near that point; keep a swap only if total HPWL of the touched nets falls."""
    x, y = x.copy(), y.copy()
    cell_nets = [[] for _ in prob.names]
    for k, pins in enumerate(prob.nets):
        for c in pins[pins >= 0]:
            cell_nets[c].append(k)
    cell = prob.height * radius
    grid: dict[tuple[int, int], list[int]] = {}
    for c in range(len(x)):
        grid.setdefault((int(x[c] // cell), int(y[c] // cell)), []).append(c)
    gains = 0.0
    for _ in range(passes):
        moved = 0
        for c in range(len(x)):
            if not cell_nets[c]:
                continue
            lo_x, hi_x, lo_y, hi_y = [], [], [], []
            for k in cell_nets[c]:
                pins = prob.nets[k]
                others = pins[pins != c]
                xs = np.where(others >= 0, x[np.maximum(others, 0)], prob.fixed_xy[np.maximum(-others - 1, 0), 0])
                ys = np.where(others >= 0, y[np.maximum(others, 0)], prob.fixed_xy[np.maximum(-others - 1, 0), 1])
                lo_x.append(xs.min())
                hi_x.append(xs.max())
                lo_y.append(ys.min())
                hi_y.append(ys.max())
            tx = float(np.median(lo_x + hi_x))
            ty = float(np.median(lo_y + hi_y))
            gx, gy = int(tx // cell), int(ty // cell)
            best = None
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for o in grid.get((gx + dx, gy + dy), []):
                        if o == c or prob.width[o] != prob.width[c]:
                            continue
                        nets = set(cell_nets[c]) | set(cell_nets[o])
                        before = sum(_net_cost(prob, prob.nets[k], x, y) for k in nets)
                        x[c], x[o], y[c], y[o] = x[o], x[c], y[o], y[c]
                        after = sum(_net_cost(prob, prob.nets[k], x, y) for k in nets)
                        x[c], x[o], y[c], y[o] = x[o], x[c], y[o], y[c]
                        if after < before - 1e-9 and (best is None or before - after > best[0]):
                            best = (before - after, o)
            if best:
                g, o = best
                for q in (c, o):
                    grid[(int(x[q] // cell), int(y[q] // cell))].remove(q)
                x[c], x[o], y[c], y[o] = x[o], x[c], y[o], y[c]
                for q in (c, o):
                    grid.setdefault((int(x[q] // cell), int(y[q] // cell)), []).append(q)
                gains += g
                moved += 1
        if moved == 0:
            break
    return x, y


def place(prob: Problem, target_density: float = 0.6, max_rounds: int = 40, b2b_rounds: int = 5,
          seed: int = 0) -> Placement:
    t0 = time.time()
    n = len(prob.names)
    rng = np.random.default_rng(seed)
    x0, y0, x1, y1 = prob.core
    x = (x0 + x1) / 2 + rng.normal(0, (x1 - x0) * 0.01, n)
    y = (y0 + y1) / 2 + rng.normal(0, (y1 - y0) * 0.01, n)
    fx, fy = prob.fixed_xy[:, 0], prob.fixed_xy[:, 1]
    snaps, log = [], []
    nbx = nby = max(2, int(np.sqrt(n / 4)))

    def solve(x, y, ax=None, ay=None, alpha=0.0):
        for _ in range(b2b_rounds):
            sx = _b2b_system(prob, x, fx, n)
            sy = _b2b_system(prob, y, fy, n)
            if ax is not None:
                dx, dy = sx[3] + alpha, sy[3] + alpha
                x = _cg(sx[0], sx[1], sx[2], dx, sx[4] + alpha * ax, x)
                y = _cg(sy[0], sy[1], sy[2], dy, sy[4] + alpha * ay, y)
            else:
                x = _cg(*sx, x)
                y = _cg(*sy, y)
            x, y = np.clip(x, x0, x1), np.clip(y, y0, y1)
        return x, y

    x, y = solve(x, y)
    ov = overflow(prob, x, y, nbx, nby, target_density)
    snaps.append(Snapshot("quadratic", x.copy(), y.copy(), hpwl(prob, x, y), ov))
    log.append(f"initial quadratic placement: HPWL {snaps[-1].hpwl:.1f} um, overflow {ov:.1%}")
    alpha = 0.01
    ux, uy = x, y
    for k in range(max_rounds):
        ux, uy = rough_legalise(prob, x, y, nbx, nby, target_density)  # upper bound: spread
        upper = hpwl(prob, ux, uy)
        x, y = solve(x, y, ux, uy, alpha)  # lower bound: quadratic pulled toward the spread positions
        alpha *= 1.5
        ov = overflow(prob, ux, uy, nbx, nby, target_density)
        lower = hpwl(prob, x, y)
        snaps.append(Snapshot(f"round {k + 1}", ux.copy(), uy.copy(), upper, ov))
        log.append(f"round {k + 1}: spread HPWL {upper:.1f} um, quadratic HPWL {lower:.1f} um, overflow {ov:.1%}")
        if k > 2 and upper < 1.1 * lower:
            break
    x, y = ux, uy
    lx, ly = legalise(prob, x, y)
    h = hpwl(prob, lx, ly)
    snaps.append(Snapshot("legal", lx, ly, h, overflow(prob, lx, ly, nbx, nby, target_density)))
    log.append(f"legalised: HPWL {h:.1f} um")
    lx, ly = detailed(prob, lx, ly)
    h = hpwl(prob, lx, ly)
    snaps.append(Snapshot("detailed", lx, ly, h, overflow(prob, lx, ly, nbx, nby, target_density)))
    log.append(f"detailed (swaps): HPWL {h:.1f} um")
    return Placement(lx, ly, h, snaps, log, time.time() - t0)


def is_clock_net(name: str, clock_port: str) -> bool:
    """Clock nets are built by CTS after placement (ORFS names them clknet_*); they are not placement nets."""
    return name == clock_port or name.startswith("clknet_")


def problem_from_design(nl, d, macros, clock_port: str) -> tuple[Problem, dict[str, tuple[float, float]]]:
    """Build the placement problem for the logic cells of a routed design, and return OpenROAD's cell centres
    for the same cells. Clock-tree cells (only on clock nets) are left out: they did not exist at placement."""
    comp = d.components
    clock_only = set()
    for inst in nl.instances.values():
        nets = [n for n in inst.pins.values() if n]
        if nets and all(is_clock_net(n, clock_port) for n in nets) or inst.name.startswith(("clkload", "clkbuf")):
            clock_only.add(inst.name)
    names = [i for i in nl.instances if i not in clock_only and i in comp and comp[i].status != "FIXED"]
    index = {nm: k for k, nm in enumerate(names)}
    width = np.array([macros[nl.instances[nm].cell].width for nm in names])
    height = macros[nl.instances[names[0]].cell].height
    pins = {p.net: (p.x, p.y) for p in d.pins if p.x is not None}
    fixed_xy, fixed_index = [], {}
    nets = []
    for net, conns in nl.nets().items():
        if is_clock_net(net, clock_port):
            continue
        idx = []
        for inst, pin in conns:
            if inst == "":
                if net in pins:
                    if net not in fixed_index:
                        fixed_index[net] = len(fixed_xy)
                        fixed_xy.append(pins[net])
                    idx.append(-fixed_index[net] - 1)
            elif inst in index:
                idx.append(index[inst])
        if len(set(idx)) >= 2:
            nets.append(np.array(sorted(set(idx)), dtype=np.int64))
    rows = [(r.y, r.x, r.x + r.count * r.step) for r in d.rows]
    core = (min(r[1] for r in rows), min(r[0] for r in rows), max(r[2] for r in rows), max(r[0] for r in rows) + height)
    blockages = []
    for c in comp.values():
        if c.status == "FIXED" and c.macro in macros:
            m = macros[c.macro]
            blockages.append((c.x, c.y, c.x + m.width, c.y + m.height))
    ref = {}
    for nm in names:
        c = comp[nm]
        m = macros[c.macro]
        ref[nm] = (c.x + m.width / 2, c.y + m.height / 2)
    site = d.rows[0].step
    prob = Problem(names, width, height, nets, np.array(fixed_xy or [(0.0, 0.0)]), core, rows, site, blockages)
    return prob, ref
