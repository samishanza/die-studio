"""Routing-congestion prediction from a placement: a small hypergraph neural network, with an ablation.

Graph: nodes are standard cells, hyperedges are nets. Label of a cell: OpenROAD's "Routing" heatmap value in the
GCell holding it: global-routing congestion, max of H/V usage over capacity in percent, written by the global router
and read from 6_final.odb (docs/research/2026-11-27-congestion-label-code-read.md). Features describe the
placement only, so the model can be asked before routing. Predictions are `estimate` fidelity.

Models compared:
- RUDY: the classic routing-demand estimate (each net spreads (w + h) / (w x h) of wire over its bounding box);
  no learning, scaled to the label by least squares on the training set.
- MLP: two hidden layers on each cell's own features (no connectivity).
- HGNN: two hypergraph convolutions, A = Dv^-1 H De^-1 H^T (average over a cell's nets of the average over each
  net's cells), with skip connections, then a linear read-out. Message passing lets a cell see the placement of
  everything it connects to.
- HGNN without location features: connectivity and cell size only, to show what the graph alone carries.

NumPy only, gradients written out by hand (checked numerically in the tests).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from backend.engines import lef, netlist
from backend.parsers.defparse import parse_def
from backend.parsers.extract import parse_heatmap

FEATURES = ("width", "pins", "fanout_mean", "gcell_density", "gcell_pin_density", "rudy", "rudy_smooth",
            "dist_centre", "core_util")
LOCATION = {"gcell_density", "gcell_pin_density", "rudy", "rudy_smooth", "dist_centre"}


@dataclass
class Graph:
    name: str
    X: np.ndarray  # (n, f) features, raw
    y: np.ndarray  # (n,) label in [0, ~1.5]: congestion / 100
    node_of: np.ndarray  # incidence: node index per entry
    edge_of: np.ndarray  # incidence: edge index per entry
    n_edges: int
    gcell: np.ndarray  # (n,) flat GCell index of each node, for GCell-level scoring
    meta: dict = field(default_factory=dict)

    def propagate(self, Z: np.ndarray) -> np.ndarray:
        """A Z: average over each node's nets of the mean of the net's member rows."""
        n = len(Z)
        de = np.bincount(self.edge_of, minlength=self.n_edges).astype(float)
        dv = np.bincount(self.node_of, minlength=n).astype(float)
        E = np.zeros((self.n_edges, Z.shape[1]))
        np.add.at(E, self.edge_of, Z[self.node_of])
        E /= np.maximum(de, 1)[:, None]
        out = np.zeros_like(Z)
        np.add.at(out, self.node_of, E[self.edge_of])
        return out / np.maximum(dv, 1)[:, None]

    def propagate_T(self, G: np.ndarray) -> np.ndarray:
        """A^T G (for back-propagation): A^T = H De^-1 H^T Dv^-1."""
        n = len(G)
        de = np.bincount(self.edge_of, minlength=self.n_edges).astype(float)
        dv = np.bincount(self.node_of, minlength=n).astype(float)
        Gs = G / np.maximum(dv, 1)[:, None]
        E = np.zeros((self.n_edges, G.shape[1]))
        np.add.at(E, self.edge_of, Gs[self.node_of])
        E /= np.maximum(de, 1)[:, None]
        out = np.zeros_like(G)
        np.add.at(out, self.node_of, E[self.edge_of])
        return out


def build_graph(name: str, def_path: Path, netlist_path: Path, heatmap_csv: Path, macros: dict,
                clock_port: str = "clk") -> Graph:
    d = parse_def(def_path)
    nl = netlist.load(netlist_path)
    hm = parse_heatmap(heatmap_csv)
    xs = sorted({b[0] for b in hm.bins})
    ys = sorted({b[1] for b in hm.bins})
    size = hm.bins[0][2] - hm.bins[0][0]
    nx, ny = len(xs), len(ys)
    label_grid = np.zeros((ny, nx))
    for x0, y0, _, _, v in hm.bins:
        label_grid[round((y0 - ys[0]) / size), round((x0 - xs[0]) / size)] = v / 100.0
    comp = d.components
    names = [i for i in nl.instances if i in comp and comp[i].macro in macros]
    idx = {n: k for k, n in enumerate(names)}
    w = np.array([macros[comp[n].macro].width for n in names])
    h = np.array([macros[comp[n].macro].height for n in names])
    cx = np.array([comp[n].x for n in names]) + w / 2
    cy = np.array([comp[n].y for n in names]) + h / 2
    gi = np.clip(((cx - xs[0]) / size).astype(int), 0, nx - 1)
    gj = np.clip(((cy - ys[0]) / size).astype(int), 0, ny - 1)
    pins = np.array([sum(1 for v in nl.instances[n].pins.values() if v) for n in names], float)
    node_of, edge_of, fanouts = [], [], np.zeros(len(names))
    rudy = np.zeros((ny, nx))
    e = 0
    for net, conns in nl.nets().items():
        if net == clock_port or net.startswith("clknet_") or net in ("1'b0", "1'b1"):
            continue
        members = sorted({idx[i] for i, _ in conns if i in idx})
        if len(members) < 2:
            continue
        for m in members:
            node_of.append(m)
            edge_of.append(e)
            fanouts[m] += len(members)
        e += 1
        bx0, bx1 = cx[members].min(), cx[members].max()
        by0, by1 = cy[members].min(), cy[members].max()
        bw, bh = max(bx1 - bx0, size / 4), max(by1 - by0, size / 4)
        dens = (bw + bh) / (bw * bh)
        i0, i1 = int((bx0 - xs[0]) / size), int((bx1 - xs[0]) / size)
        j0, j1 = int((by0 - ys[0]) / size), int((by1 - ys[0]) / size)
        rudy[max(j0, 0):min(j1, ny - 1) + 1, max(i0, 0):min(i1, nx - 1) + 1] += dens
    node_of, edge_of = np.array(node_of), np.array(edge_of)
    deg = np.bincount(node_of, minlength=len(names))
    area_grid = np.zeros((ny, nx))
    np.add.at(area_grid, (gj, gi), w * h)
    pin_grid = np.zeros((ny, nx))
    np.add.at(pin_grid, (gj, gi), pins)
    smooth = rudy.copy()
    smooth[1:, :] += rudy[:-1, :]
    smooth[:-1, :] += rudy[1:, :]
    smooth[:, 1:] += rudy[:, :-1]
    smooth[:, :-1] += rudy[:, 1:]
    smooth /= 5
    die = d.die
    dcx, dcy = (die[0] + die[2]) / 2, (die[1] + die[3]) / 2
    rows = d.rows
    core_area = sum(r.count * r.step for r in rows) * (h.max() if len(h) else 2.72)
    util = (w * h).sum() / core_area if core_area else 0
    X = np.column_stack([
        w, pins, fanouts / np.maximum(deg, 1), area_grid[gj, gi] / size ** 2, pin_grid[gj, gi] / size ** 2,
        rudy[gj, gi], smooth[gj, gi],
        np.hypot(cx - dcx, cy - dcy) / max(die[2] - die[0], 1), np.full(len(names), util)])
    return Graph(name, X, label_grid[gj, gi], node_of, edge_of, e, gj * nx + gi,
                 {"cells": len(names), "nets": e, "gcells": nx * ny, "util": util})


# --- models ----------------------------------------------------------------------------------------------------------


class Scaler:
    def __init__(self, Xs: list[np.ndarray]):
        X = np.vstack(Xs)
        self.mu, self.sd = X.mean(0), X.std(0) + 1e-9

    def __call__(self, X):
        return (X - self.mu) / self.sd


def _adam(params, grads, state, lr, t, b1=0.9, b2=0.999):
    for k in params:
        m, v = state.setdefault(k, (np.zeros_like(params[k]), np.zeros_like(params[k])))
        m = b1 * m + (1 - b1) * grads[k]
        v = b2 * v + (1 - b2) * grads[k] ** 2
        state[k] = (m, v)
        params[k] -= lr * (m / (1 - b1 ** t)) / (np.sqrt(v / (1 - b2 ** t)) + 1e-8)


class Net:
    """graph=True: hypergraph convolutions; graph=False: the same shape as a per-cell MLP (A replaced by I)."""

    def __init__(self, f: int, hidden: int = 32, graph: bool = True, seed: int = 0):
        rng = np.random.default_rng(seed)
        self.graph = graph
        self.p = {"W1": rng.normal(0, np.sqrt(2 / f), (f, hidden)), "b1": np.zeros(hidden),
                  "W2": rng.normal(0, np.sqrt(2 / hidden), (hidden, hidden)), "b2": np.zeros(hidden),
                  "w": rng.normal(0, 0.1, f + 2 * hidden), "b": np.zeros(1)}

    def _A(self, g, Z):
        return g.propagate(Z) if self.graph else Z

    def _AT(self, g, G):
        return g.propagate_T(G) if self.graph else G

    def forward(self, g: Graph, X: np.ndarray):
        p = self.p
        AX = self._A(g, X)
        Z1 = AX @ p["W1"] + p["b1"]
        H1 = np.maximum(Z1, 0)
        AH1 = self._A(g, H1)
        Z2 = AH1 @ p["W2"] + p["b2"]
        H2 = np.maximum(Z2, 0)
        C = np.hstack([X, H1, H2])
        y = C @ p["w"] + p["b"][0]
        return y, (AX, Z1, H1, AH1, Z2, H2, C)

    def grads(self, g: Graph, X: np.ndarray, t: np.ndarray):
        p = self.p
        y, (AX, Z1, H1, AH1, Z2, _H2, C) = self.forward(g, X)
        n = len(t)
        dy = 2 * (y - t) / n
        f, hd = X.shape[1], H1.shape[1]
        gr = {"w": C.T @ dy, "b": np.array([dy.sum()])}
        dC = np.outer(dy, p["w"])
        dH1 = dC[:, f:f + hd]
        dH2 = dC[:, f + hd:]
        dZ2 = dH2 * (Z2 > 0)
        gr["W2"], gr["b2"] = AH1.T @ dZ2, dZ2.sum(0)
        dH1 = dH1 + self._AT(g, dZ2 @ p["W2"].T)
        dZ1 = dH1 * (Z1 > 0)
        gr["W1"], gr["b1"] = AX.T @ dZ1, dZ1.sum(0)
        return float(np.mean((y - t) ** 2)), gr

    def fit(self, graphs: list[Graph], Xs: list[np.ndarray], epochs: int = 300, lr: float = 3e-3):
        state, losses = {}, []
        for t in range(1, epochs + 1):
            tot = 0.0
            for g, X in zip(graphs, Xs):
                loss, gr = self.grads(g, X, g.y)
                _adam(self.p, gr, state, lr, t)
                tot += loss
            losses.append(tot / len(graphs))
        return losses

    def predict(self, g: Graph, X: np.ndarray) -> np.ndarray:
        return self.forward(g, X)[0]


def gcell_scores(g: Graph, pred: np.ndarray) -> dict:
    """Score at GCell level: average the cell predictions and labels in each occupied GCell."""
    cells = np.unique(g.gcell)
    inv = np.searchsorted(cells, g.gcell)
    cnt = np.bincount(inv)
    p = np.bincount(inv, pred) / cnt
    y = np.bincount(inv, g.y) / cnt
    r = float(np.corrcoef(p, y)[0, 1]) if np.std(p) > 0 and np.std(y) > 0 else 0.0
    rank = lambda a: np.argsort(np.argsort(a))
    rho = float(np.corrcoef(rank(p), rank(y))[0, 1]) if len(p) > 2 else 0.0
    k = max(1, len(y) // 10)  # how many of the truly most congested 10% the model puts in its own top 10%
    hit = len(set(np.argsort(-y)[:k]) & set(np.argsort(-p)[:k])) / k
    return {"pearson": r, "spearman": rho, "mae": float(np.mean(np.abs(p - y))), "top10_hit": hit,
            "gcells": len(cells)}


def load_macros(pdk: Path):
    return lef.load(pdk / "sky130_fd_sc_hd.tlef", pdk / "sky130_fd_sc_hd_merged.lef.gz")[0]
