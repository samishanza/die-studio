"""Educational power analysis: probabilistic switching activity, then internal, switching and leakage power.

Activity (per signal): probability of being 1 (P) and transition density (D, expected transitions per clock period).
- Primary inputs: P = 0.5, D = `input_activity` (0.1 by default). The clock: P = 0.5, D = 2.
- Combinational outputs, inputs independent: P(y) = sum of P over the input states where f = 1. Transitions use a
  zero-delay model by default: every input changes together at the clock edge, and D(y) = P(f(before) != f(after)).
  `comb_model="najm"` instead uses D(y) = sum_i P(df/dx_i) x D(x_i) (Najm's transition density), which counts the
  glitches of inputs arriving at different times; on deep arithmetic it is several times higher (mac8: 5x).
  Clock-network gates (input density above 1) always use the density sum, which is exact for buffers.
- Flip-flop outputs: P(Q) = P(D) and D(Q) = min(D(D), 2 P (1 - P)): Q changes at most once a cycle, and not more
  often than D does. Sequential loops (accumulators) are solved by iterating until activities stop changing.

Power, per instance:
- switching = 1/2 x C_net x V^2 x D / T for the net each output drives (C from the extracted net plus pin caps);
- internal = Liberty internal_power energy x transitions per second, rise and fall tables at the pin's slew and load;
  output-pin energy is split across related inputs by their share of the output's transitions;
- leakage = state-dependent Liberty leakage weighted by the probability of each state (cell_leakage_power if none).

Groups follow the usual report: Clock (cells on the clock network), Sequential (flip-flops), Combinational.
Written from the textbook method; no OpenSTA code.
"""

from __future__ import annotations

import itertools
import re
from dataclasses import dataclass, field
from functools import lru_cache

from backend.engines.liberty import Cell, Library
from backend.engines.netlist import Netlist
from backend.engines.sta import FALL, RISE, Constraints, Result

# --- Liberty Boolean functions -------------------------------------------------------------------------------------


def _tokens(expr: str) -> list[str]:
    return re.findall(r"[A-Za-z_][A-Za-z0-9_]*|[01]|[!'&*|+^()]", expr)


@lru_cache(maxsize=4096)
def compile_function(expr: str) -> tuple[tuple[str, ...], tuple[int, ...]]:
    """Return (variables, truth table) for a Liberty function. Bit k of the table index is variables[k]."""
    toks = _tokens(expr)
    variables = tuple(sorted({t for t in toks if re.match(r"[A-Za-z_]", t)}))
    pos = 0

    # grammar: or := xor ('|'|'+' xor)* ; xor := and ('^' and)* ; and := unary (('&'|'*'|juxtapose) unary)* ;
    # unary := '!' unary | atom "'"* ; atom := var | 0 | 1 | '(' or ')'
    def parse_or():
        nonlocal pos
        terms = [parse_xor()]
        while pos < len(toks) and toks[pos] in "|+":
            pos += 1
            terms.append(parse_xor())
        return ("or", terms) if len(terms) > 1 else terms[0]

    def parse_xor():
        nonlocal pos
        terms = [parse_and()]
        while pos < len(toks) and toks[pos] == "^":
            pos += 1
            terms.append(parse_and())
        return ("xor", terms) if len(terms) > 1 else terms[0]

    def parse_and():
        nonlocal pos
        terms = [parse_unary()]
        while pos < len(toks) and (toks[pos] in "&*" or toks[pos] == "!" or toks[pos] == "("
                                   or re.match(r"[A-Za-z_01]", toks[pos])):
            if toks[pos] in "&*":
                pos += 1
            terms.append(parse_unary())
        return ("and", terms) if len(terms) > 1 else terms[0]

    def parse_unary():
        nonlocal pos
        if toks[pos] == "!":
            pos += 1
            node = ("not", [parse_unary()])
        elif toks[pos] == "(":
            pos += 1
            node = parse_or()
            pos += 1  # ')'
        elif toks[pos] in "01":
            node = ("const", int(toks[pos]))
            pos += 1
        else:
            node = ("var", toks[pos])
            pos += 1
        while pos < len(toks) and toks[pos] == "'":
            pos += 1
            node = ("not", [node])
        return node

    tree = parse_or()
    if pos != len(toks):
        raise ValueError(f"could not parse function {expr!r}")

    def ev(n, env):
        k = n[0]
        if k == "var":
            return env[n[1]]
        if k == "const":
            return n[1]
        if k == "not":
            return 1 - ev(n[1][0], env)
        vals = [ev(x, env) for x in n[1]]
        if k == "and":
            return int(all(vals))
        if k == "or":
            return int(any(vals))
        return sum(vals) % 2

    table = tuple(ev(tree, {v: (i >> b) & 1 for b, v in enumerate(variables)}) for i in range(1 << len(variables)))
    return variables, table


def prob_true(expr: str, p: dict[str, float]) -> float:
    variables, table = compile_function(expr)
    total = 0.0
    for i, out in enumerate(table):
        if out:
            w = 1.0
            for b, v in enumerate(variables):
                pv = p.get(v, 0.5)
                w *= pv if (i >> b) & 1 else 1 - pv
            total += w
    return total


def boolean_difference_prob(expr: str, var: str, p: dict[str, float]) -> float:
    """P(f(var=0) != f(var=1)) with the other inputs independent."""
    variables, table = compile_function(expr)
    if var not in variables:
        return 0.0
    k = variables.index(var)
    others = [b for b in range(len(variables)) if b != k]
    total = 0.0
    for bits in itertools.product((0, 1), repeat=len(others)):
        i = sum(bit << b for bit, b in zip(bits, others))
        if table[i] != table[i | (1 << k)]:
            w = 1.0
            for bit, b in zip(bits, others):
                pv = p.get(variables[b], 0.5)
                w *= pv if bit else 1 - pv
            total += w
    return total


def transition_prob(expr: str, act: dict[str, Activity]) -> float:
    """Zero-delay transition probability per cycle: all inputs change together at the clock edge, each input
    independently, with P(0->1) = P(1->0) = D/2. Sums P(f(prev) != f(now)) over the 4^n (prev, now) input pairs."""
    variables, table = compile_function(expr)
    n = len(variables)
    # per variable: weights of (prev, now) = (0,0), (0,1), (1,0), (1,1)
    w = []
    for v in variables:
        a = act.get(v)
        p, t = (a.p, min(a.d, 1.0)) if a else (0.5, 0.0)
        half = min(t / 2, p, 1 - p)
        w.append(((1 - p - half), half, half, (p - half)))
    total = 0.0
    for combo in itertools.product(range(4), repeat=n):
        prev = now = 0
        weight = 1.0
        for b, c in enumerate(combo):
            weight *= w[b][c]
            if weight == 0.0:
                break
            prev |= (c >> 1) << b
            now |= (c & 1) << b
        if weight and table[prev] != table[now]:
            total += weight
    return total


# --- activity --------------------------------------------------------------------------------------------------------


@dataclass
class Activity:
    p: float
    d: float  # transitions per clock period


def _output_function(cell: Cell, pin: str) -> str:
    f = cell.pins[pin].function
    return f


def propagate_activity(nl: Netlist, lib: Library, sdc: Constraints, input_activity: float = 0.1,
                       iterations: int = 20, comb_model: str = "zero_delay") -> dict[str, Activity]:
    """Activity of every net. Nets are named as in the netlist."""
    act: dict[str, Activity] = {}
    for p in nl.inputs:
        act[p] = Activity(0.5, 2.0) if p == sdc.clock_port else Activity(0.5, input_activity)
    act["1'b0"] = Activity(0.0, 0.0)
    act["1'b1"] = Activity(1.0, 0.0)
    flops, comb = [], []
    for inst in nl.instances.values():
        cell = lib.cells[inst.cell]
        (flops if cell.sequential else comb).append((inst, cell))
    for inst, cell in flops:  # initial guess for state
        for pin, net in inst.pins.items():
            if cell.pins[pin].direction == "output" and net:
                act.setdefault(net, Activity(0.5, input_activity))
    # order combinational cells so inputs are known first (Kahn on nets)
    drivers = {}
    for inst, cell in comb:
        for pin, net in inst.pins.items():
            if cell.pins[pin].direction == "output" and net:
                drivers[net] = inst.name
    deps = {inst.name: {inst2 for pin, net in inst.pins.items()
                        if cell.pins[pin].direction == "input" and (inst2 := drivers.get(net))}
            for inst, cell in comb}
    order, done = [], set()
    pending = dict(deps)
    while pending:
        ready = [n for n, d in pending.items() if d <= done]
        if not ready:
            raise ValueError("combinational loop in activity propagation")
        for n in ready:
            order.append(n)
            done.add(n)
            del pending[n]
    by_name = {inst.name: (inst, cell) for inst, cell in comb}
    for _ in range(iterations):
        for name in order:
            inst, cell = by_name[name]
            ins = {pin: act.get(net, Activity(0.5, input_activity)) for pin, net in inst.pins.items()
                   if cell.pins[pin].direction == "input"}
            probs = {k: a.p for k, a in ins.items()}
            for pin, net in inst.pins.items():
                if cell.pins[pin].direction != "output" or not net:
                    continue
                f = _output_function(cell, pin)
                if not f:
                    act[net] = Activity(0.5, 0.0)
                    continue
                p = prob_true(f, probs)
                if comb_model == "najm" or any(a.d > 1.0 for a in ins.values()):
                    # clock-network gates (input toggles twice a cycle): the transition-density sum is exact for
                    # the buffers and inverters of a clock tree, and the zero-delay model cannot exceed 1
                    d = sum(boolean_difference_prob(f, k, probs) * a.d for k, a in ins.items())
                else:
                    d = transition_prob(f, ins)
                act[net] = Activity(p, d)
        change = 0.0
        for inst, cell in flops:
            data_pin = cell.next_state.strip("()") if cell.next_state else "D"
            d_act = act.get(inst.pins.get(data_pin, ""), Activity(0.5, input_activity))
            for pin, net in inst.pins.items():
                if cell.pins[pin].direction != "output" or not net:
                    continue
                inverted = "!" in cell.pins[pin].function or "'" in cell.pins[pin].function
                p = 1 - d_act.p if inverted else d_act.p
                new = Activity(p, min(d_act.d, 2 * p * (1 - p)))
                old = act.get(net)
                change = max(change, abs(new.d - old.d) if old else 1.0, abs(new.p - old.p) if old else 1.0)
                act[net] = new
        if change < 1e-6:
            break
    return act


# --- power -----------------------------------------------------------------------------------------------------------


@dataclass
class InstancePower:
    name: str
    cell: str
    group: str
    internal: float  # W
    switching: float
    leakage: float

    @property
    def total(self) -> float:
        return self.internal + self.switching + self.leakage


@dataclass
class PowerResult:
    instances: list[InstancePower]
    groups: dict[str, dict[str, float]] = field(default_factory=dict)
    total: float = 0.0


def analyse(nl: Netlist, lib: Library, sdc: Constraints, timing: Result, input_activity: float = 0.1,
            comb_model: str = "zero_delay") -> PowerResult:
    act = propagate_activity(nl, lib, sdc, input_activity, comb_model=comb_model)
    V = lib.voltage
    f_clk = 1.0 / (sdc.period * 1e-9)
    pj = 1e-12
    # cells on the clock network: everything reachable from the clock port before a clock pin
    clock_nets = {sdc.clock_port}
    changed = True
    while changed:
        changed = False
        for inst in nl.instances.values():
            cell = lib.cells[inst.cell]
            if cell.sequential:
                continue
            if any(net in clock_nets for pin, net in inst.pins.items() if cell.pins[pin].direction == "input"):
                for pin, net in inst.pins.items():
                    if cell.pins[pin].direction == "output" and net and net not in clock_nets:
                        clock_nets.add(net)
                        changed = True
    out = []
    for inst in nl.instances.values():
        cell = lib.cells[inst.cell]
        ins = {pin: net for pin, net in inst.pins.items() if cell.pins[pin].direction == "input"}
        clock_cell = not cell.sequential and any(net in clock_nets for net in ins.values()) \
            or (not ins and inst.cell.split("__")[-1].startswith("clk"))
        group = "Sequential" if cell.sequential else "Clock" if clock_cell else "Combinational"
        probs = {pin: act.get(net, Activity(0.5, input_activity)).p for pin, net in ins.items()}
        internal = switching = 0.0
        for pin, pdef in cell.pins.items():
            net = inst.pins.get(pin, "")
            if pdef.direction == "input" and not net:
                continue
            pid = f"{inst.name}:{pin}"
            s = timing.slew.get(pid)
            slew_r = s[0][RISE] if s else 0.0
            slew_f = s[0][FALL] if s else 0.0
            if net:
                a = act.get(net, Activity(0.5, input_activity))
            elif pdef.function and not cell.sequential:  # unconnected output (clock-tree dummy load) still toggles
                a = Activity(prob_true(pdef.function, probs), sum(
                    boolean_difference_prob(pdef.function, k, probs) * act.get(n, Activity(0.5, input_activity)).d
                    for k, n in ins.items()))
            else:
                continue
            if pdef.direction == "output":
                load = timing.net_load.get(pid, 0.0)
                switching += 0.5 * load * pj * V * V * a.d * f_clk
                # split output transitions over related inputs
                f = pdef.function
                shares = {}
                for rel, rnet in ins.items():
                    if cell.sequential:
                        shares[rel] = 1.0 if lib.cells[inst.cell].pins[rel].is_clock else 0.0
                    elif f:
                        shares[rel] = boolean_difference_prob(f, rel, probs) * act.get(rnet, a).d
                tot = sum(shares.values()) or 1.0
                for arc in pdef.power:
                    if arc.related not in shares:
                        continue
                    w = shares[arc.related] / tot
                    n_arcs = sum(1 for x in pdef.power if x.related == arc.related)
                    rate = a.d * f_clk / 2 * w / n_arcs
                    rel_pin = f"{inst.name}:{arc.related}"
                    rs = timing.slew.get(rel_pin)
                    in_r = rs[0][RISE] if rs else 0.0
                    in_f = rs[0][FALL] if rs else 0.0
                    if arc.rise:
                        internal += rate * arc.rise.at(input_transition_time=in_r,
                                                       total_output_net_capacitance=load) * pj
                    if arc.fall:
                        internal += rate * arc.fall.at(input_transition_time=in_f,
                                                       total_output_net_capacitance=load) * pj
            else:
                arcs = pdef.power
                for arc in arcs:
                    rate = a.d * f_clk / 2 / len(arcs)
                    if arc.rise:
                        internal += rate * arc.rise.at(input_transition_time=slew_r) * pj
                    if arc.fall:
                        internal += rate * arc.fall.at(input_transition_time=slew_f) * pj
        if cell.leakage_when:
            state = dict(probs)
            for pin, net in inst.pins.items():
                if cell.pins[pin].direction == "output" and net:
                    state[pin] = act.get(net, Activity(0.5, 0)).p
            state.setdefault("IQ", state.get("Q", 0.5))
            leak = 0.0
            wsum = 0.0
            for when, value in cell.leakage_when:
                w = prob_true(when, state) if when else 1.0
                leak += w * value
                wsum += w
            leak = leak / wsum if wsum > 0 else cell.leakage
        else:
            leak = cell.leakage
        out.append(InstancePower(inst.name, inst.cell, group, internal, switching, leak * lib.leakage_unit_w))
    groups: dict[str, dict[str, float]] = {}
    for g in ("Sequential", "Combinational", "Clock"):
        rows = [r for r in out if r.group == g]
        groups[g] = {"internal": sum(r.internal for r in rows), "switching": sum(r.switching for r in rows),
                     "leakage": sum(r.leakage for r in rows)}
        groups[g]["total"] = sum(groups[g].values())
    return PowerResult(out, groups, sum(r.total for r in out))
