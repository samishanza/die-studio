"""SPEF (IEEE 1481) reader: per net, total capacitance, the RC tree, and Elmore delay to each sink.

Coupling capacitors are grounded at full value (no Miller factor), the same assumption as a coupling factor of 1.
Units come from the header (*C_UNIT, *R_UNIT); we return capacitance in pF and resistance in ohm.
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

_C = {"PF": 1.0, "FF": 1e-3, "NF": 1e3}
_R = {"OHM": 1.0, "KOHM": 1e3}


@dataclass
class RCNet:
    name: str
    total_cap: float  # pF, from the *D_NET line (wire plus coupling; pin caps excluded when PIN_CAP NONE)
    driver: str = ""  # node name "inst:pin" or port name
    sinks: list[str] = field(default_factory=list)
    node_cap: dict[str, float] = field(default_factory=lambda: defaultdict(float))
    edges: list[tuple[str, str, float]] = field(default_factory=list)
    coupling: list[tuple[str, str, float]] = field(default_factory=list)

    def elmore(self, pin_caps: dict[str, float] | None = None) -> dict[str, float]:
        """Elmore delay (ns) from the driver to every node, with optional extra pin capacitance (pF) at nodes.

        Delay to node k = sum over resistors R on the driver->k path of R x (capacitance downstream of R).
        Resistor loops (rare in extracted nets) are broken by keeping the first spanning tree found."""
        caps = defaultdict(float, self.node_cap)
        for n, c in (pin_caps or {}).items():
            caps[n] += c
        adj = defaultdict(list)
        for a, b, r in self.edges:
            adj[a].append((b, r))
            adj[b].append((a, r))
        if not self.driver or self.driver not in adj:
            return {s: 0.0 for s in self.sinks}
        parent, order, seen = {self.driver: (None, 0.0)}, [self.driver], {self.driver}
        k = 0
        while k < len(order):
            u = order[k]
            k += 1
            for v, r in adj[u]:
                if v not in seen:
                    seen.add(v)
                    parent[v] = (u, r)
                    order.append(v)
        down = defaultdict(float)
        for u in reversed(order):
            down[u] += caps[u]
            p = parent[u][0]
            if p is not None:
                down[p] += down[u]
        delay = {self.driver: 0.0}
        for u in order[1:]:
            p, r = parent[u]
            delay[u] = delay[p] + r * down[u] * 1e-3  # ohm x pF = ps -> ns
        return delay


@dataclass
class Spef:
    design: str
    nets: dict[str, RCNet]


def wire_slew(driver_slew: float, elmore_ns: float, lower: float = 0.2, upper: float = 0.8) -> float:
    """Slew at a sink: the driver slew combined with a single-pole wire step response (root-sum-square).
    For a single pole the lower->upper threshold time is tau x ln((1-lower)/(1-upper))."""
    wire = elmore_ns * math.log((1 - lower) / (1 - upper))
    return math.sqrt(driver_slew ** 2 + wire ** 2)


def _ground_coupling(net: RCNet) -> None:
    own = {net.driver, *net.sinks, *net.node_cap}
    for a, b, _ in net.edges:
        own.update((a, b))
    for a, b, c in net.coupling:
        mine = a if a in own or a.startswith(net.name + ":") else b
        net.node_cap[mine] += c


def parse(text: str) -> Spef:
    cu = ru = 1.0
    names: dict[str, str] = {}
    design = ""
    nets: dict[str, RCNet] = {}
    lines = iter(text.splitlines())

    def node(tok: str) -> str:
        # *12:A -> instance-or-net name :A ; *12 -> name
        if tok.startswith("*"):
            head, _, tail = tok[1:].partition(":")
            base = names.get(head, head)
            return f"{base}:{tail}" if tail else base
        return tok

    section = None
    cur: RCNet | None = None
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("//"):
            continue
        if line.startswith("*DESIGN "):
            design = line.split('"')[1]
        elif line.startswith("*C_UNIT"):
            _, v, u = line.split()
            cu = float(v) * _C[u.upper()]
        elif line.startswith("*R_UNIT"):
            _, v, u = line.split()
            ru = float(v) * _R[u.upper()]
        elif line == "*NAME_MAP":
            section = "map"
        elif line in ("*PORTS",):
            section = "ports"
        elif line.startswith("*D_NET"):
            _, n, c = line.split()[:3]
            cur = RCNet(node(n), float(c) * cu)
            nets[cur.name] = cur
            section = None
        elif line in ("*CONN", "*CAP", "*RES"):
            section = line[1:].lower()
        elif line == "*END":
            if cur is not None:
                _ground_coupling(cur)
            cur, section = None, None
        elif section == "map" and line.startswith("*"):
            k, v = line.split(None, 1)
            names[k[1:]] = v.strip().replace("\\", "")
        elif cur is not None and section == "conn":
            parts = line.split()
            kind, nm, direction = parts[0], node(parts[1]), parts[2]
            if (kind == "*I" and direction == "O") or (kind == "*P" and direction == "I"):
                cur.driver = nm
            else:
                cur.sinks.append(nm)
        elif cur is not None and section == "cap":
            parts = line.split()
            if len(parts) == 3:
                cur.node_cap[node(parts[1])] += float(parts[2]) * cu
            elif len(parts) == 4:  # coupling: grounded on whichever node belongs to this net (resolved at *END)
                cur.coupling.append((node(parts[1]), node(parts[2]), float(parts[3]) * cu))
        elif cur is not None and section == "res":
            _, a, b, r = line.split()[:4]
            cur.edges.append((node(a), node(b), float(r) * ru))
    return Spef(design, nets)


def load(path: str | Path) -> Spef:
    path = Path(path)
    if path.suffix == ".gz":
        import gzip
        return parse(gzip.decompress(path.read_bytes()).decode())
    return parse(path.read_text())
