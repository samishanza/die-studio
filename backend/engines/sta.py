"""Educational static timing analysis: NLDM delays, Elmore wires, propagated clocks, setup and hold.

What it does, in order:
1. Builds a timing graph: one node per pin (instance pin or port), net edges from each driver to its sinks, and cell
   arcs from the Liberty file (combinational arcs and clock-to-output arcs).
2. Propagates arrival times and slews in topological order, separately for rising and falling transitions, keeping
   the latest (setup) and earliest (hold) arrival. Clocks are propagated through the clock tree, starting at the
   clock port at time 0 with zero slew.
3. Gate delay = Liberty table(input slew, total load). Total load = the net's extracted capacitance plus the sink
   pins' capacitance. Wire delay = Elmore delay through the SPEF RC tree; sink slew combines driver slew and wire.
4. Checks: flip-flop setup and hold from Liberty constraint tables, and output ports against set_output_delay.

Known simplifications (why results differ a little from OpenSTA): the driver sees the full net capacitance (no
effective-capacitance reduction for resistive nets); one corner, no on-chip variation, so launch and capture use the
same clock arrival (common clock path pessimism is zero); recovery/removal checks and latches are not timed.
Written from the textbook method; no OpenSTA code.
"""

from __future__ import annotations

import math
import re
from collections import defaultdict, deque
from dataclasses import dataclass, field

from backend.engines.liberty import Library
from backend.engines.netlist import Netlist
from backend.engines.spef import Spef, wire_slew

RISE, FALL = 0, 1
INF = math.inf


@dataclass
class Constraints:
    clock_port: str
    period: float
    input_delay: dict[str, float] = field(default_factory=dict)
    output_delay: dict[str, float] = field(default_factory=dict)


def parse_sdc(text: str) -> Constraints:
    """The subset ORFS writes: create_clock, set_input_delay, set_output_delay on single ports."""
    clock_port, period = "", 0.0
    ind, outd = {}, {}
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("create_clock"):
            period = float(re.search(r"-period\s+([\d.]+)", line).group(1))
            m = re.search(r"get_ports\s+\{([^}]*)\}", line) or re.search(r"get_ports\s+([^\s\]]+)", line)
            clock_port = m.group(1).strip()
        elif line.startswith(("set_input_delay", "set_output_delay")):
            d = float(line.split()[1])
            m = re.search(r"get_ports\s+\{([^}]*)\}", line) or re.search(r"get_ports\s+([^\s\]]+)", line)
            port = m.group(1).strip()
            (ind if line.startswith("set_input") else outd)[port] = d
    if not clock_port:
        raise ValueError("no create_clock in SDC")
    return Constraints(clock_port, period, ind, outd)


@dataclass
class Endpoint:
    pin: str
    kind: str  # setup | hold
    slack: float
    arrival: float
    required: float
    edge: str  # rise | fall


@dataclass
class Result:
    setup_wns: float
    hold_wns: float
    setup_tns: float
    endpoints: list[Endpoint]
    arrival: dict[str, list[list[float]]]  # pin -> [[max rise, max fall], [min rise, min fall]]
    slew: dict[str, list[list[float]]]
    pred: dict[tuple[str, int], tuple[str, int, float]]  # (pin, edge) -> (prev pin, prev edge, delay) on max path
    order: list[str]
    clock_pins: set[str]
    pin_slack: dict[str, tuple[float, float]]  # pin -> (setup slack, hold slack) of the worst path through it
    net_load: dict[str, float] = field(default_factory=dict)  # driver pin -> total load (pF)

    def instance_slack(self) -> dict[str, tuple[float, float]]:
        """Worst (setup, hold) slack over each instance's pins, the same definition as min of OpenSTA's
        per-pin slack_max / slack_min. Instances on no constrained path are omitted."""
        out: dict[str, list[float]] = {}
        for pin, (smax, smin) in self.pin_slack.items():
            if ":" not in pin:
                continue
            inst = pin.rsplit(":", 1)[0]
            cur = out.setdefault(inst, [INF, INF])
            cur[0], cur[1] = min(cur[0], smax), min(cur[1], smin)
        return {k: (a, b) for k, (a, b) in out.items() if a != INF or b != INF}

    def path(self, pin: str, edge: int) -> list[dict]:
        """Walk back the latest-arrival path to its start point."""
        steps = []
        cur = (pin, edge)
        while cur is not None:
            p, e = cur
            steps.append({"pin": p, "edge": "rise" if e == RISE else "fall",
                          "arrival": self.arrival[p][0][e], "slew": self.slew[p][0][e]})
            prev = self.pred.get(cur)
            cur = (prev[0], prev[1]) if prev else None
        return steps[::-1]


def analyse(nl: Netlist, lib: Library, spef: Spef, sdc: Constraints) -> Result:
    cells = lib.cells
    th = lib.thresholds
    lo = th.get("slew_lower_threshold_pct_rise", 20) / 100
    hi = th.get("slew_upper_threshold_pct_rise", 80) / 100

    # --- graph ---------------------------------------------------------------------------------------------
    def pin_id(inst: str, pin: str) -> str:
        return f"{inst}:{pin}" if inst else pin

    def pin_cap(inst: str, pin: str) -> float:
        if not inst:
            return 0.0  # ports: no set_load in the constraints
        return cells[nl.instances[inst].cell].pins[pin].cap

    def direction(inst: str, pin: str) -> str:
        if not inst:
            return "output" if pin in nl.inputs else "input"  # an input port drives the net
        p = cells[nl.instances[inst].cell].pins.get(pin)
        return p.direction if p else "input"

    succ = defaultdict(list)  # node -> [(node, kind, payload)]
    indeg = defaultdict(int)
    nodes: set[str] = set()
    net_load: dict[str, float] = {}  # driver pin -> total load
    wire = {}  # sink pin -> (elmore ns)
    for net, conns in nl.nets().items():
        drivers = [c for c in conns if direction(*c) == "output"]
        sinks = [c for c in conns if direction(*c) != "output"]
        if not drivers:
            continue
        d = pin_id(*drivers[0])
        rc = spef.nets.get(net)
        caps = {pin_id(*s): pin_cap(*s) for s in sinks}
        net_load[d] = (rc.total_cap if rc else 0.0) + sum(caps.values())
        delays = rc.elmore(caps) if rc else {}
        for s in sinks:
            sid = pin_id(*s)
            wire[sid] = delays.get(sid, 0.0)
            succ[d].append((sid, "net", None))
            indeg[sid] += 1
            nodes.update((d, sid))
    clock_pins: set[str] = set()
    checks = []  # (data pin, clock pin, Arc)
    for inst in nl.instances.values():
        cell = cells.get(inst.cell)
        if cell is None:
            raise KeyError(f"cell {inst.cell} not in {lib.name}")
        for arc in cell.arcs:
            if arc.related not in inst.pins or arc.to not in inst.pins:
                continue
            a, b = pin_id(inst.name, arc.related), pin_id(inst.name, arc.to)
            if arc.kind in ("combinational", "rising_edge", "falling_edge"):
                succ[a].append((b, "cell", arc))
                indeg[b] += 1
                nodes.update((a, b))
            elif arc.kind in ("setup_rising", "hold_rising"):
                checks.append((b, a, arc))
                clock_pins.add(a)

    # --- propagate -------------------------------------------------------------------------------------------
    arr = defaultdict(lambda: [[-INF, -INF], [INF, INF]])
    slew = defaultdict(lambda: [[0.0, 0.0], [INF, INF]])
    pred: dict[tuple[str, int], tuple[str, int, float]] = {}
    timed: list[tuple[str, int, str, int, float, float]] = []  # (u, edge in, v, edge out, max delay, min delay)

    def seed(pin, t_rise, t_fall, s=0.0):
        arr[pin] = [[t_rise, t_fall], [t_rise, t_fall]]
        slew[pin] = [[s, s], [s, s]]

    seed(sdc.clock_port, 0.0, sdc.period / 2)
    for p in nl.inputs:
        if p != sdc.clock_port:
            d = sdc.input_delay.get(p, 0.0)
            seed(p, d, d)

    queue = deque(n for n in nodes if indeg[n] == 0)
    order = []
    remaining = dict(indeg)
    while queue:
        u = queue.popleft()
        order.append(u)
        for v, kind, arc in succ[u]:
            if kind == "net":
                w = wire[v]
                for m in (0, 1):
                    for e in (RISE, FALL):
                        t = arr[u][m][e]
                        if t in (INF, -INF):
                            continue
                        s = wire_slew(slew[u][m][e], w, lo, hi)
                        if m == 0:
                            timed.append((u, e, v, e, w, w))
                            if t + w > arr[v][0][e]:
                                arr[v][0][e] = t + w
                                pred[(v, e)] = (u, e, w)
                            slew[v][0][e] = max(slew[v][0][e], s)
                        else:
                            arr[v][1][e] = min(arr[v][1][e], t + w)
                            slew[v][1][e] = min(slew[v][1][e], s)
            else:
                load = net_load.get(v, 0.0)
                pairs = []
                if arc.kind == "rising_edge":
                    pairs = [(RISE, RISE), (RISE, FALL)]
                elif arc.kind == "falling_edge":
                    pairs = [(FALL, RISE), (FALL, FALL)]
                elif arc.sense == "positive_unate":
                    pairs = [(RISE, RISE), (FALL, FALL)]
                elif arc.sense == "negative_unate":
                    pairs = [(FALL, RISE), (RISE, FALL)]
                else:
                    pairs = [(RISE, RISE), (FALL, RISE), (RISE, FALL), (FALL, FALL)]
                for ein, eout in pairs:
                    dt = arc.tables.get("cell_rise" if eout == RISE else "cell_fall")
                    st = arc.tables.get("rise_transition" if eout == RISE else "fall_transition")
                    if dt is None:
                        continue
                    delays = [None, None]
                    for m in (0, 1):
                        t = arr[u][m][ein]
                        if t in (INF, -INF):
                            continue
                        sin = slew[u][m][ein]
                        delay = dt.at(input_net_transition=sin, total_output_net_capacitance=load)
                        sout = st.at(input_net_transition=sin, total_output_net_capacitance=load) if st else 0.0
                        delays[m] = delay
                        if m == 0:
                            if t + delay > arr[v][0][eout]:
                                arr[v][0][eout] = t + delay
                                pred[(v, eout)] = (u, ein, delay)
                            slew[v][0][eout] = max(slew[v][0][eout], sout)
                        else:
                            arr[v][1][eout] = min(arr[v][1][eout], t + delay)
                            slew[v][1][eout] = min(slew[v][1][eout], sout)
                    if delays[0] is not None or delays[1] is not None:
                        dmax = delays[0] if delays[0] is not None else delays[1]
                        dmin = delays[1] if delays[1] is not None else delays[0]
                        timed.append((u, ein, v, eout, dmax, dmin))
            remaining[v] -= 1
            if remaining[v] == 0:
                queue.append(v)
    if len(order) < len(nodes):
        raise ValueError(f"combinational loop: {len(nodes) - len(order)} pins never became ready")

    # --- checks ----------------------------------------------------------------------------------------------
    T = sdc.period
    ends: list[Endpoint] = []
    by_pin = defaultdict(dict)
    for data, clk, arc in checks:
        by_pin[data][arc.kind] = (clk, arc)
    for data, kinds in by_pin.items():
        for kind, (clk, arc) in kinds.items():
            c_arr = arr[clk][0][RISE]
            c_slew = slew[clk][0][RISE]
            for e, tname in ((RISE, "rise_constraint"), (FALL, "fall_constraint")):
                tbl = arc.tables.get(tname)
                if tbl is None:
                    continue
                m = 0 if kind == "setup_rising" else 1
                a = arr[data][m][e]
                if a in (INF, -INF):
                    continue
                c = tbl.at(related_pin_transition=c_slew, constrained_pin_transition=slew[data][m][e])
                if kind == "setup_rising":
                    req = c_arr + T - c
                    ends.append(Endpoint(data, "setup", req - a, a, req, "rise" if e == RISE else "fall"))
                else:
                    req = c_arr + c
                    ends.append(Endpoint(data, "hold", a - req, a, req, "rise" if e == RISE else "fall"))
    for p in nl.outputs:
        if p not in sdc.output_delay:
            continue
        od = sdc.output_delay[p]
        for e in (RISE, FALL):
            a_max, a_min = arr[p][0][e], arr[p][1][e]
            if a_max != -INF:
                ends.append(Endpoint(p, "setup", (T - od) - a_max, a_max, T - od, "rise" if e == RISE else "fall"))
            if a_min != INF:
                ends.append(Endpoint(p, "hold", a_min - (-od), a_min, -od, "rise" if e == RISE else "fall"))

    # --- required times, backwards: pin slack = worst slack of any path through the pin -------------------------
    req_max = defaultdict(lambda: [INF, INF])
    req_min = defaultdict(lambda: [-INF, -INF])
    for en in ends:
        e = RISE if en.edge == "rise" else FALL
        if en.kind == "setup":
            req_max[en.pin][e] = min(req_max[en.pin][e], en.required)
        else:
            req_min[en.pin][e] = max(req_min[en.pin][e], en.required)
    rank = {p: i for i, p in enumerate(order)}
    for u, ein, v, eout, dmax, dmin in sorted(timed, key=lambda t: -rank.get(t[2], 0)):
        if req_max[v][eout] != INF:
            req_max[u][ein] = min(req_max[u][ein], req_max[v][eout] - dmax)
        if req_min[v][eout] != -INF:
            req_min[u][ein] = max(req_min[u][ein], req_min[v][eout] - dmin)
    pin_slack = {}
    for p in set(req_max) | set(req_min):
        a = arr[p]
        smax = min((req_max[p][e] - a[0][e] for e in (RISE, FALL) if req_max[p][e] != INF and a[0][e] != -INF),
                   default=INF)
        smin = min((a[1][e] - req_min[p][e] for e in (RISE, FALL) if req_min[p][e] != -INF and a[1][e] != INF),
                   default=INF)
        pin_slack[p] = (smax, smin)

    setup = [e.slack for e in ends if e.kind == "setup"]
    hold = [e.slack for e in ends if e.kind == "hold"]
    return Result(min(setup), min(hold), sum(min(s, 0) for s in setup), ends, dict(arr), dict(slew), pred, order,
                  clock_pins, pin_slack, net_load)
