"""Educational global router: pattern routing, then negotiated-congestion maze routing on a 2D GCell grid.

Model: the core is cut into GCells (the size the DEF's GCELLGRID gives). Each boundary between neighbouring GCells has
a capacity: the routing tracks crossing it on layers whose preferred direction runs across it, times
(1 - layer adjustment). Layers come from the tech LEF (pitch, direction); all layers from met1 to met5 are used.

1. Every net's pins map to GCells (pin = cell centre). Multi-pin nets are split into two-pin connections by a
   Manhattan minimum spanning tree (Prim). No Steiner points, so trees are a little longer than optimal.
2. Pattern routing: each connection takes the less congested of its two L shapes.
3. Negotiation (PathFinder): connections crossing an over-full edge are ripped up and rerouted with A* inside a
   widened bounding box. Edge cost = 1 + history + penalty x overflow; history grows on edges that stay over-full,
   so nets learn to avoid contested edges. Stops when nothing overflows or after `max_iters`.

Wirelength = GCell edges used x GCell size (the same unit as a global router's estimate). Written from the
published methods (McMurchie and Ebeling 1995, PathFinder), no OpenROAD code.
"""

from __future__ import annotations

import heapq
import itertools
import re
import time
from dataclasses import dataclass, field

import numpy as np


@dataclass
class Grid:
    x0: float
    y0: float
    size: float
    nx: int
    ny: int
    cap_h: np.ndarray  # (ny, nx - 1): edge between (i, j) and (i + 1, j)
    cap_v: np.ndarray  # (ny - 1, nx)

    def cell(self, x: float, y: float) -> tuple[int, int]:
        return (min(max(int((x - self.x0) / self.size), 0), self.nx - 1),
                min(max(int((y - self.y0) / self.size), 0), self.ny - 1))


@dataclass
class Snapshot:
    label: str
    usage_h: np.ndarray
    usage_v: np.ndarray
    overflow: int
    wirelength: float


@dataclass
class Routing:
    grid: Grid
    paths: dict[str, list[list[tuple[int, int]]]]  # net -> GCell paths of its connections
    usage_h: np.ndarray
    usage_v: np.ndarray
    wirelength: float
    overflow: int
    snapshots: list[Snapshot]
    log: list[str]
    seconds: float = 0.0
    nets_routed: int = 0
    connections: int = 0

    def congestion(self) -> np.ndarray:
        """Per GCell: the worst usage / capacity of its four boundary edges (what a congestion map shows)."""
        g = self.grid
        out = np.zeros((g.ny, g.nx))
        uh = self.usage_h / np.maximum(g.cap_h, 1e-9)
        uv = self.usage_v / np.maximum(g.cap_v, 1e-9)
        out[:, :-1] = np.maximum(out[:, :-1], uh)
        out[:, 1:] = np.maximum(out[:, 1:], uh)
        out[:-1, :] = np.maximum(out[:-1, :], uv)
        out[1:, :] = np.maximum(out[1:, :], uv)
        return out


def layer_tracks(tlef_text: str, min_layer: str = "met1", max_layer: str = "met5") -> list[tuple[str, str, float]]:
    """(layer, direction, pitch) for the routing layers between min and max, from a tech LEF."""
    layers = []
    for m in re.finditer(r"^LAYER\s+(\S+)(.*?)^END\s+\1", tlef_text, re.DOTALL | re.MULTILINE):
        body = m.group(2)
        if not re.search(r"TYPE\s+ROUTING", body):
            continue
        d = re.search(r"DIRECTION\s+(\w+)", body).group(1)
        pitch = float(re.search(r"PITCH\s+([\d.]+)", body).group(1))
        layers.append((m.group(1), d, pitch))
    names = [x[0] for x in layers]
    return layers[names.index(min_layer):names.index(max_layer) + 1]


def make_grid(core: tuple[float, float, float, float], size: float, layers, adjustment: float = 0.5) -> Grid:
    x0, y0, x1, y1 = core
    nx, ny = max(1, int(np.ceil((x1 - x0) / size))), max(1, int(np.ceil((y1 - y0) / size)))
    h = sum(size / p for _, d, p in layers if d == "HORIZONTAL") * (1 - adjustment)
    v = sum(size / p for _, d, p in layers if d == "VERTICAL") * (1 - adjustment)
    # a horizontal wire crosses the vertical boundary between (i, j) and (i + 1, j): horizontal tracks count there
    return Grid(x0, y0, size, nx, ny, np.full((ny, nx - 1), np.floor(h)), np.full((ny - 1, nx), np.floor(v)))


def _mst(points: list[tuple[int, int]]) -> list[tuple[tuple[int, int], tuple[int, int]]]:
    pts = list(dict.fromkeys(points))
    if len(pts) < 2:
        return []
    in_tree = {pts[0]}
    best = {p: (abs(p[0] - pts[0][0]) + abs(p[1] - pts[0][1]), pts[0]) for p in pts[1:]}
    edges = []
    while best:
        p = min(best, key=lambda q: best[q][0])
        _, q = best.pop(p)
        edges.append((q, p))
        in_tree.add(p)
        for r in best:
            d = abs(r[0] - p[0]) + abs(r[1] - p[1])
            if d < best[r][0]:
                best[r] = (d, p)
    return edges


def _segments(path):
    """Edges of a GCell path as ('h', i, j) for (i, j)-(i+1, j) and ('v', i, j) for (i, j)-(i, j+1)."""
    for (a, b), (c, d) in itertools.pairwise(path):
        if b == d:
            yield ("h", min(a, c), b)
        else:
            yield ("v", a, min(b, d))


def _l_path(s, t, corner_first_x: bool):
    (x1, y1), (x2, y2) = s, t
    path = [s]
    sx = 1 if x2 >= x1 else -1
    sy = 1 if y2 >= y1 else -1
    if corner_first_x:
        path += [(x, y1) for x in range(x1 + sx, x2 + sx, sx)] if x1 != x2 else []
        path += [(x2, y) for y in range(y1 + sy, y2 + sy, sy)] if y1 != y2 else []
    else:
        path += [(x1, y) for y in range(y1 + sy, y2 + sy, sy)] if y1 != y2 else []
        path += [(x, y2) for x in range(x1 + sx, x2 + sx, sx)] if x1 != x2 else []
    return path


@dataclass
class _State:
    grid: Grid
    use_h: np.ndarray
    use_v: np.ndarray
    hist_h: np.ndarray
    hist_v: np.ndarray
    penalty: float = 1.0
    conns: list = field(default_factory=list)  # [net, s, t, path]

    def cost(self, kind, i, j):
        if kind == "h":
            u, c, h = self.use_h[j, i], self.grid.cap_h[j, i], self.hist_h[j, i]
        else:
            u, c, h = self.use_v[j, i], self.grid.cap_v[j, i], self.hist_v[j, i]
        over = max(0.0, u + 1 - c)
        return (1.0 + h) * (1.0 + self.penalty * over)

    def add(self, path, sign):
        for kind, i, j in _segments(path):
            (self.use_h if kind == "h" else self.use_v)[j, i] += sign


def _astar(st: _State, s, t, margin: int):
    g = st.grid
    xlo, xhi = max(min(s[0], t[0]) - margin, 0), min(max(s[0], t[0]) + margin, g.nx - 1)
    ylo, yhi = max(min(s[1], t[1]) - margin, 0), min(max(s[1], t[1]) + margin, g.ny - 1)
    dist = {s: 0.0}
    prev = {}
    heap = [(abs(s[0] - t[0]) + abs(s[1] - t[1]), 0.0, s)]
    while heap:
        _, d, u = heapq.heappop(heap)
        if u == t:
            break
        if d > dist.get(u, np.inf):
            continue
        x, y = u
        for v, kind, i, j in (((x + 1, y), "h", x, y), ((x - 1, y), "h", x - 1, y),
                              ((x, y + 1), "v", x, y), ((x, y - 1), "v", x, y - 1)):
            if not (xlo <= v[0] <= xhi and ylo <= v[1] <= yhi):
                continue
            nd = d + st.cost(kind, i, j)
            if nd < dist.get(v, np.inf):
                dist[v] = nd
                prev[v] = u
                heapq.heappush(heap, (nd + abs(v[0] - t[0]) + abs(v[1] - t[1]), nd, v))
    path = [t]
    while path[-1] != s:
        path.append(prev[path[-1]])
    return path[::-1]


def route(grid: Grid, nets: dict[str, list[tuple[float, float]]], max_iters: int = 30,
          snapshot_every: int = 1) -> Routing:
    t0 = time.time()
    st = _State(grid, np.zeros_like(grid.cap_h), np.zeros_like(grid.cap_v), np.zeros_like(grid.cap_h),
                np.zeros_like(grid.cap_v))
    for net, pins in nets.items():
        for s, t in _mst([grid.cell(x, y) for x, y in pins]):
            st.conns.append([net, s, t, None])
    # 1. pattern routing
    for c in st.conns:
        _, s, t, _ = c
        options = [_l_path(s, t, True), _l_path(s, t, False)]
        costs = [sum(st.cost(*e) for e in _segments(p)) for p in options]
        c[3] = options[int(np.argmin(costs))]
        st.add(c[3], +1)

    def over():
        return int(np.maximum(st.use_h - grid.cap_h, 0).sum() + np.maximum(st.use_v - grid.cap_v, 0).sum())

    def wl():
        return float(st.use_h.sum() + st.use_v.sum()) * grid.size

    snaps = [Snapshot("pattern", st.use_h.copy(), st.use_v.copy(), over(), wl())]
    log = [f"pattern routing: wirelength {wl():.0f} um, overflow {over()}"]
    # 2. negotiation
    for it in range(max_iters):
        if over() == 0:
            break
        st.hist_h += np.maximum(st.use_h - grid.cap_h, 0) * 0.5
        st.hist_v += np.maximum(st.use_v - grid.cap_v, 0) * 0.5
        st.penalty *= 1.5
        bad_h = st.use_h > grid.cap_h
        bad_v = st.use_v > grid.cap_v
        rerouted = 0
        for c in st.conns:
            if any((bad_h[j, i] if k == "h" else bad_v[j, i]) for k, i, j in _segments(c[3])):
                st.add(c[3], -1)
                c[3] = _astar(st, c[1], c[2], margin=2 + it)
                st.add(c[3], +1)
                rerouted += 1
        if (it + 1) % snapshot_every == 0:
            snaps.append(Snapshot(f"negotiation {it + 1}", st.use_h.copy(), st.use_v.copy(), over(), wl()))
        log.append(f"negotiation {it + 1}: rerouted {rerouted} connections, wirelength {wl():.0f} um, "
                   f"overflow {over()}")
    paths: dict[str, list] = {}
    for net, _, _, p in st.conns:
        paths.setdefault(net, []).append(p)
    return Routing(grid, paths, st.use_h, st.use_v, wl(), over(), snaps, log, time.time() - t0, len(nets),
                   len(st.conns))


def nets_from_design(nl, d, macros) -> dict[str, list[tuple[float, float]]]:
    """Pin positions (cell centres, IO pin locations) of every net with two or more distinct points."""
    comp = d.components
    io = {p.net: (p.x, p.y) for p in d.pins if p.x is not None}
    out = {}
    for net, conns in nl.nets().items():
        pts = []
        for inst, _pin in conns:
            if inst == "":
                if net in io:
                    pts.append(io[net])
            elif inst in comp and comp[inst].macro in macros:
                c, m = comp[inst], macros[comp[inst].macro]
                pts.append((c.x + m.width / 2, c.y + m.height / 2))
        if len(set(pts)) >= 2:
            out[net] = pts
    return out
