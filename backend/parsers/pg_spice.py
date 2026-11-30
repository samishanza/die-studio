"""OpenROAD PSM power-grid netlists (`write_pg_spice`) and their exact solve.

The format, from the writer in the pinned OpenROAD (`openroad/psm/src/ir_solver.cpp`, `writeSpiceFile`):
  R<k> <node0> <node1> R=<ohms>     one per grid connection (wire piece or via)
  I<k> <node> 0 DC <amps>           one per instance-terminal node that draws current (|I| >= 1e-18 A)
  V<k> <node> 0 DC <volts>          one per source node of the chosen source model (BUMPS, FULL or STRAPS)
plus `*` comment lines (each sink is preceded by `* Sink for <inst/term>`) and a `.OPTION/.OP/.SAVE/.END` footer.

PSM's own solve holds source nodes at exactly V: a modified-nodal auxiliary equation per source. Its "1 ohm" is only
the stamp scale; there is no series resistance (`addSourcesToMatrixAndVoltages`). `solve` below does the same,
eliminating source nodes from G v = i.
"""

from __future__ import annotations

import gzip
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np


@dataclass
class PGNetwork:
    names: list[str]
    r_u: np.ndarray
    r_v: np.ndarray
    ohms: np.ndarray
    sink_node: np.ndarray
    sink_amps: np.ndarray
    sink_term: list[str]
    src_node: np.ndarray
    src_volts: np.ndarray
    index: dict[str, int] = field(default_factory=dict)


def _open(p: Path):
    return gzip.open(p, "rt") if str(p).endswith(".gz") else open(p)


def read(path: Path) -> PGNetwork:
    idx: dict[str, int] = {}

    def node(n: str) -> int:
        if n not in idx:
            idx[n] = len(idx)
        return idx[n]

    ru, rv, oh, sn, sa, st, vn, vv = [], [], [], [], [], [], [], []
    term = ""
    with _open(path) as f:
        for line in f:
            if line.startswith("* Sink for "):
                term = line[len("* Sink for "):].strip()
                continue
            if not line or line[0] not in "RIV":
                continue
            t = line.split()
            if t[0][0] == "R":
                ru.append(node(t[1]))
                rv.append(node(t[2]))
                oh.append(float(t[3].split("=", 1)[1]))
            elif t[0][0] == "I":
                sn.append(node(t[1]))
                sa.append(float(t[4]))
                st.append(term)
                term = ""
            else:
                vn.append(node(t[1]))
                vv.append(float(t[4]))
    a = np.asarray
    return PGNetwork(list(idx), a(ru, int), a(rv, int), a(oh, float), a(sn, int), a(sa, float), st, a(vn, int),
                     a(vv, float), idx)


def solve(net: PGNetwork) -> tuple[np.ndarray, np.ndarray]:
    """Node voltages and branch currents (u -> v). A sink of I amps draws I from its node to ground, as in SPICE's
    `I node 0 DC I`. Source nodes are held at their voltage. Raises if a node is not connected to a source."""
    import scipy.sparse as sp  # here, so reading a network needs only numpy (FarmShare's venv has no scipy)
    import scipy.sparse.linalg as spla

    n = len(net.names)
    g = 1.0 / net.ohms
    G = sp.coo_matrix((np.r_[g, g, -g, -g], (np.r_[net.r_u, net.r_v, net.r_u, net.r_v],
                                             np.r_[net.r_u, net.r_v, net.r_v, net.r_u])), shape=(n, n)).tocsr()
    inj = np.zeros(n)
    np.add.at(inj, net.sink_node, -net.sink_amps)
    fixed = np.zeros(n, bool)
    fixed[net.src_node] = True
    v = np.zeros(n)
    v[net.src_node] = net.src_volts
    free = ~fixed
    Gff = G[free][:, free].tocsc()
    rhs = inj[free] - G[free][:, fixed] @ v[fixed]
    v[free] = spla.spsolve(Gff, rhs)
    if not np.all(np.isfinite(v)):
        raise ValueError("singular grid: a node is not connected to any source")
    cur = g * (v[net.r_u] - v[net.r_v])
    return v, cur


def kcl(net: PGNetwork, v: np.ndarray, cur: np.ndarray) -> dict:
    """Current conservation. At every non-source node, current leaving through branches plus the sink is 0; the
    current the sources push into the grid equals the total sink current."""
    n = len(net.names)
    out = np.zeros(n)
    np.add.at(out, net.r_u, cur)
    np.add.at(out, net.r_v, -cur)
    sink = np.zeros(n)
    np.add.at(sink, net.sink_node, net.sink_amps)
    src = np.zeros(n, bool)
    src[net.src_node] = True
    total = float(net.sink_amps.sum())
    supply = float((out + sink)[src].sum())
    return {"total_sink_a": total, "source_supply_a": supply,
            "max_node_residual_rel": float(np.abs((out + sink)[~src]).max() / total) if total else 0.0,
            "supply_vs_sink_rel": abs(supply - total) / total if total else 0.0}


NODE_RE = re.compile(r"(?P<layer>[A-Za-z0-9]+)[_:](?P<x>-?\d+)[_:](?P<y>-?\d+)")


def node_xy(name: str) -> tuple[str, float, float] | None:
    """(layer, x, y) from a PSM node name when it encodes them; None otherwise. Checked against real names before use."""
    m = NODE_RE.search(name)
    return (m["layer"], float(m["x"]), float(m["y"])) if m else None
