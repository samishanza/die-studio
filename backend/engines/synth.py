"""Educational logic synthesis: word-level RTL -> AND-inverter graph -> SKY130 cells.

Front end: Yosys (the bundled amaranth-yosys build) parses Verilog and lowers processes (`read_verilog; proc;
opt_expr; write_json`). Everything after that is ours:

1. Flatten the module hierarchy.
2. Bit-blast word-level cells into an AND-inverter graph (AIG) with structural hashing (identical AND gates are
   shared, constants fold). Arithmetic ($add, $sub, $mul, comparisons) becomes full and half adders, kept as
   adder boxes the way Yosys extracts them before ABC; signed multiplies use the Baugh-Wooley form, and partial
   products are summed by column compression (Wallace) and a final ripple adder.
3. Technology mapping by 4-input cuts: every AND node's cuts are enumerated, each cut's truth table is matched
   against the single-output combinational cells of the Liberty file (all input permutations, either output
   polarity plus an inverter), and the cover with the least area flow is chosen. Flip-flops map to dfxtp_1,
   adder boxes to fa_1 / ha_1.

Checked by simulation: the AIG against the design's Python reference model, and the mapped cells against the AIG.
Written from textbook methods (Mishchenko et al. on AIGs and cut mapping), no ABC or Yosys code.
"""

from __future__ import annotations

import itertools
import json
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from backend.engines.liberty import Library
from backend.engines.power import compile_function

FALSE, TRUE = 0, 1


# --- RTLIL JSON ------------------------------------------------------------------------------------------------------


def read_rtl(verilog: list[Path], top: str) -> dict:
    """Run the bundled Yosys front end on the Verilog and return its JSON."""
    with tempfile.TemporaryDirectory() as tmp:
        names = []
        for v in verilog:
            (Path(tmp) / v.name).write_text(v.read_text())
            names.append(v.name)
        script = f"read_verilog {' '.join(names)}; proc; opt_expr; write_json rtl.json"
        subprocess.run([sys.executable, "-m", "amaranth_yosys", "-q", "-p", script], cwd=tmp, check=True)
        data = json.loads((Path(tmp) / "rtl.json").read_text())
    if top not in data["modules"]:
        raise KeyError(f"top module {top} not found")
    return data


def flatten(data: dict, top: str) -> tuple[dict[str, tuple[str, list]], list[dict]]:
    """Return (ports: name -> (direction, bits), cells) of the top module with submodules inlined.
    Bits are ints (unique nets) or "0"/"1"/"x"/"z"."""
    mods = data["modules"]
    counter = itertools.count(10_000_000)
    cells_out: list[dict] = []

    def inline(mod_name: str, bitmap: dict):
        m = mods[mod_name]

        def tr(b):
            if isinstance(b, str):
                return b
            if b not in bitmap:
                bitmap[b] = next(counter)
            return bitmap[b]

        for cname, c in m["cells"].items():
            if c["type"] in mods:
                sub = mods[c["type"]]
                sub_map = {}
                for port, bits in c["connections"].items():
                    for sb, ob in zip(sub["ports"][port]["bits"], bits):
                        if isinstance(sb, int):
                            sub_map[sb] = tr(ob)
                inline(c["type"], sub_map)
            else:
                cells_out.append({"name": cname, "type": c["type"], "parameters": c["parameters"],
                                  "port_directions": c.get("port_directions", {}),
                                  "connections": {k: [tr(b) for b in v] for k, v in c["connections"].items()}})
        # netnames that alias two bits are expressed by the same bit id in Yosys JSON already

    top_map = {}
    ports = {}
    for name, p in mods[top]["ports"].items():
        ports[name] = (p["direction"], p["bits"])
        for b in p["bits"]:
            if isinstance(b, int):
                top_map[b] = b
    inline(top, top_map)
    return ports, cells_out


# --- AIG -------------------------------------------------------------------------------------------------------------


@dataclass
class Box:
    kind: str  # fa | ha
    ins: tuple[int, ...]
    outs: tuple[int, int]  # sum, carry literals (pseudo-inputs of the AIG)


@dataclass
class Aig:
    kinds: list[str] = field(default_factory=lambda: ["const"])  # per node: const | pi | and | box
    fanins: list[tuple[int, int]] = field(default_factory=lambda: [(0, 0)])
    names: dict[int, str] = field(default_factory=dict)
    boxes: list[Box] = field(default_factory=list)
    box_of: dict[int, tuple[int, int]] = field(default_factory=dict)  # node -> (box index, output 0/1)
    strash: dict[tuple[int, int], int] = field(default_factory=dict)
    adder: str = "ripple"  # ripple | prefix

    def new(self, kind: str, fanins=(0, 0)) -> int:
        self.kinds.append(kind)
        self.fanins.append(fanins)
        return 2 * (len(self.kinds) - 1)

    def pi(self, name: str = "") -> int:
        lit = self.new("pi")
        self.names[lit >> 1] = name
        return lit

    def and_(self, a: int, b: int) -> int:
        if a == FALSE or b == FALSE or a == b ^ 1:
            return FALSE
        if a == TRUE:
            return b
        if b == TRUE or a == b:
            return a
        key = (min(a, b), max(a, b))
        if key not in self.strash:
            self.strash[key] = self.new("and", key)
        return self.strash[key]

    def or_(self, a, b):
        return self.and_(a ^ 1, b ^ 1) ^ 1

    def xor(self, a, b):
        return self.or_(self.and_(a, b ^ 1), self.and_(a ^ 1, b))

    def mux(self, s, a, b):  # s ? b : a
        return self.or_(self.and_(s ^ 1, a), self.and_(s, b))

    def maj(self, a, b, c):
        return self.or_(self.and_(a, b), self.and_(c, self.or_(a, b)))

    def full_add(self, a, b, c):
        """Sum and carry. With any constant input it is plain logic; otherwise an adder box."""
        if a in (0, 1) or b in (0, 1) or c in (0, 1):
            return self.xor(self.xor(a, b), c), self.maj(a, b, c)
        s, co = self.new("box"), self.new("box")
        self.box_of[s >> 1] = (len(self.boxes), 0)
        self.box_of[co >> 1] = (len(self.boxes), 1)
        self.boxes.append(Box("fa", (a, b, c), (s, co)))
        return s, co

    def half_add(self, a, b):
        if a in (0, 1) or b in (0, 1):
            return self.xor(a, b), self.and_(a, b)
        s, co = self.new("box"), self.new("box")
        self.box_of[s >> 1] = (len(self.boxes), 0)
        self.box_of[co >> 1] = (len(self.boxes), 1)
        self.boxes.append(Box("ha", (a, b), (s, co)))
        return s, co

    def count_ands(self, roots) -> int:
        seen = set()
        stack = [r >> 1 for r in roots]
        while stack:
            n = stack.pop()
            if n in seen:
                continue
            seen.add(n)
            if self.kinds[n] == "and":
                stack += [self.fanins[n][0] >> 1, self.fanins[n][1] >> 1]
            elif self.kinds[n] == "box":
                stack += [x >> 1 for x in self.boxes[self.box_of[n][0]].ins]
        return sum(1 for n in seen if self.kinds[n] == "and")


@dataclass
class Design:
    aig: Aig
    inputs: dict[str, list[int]]  # port -> literals (LSB first)
    outputs: dict[str, list[int]]
    latches: list[tuple[int, int, str]]  # (Q literal, D literal, name)
    clock: str


def _param(c, name, default=0):
    v = c["parameters"].get(name)
    if v is None:
        return default
    return int(v, 2) if isinstance(v, str) else int(v)


def _ripple(g: Aig, a, b, cin):
    if g.adder == "prefix" and len(a) > 2:
        return _prefix(g, list(a), list(b), cin)
    out = []
    c = cin
    for x, y in zip(a, b):
        if c == FALSE:
            s, c = g.half_add(x, y)
        else:
            s, c = g.full_add(x, y, c)
        out.append(s)
    return out, c


def _prefix(g: Aig, a, b, cin):
    """Sklansky parallel-prefix adder: generate/propagate pairs combined in log2(n) levels instead of a carry
    chain. More gates, far less depth."""
    n = len(a)
    gen = [g.and_(x, y) for x, y in zip(a, b)]
    prop = [g.xor(x, y) for x, y in zip(a, b)]
    if cin != FALSE:  # fold the carry-in into bit 0's generate
        gen[0] = g.or_(gen[0], g.and_(prop[0], cin))
    G, P = gen[:], prop[:]
    span = 1
    while span < n:
        for i in range(n):
            if (i // span) % 2 == 1:
                j = (i // span) * span - 1  # last bit of the block to the left
                G[i] = g.or_(G[i], g.and_(P[i], G[j]))
                P[i] = g.and_(P[i], P[j])
        span *= 2
    carries = [cin] + G[:-1]
    return [g.xor(p_, c) for p_, c in zip(prop, carries)], G[-1]


def _compress(g: Aig, cols: list[list[int]], width: int) -> list[int]:
    """Wallace column compression to two rows, then a ripple-carry adder. Constants are folded first."""
    cols = [list(c) for c in cols] + [[] for _ in range(width - len(cols))]
    for w in range(width):  # fold constant ones: k ones in column w add k << w
        ones = sum(1 for x in cols[w] if x == TRUE)
        cols[w] = [x for x in cols[w] if x not in (TRUE, FALSE)]
        k, ww = ones, w
        while k and ww < width:
            if k & 1:
                cols[ww].append(TRUE)
            k >>= 1
            ww += 1
    while any(len(c) > 2 for c in cols):
        nxt = [[] for _ in range(width)]
        for w in range(width):
            c = cols[w]
            i = 0
            while len(c) - i >= 3:
                s, co = g.full_add(c[i], c[i + 1], c[i + 2])
                nxt[w].append(s)
                if w + 1 < width:
                    nxt[w + 1].append(co)
                i += 3
            if len(c) - i == 2 and len(cols[w]) > 3:
                s, co = g.half_add(c[i], c[i + 1])
                nxt[w].append(s)
                if w + 1 < width:
                    nxt[w + 1].append(co)
                i += 2
            nxt[w] += c[i:]
        cols = nxt
    a = [c[0] if len(c) > 0 else FALSE for c in cols]
    b = [c[1] if len(c) > 1 else FALSE for c in cols]
    if g.adder == "prefix":
        return _ripple(g, a, b, FALSE)[0]
    # ripple from the first column holding two bits
    out, carry = [], FALSE
    for x, y in zip(a, b):
        if carry == FALSE and (x == FALSE or y == FALSE):
            out.append(x if y == FALSE else y)
            continue
        if carry == FALSE:
            s, carry = g.half_add(x, y)
        else:
            s, carry = g.full_add(x, y, carry)
        out.append(s)
    return out


def bitblast(ports, cells, clock: str = "clk", adder: str = "ripple") -> Design:
    """adder="ripple" chains full adders; adder="prefix" uses a Sklansky parallel-prefix adder."""
    g = Aig(adder=adder)
    sig: dict = {"0": FALSE, "1": TRUE, "x": FALSE, "z": FALSE}
    inputs, outputs = {}, {}
    for name, (d, bits) in ports.items():
        if d == "input":
            lits = []
            for k, b in enumerate(bits):
                if name == clock:
                    sig[b] = FALSE  # the clock is not logic
                    lits.append(FALSE)
                    continue
                lit = g.pi(f"{name}[{k}]")
                sig[b] = lit
                lits.append(lit)
            inputs[name] = lits
    latches = []
    for c in cells:
        if c["type"] == "$dff":
            for k, q in enumerate(c["connections"]["Q"]):
                lit = g.pi(f"{c['name']}[{k}]")
                sig[q] = lit
                latches.append([lit, c["connections"]["D"][k], f"{c['name']}[{k}]"])
        elif c["type"] in ("$adff", "$adffe", "$dffsr", "$dlatch", "$aldff"):
            raise NotImplementedError(f"{c['type']} (asynchronous or latch storage) is not supported")
    pending = [c for c in cells if c["type"] != "$dff"]

    def get(bits, signed, width):
        lits = [sig[b] for b in bits]
        if len(lits) < width:
            lits += [lits[-1] if signed and lits else FALSE] * (width - len(lits))
        return lits[:width]

    def ready(c):
        return all(b in sig for p, bits in c["connections"].items() if p not in ("Y",) for b in bits)

    while pending:
        progress = False
        rest = []
        for c in pending:
            if not ready(c):
                rest.append(c)
                continue
            progress = True
            t = c["type"]
            con = c["connections"]
            yw = len(con["Y"])
            a_s, b_s = _param(c, "A_SIGNED"), _param(c, "B_SIGNED")
            signed = a_s and (b_s or "B" not in con)
            if t in ("$not", "$pos", "$neg"):
                a = get(con["A"], a_s, yw)
                if t == "$not":
                    y = [x ^ 1 for x in a]
                elif t == "$pos":
                    y = a
                else:
                    y, _ = _ripple(g, [x ^ 1 for x in a], [FALSE] * yw, TRUE)
            elif t in ("$and", "$or", "$xor", "$xnor"):
                a, b = get(con["A"], signed, yw), get(con["B"], signed, yw)
                f = {"$and": g.and_, "$or": g.or_, "$xor": g.xor, "$xnor": lambda p, q: g.xor(p, q) ^ 1}[t]
                y = [f(p, q) for p, q in zip(a, b)]
            elif t in ("$reduce_and", "$reduce_or", "$reduce_bool", "$reduce_xor", "$reduce_xnor", "$logic_not"):
                a = [sig[b] for b in con["A"]]
                if t == "$reduce_and":
                    r = TRUE
                    for x in a:
                        r = g.and_(r, x)
                elif t in ("$reduce_or", "$reduce_bool", "$logic_not"):
                    r = FALSE
                    for x in a:
                        r = g.or_(r, x)
                    if t == "$logic_not":
                        r ^= 1
                else:
                    r = FALSE
                    for x in a:
                        r = g.xor(r, x)
                    if t == "$reduce_xnor":
                        r ^= 1
                y = [r] + [FALSE] * (yw - 1)
            elif t in ("$logic_and", "$logic_or"):
                ra = FALSE
                for x in (sig[b] for b in con["A"]):
                    ra = g.or_(ra, x)
                rb = FALSE
                for x in (sig[b] for b in con["B"]):
                    rb = g.or_(rb, x)
                r = g.and_(ra, rb) if t == "$logic_and" else g.or_(ra, rb)
                y = [r] + [FALSE] * (yw - 1)
            elif t == "$mux":
                s = sig[con["S"][0]]
                y = [g.mux(s, sig[p], sig[q]) for p, q in zip(con["A"], con["B"])]
            elif t == "$pmux":
                w = len(con["A"])
                s = [sig[b] for b in con["S"]]
                bb = [sig[b] for b in con["B"]]
                any_s = FALSE
                for x in s:
                    any_s = g.or_(any_s, x)
                y = []
                for k in range(w):
                    v = FALSE
                    for i, si in enumerate(s):
                        v = g.or_(v, g.and_(si, bb[i * w + k]))
                    y.append(g.mux(any_s, sig[con["A"][k]], v))
            elif t in ("$add", "$sub"):
                a, b = get(con["A"], signed, yw), get(con["B"], signed, yw)
                if t == "$sub":
                    y, _ = _ripple(g, a, [x ^ 1 for x in b], TRUE)
                else:
                    y, _ = _ripple(g, a, b, FALSE)
            elif t == "$mul":
                y = _multiply(g, [sig[b] for b in con["A"]], [sig[b] for b in con["B"]], bool(a_s), bool(b_s), yw)
            elif t in ("$eq", "$ne", "$eqx", "$nex"):
                w = max(len(con["A"]), len(con["B"]))
                a, b = get(con["A"], signed, w), get(con["B"], signed, w)
                r = TRUE
                for p, q in zip(a, b):
                    r = g.and_(r, g.xor(p, q) ^ 1)
                if t in ("$ne", "$nex"):
                    r ^= 1
                y = [r] + [FALSE] * (yw - 1)
            elif t in ("$lt", "$le", "$gt", "$ge"):
                w = max(len(con["A"]), len(con["B"])) + 1
                a, b = get(con["A"], signed, w), get(con["B"], signed, w)
                if t in ("$gt", "$le"):
                    a, b = b, a
                diff, _ = _ripple(g, a, [x ^ 1 for x in b], TRUE)  # a - b
                lt = diff[-1]  # sign of a - b with one guard bit
                r = lt if t in ("$lt", "$gt") else lt ^ 1
                y = [r] + [FALSE] * (yw - 1)
            elif t in ("$shl", "$shr", "$sshl", "$sshr", "$shift", "$shiftx"):
                a = [sig[b] for b in con["A"]]
                bits = con["B"]
                if not all(isinstance(b, str) for b in bits):
                    raise NotImplementedError(f"{t} by a variable amount is not supported")
                n = int("".join(reversed(bits)), 2)
                fill = a[-1] if (t == "$sshr" and a_s) else FALSE
                if t in ("$shl", "$sshl"):
                    full = [FALSE] * n + a
                else:
                    full = a[n:] + [fill] * n
                y = (full + [fill] * yw)[:yw]
            else:
                raise NotImplementedError(f"cell type {t} is not supported")
            for b, lit in zip(con["Y"], y):
                sig[b] = lit
        if not progress:
            raise ValueError("combinational loop or undriven signal in the RTL")
        pending = rest
    for name, (d, bits) in ports.items():
        if d == "output":
            outputs[name] = [sig[b] for b in bits]
    latches = [(q, sig[dbit], n) for q, dbit, n in latches]
    return Design(g, inputs, outputs, latches, clock)


def _multiply(g: Aig, a, b, a_signed, b_signed, yw):
    n, m = len(a), len(b)
    cols: list[list[int]] = [[] for _ in range(yw)]
    if a_signed and b_signed and n > 1 and m > 1:
        # Baugh-Wooley: the sign rows enter complemented, with constant corrections, all mod 2^(n+m)
        for i in range(m):
            for j in range(n):
                w = i + j
                if w >= yw:
                    continue
                pp = g.and_(a[j], b[i])
                if (j == n - 1) != (i == m - 1):
                    pp ^= 1
                cols[w].append(pp)
        for w in (n - 1, m - 1, n + m - 1):
            if w < yw:
                cols[w].append(TRUE)
        out = _compress(g, cols, min(yw, n + m))
        if yw > n + m:  # sign-extend the (n + m)-bit product
            out += [out[n + m - 1]] * (yw - n - m)
        return out[:yw]
    a = a + [a[-1] if a_signed else FALSE] * max(0, yw - n)
    b = b + [b[-1] if b_signed else FALSE] * max(0, yw - m)
    for i in range(min(len(b), yw)):
        for j in range(min(len(a), yw - i)):
            cols[i + j].append(g.and_(a[j], b[i]))
    return _compress(g, cols, yw)[:yw]


# --- simulation ------------------------------------------------------------------------------------------------------


def simulate(d: Design, inputs: dict[str, int], state: dict[str, int]) -> tuple[dict[str, int], dict[str, int]]:
    """One clock cycle: evaluate outputs and next state. Values are ints (bit k = port bit k)."""
    g = d.aig
    val = [0] * len(g.kinds)
    for name, lits in d.inputs.items():
        v = inputs.get(name, 0)
        for k, lit in enumerate(lits):
            if lit > 1:
                val[lit >> 1] = (v >> k) & 1
    for q, _, n in d.latches:
        val[q >> 1] = state.get(n, 0)

    def lit_val(lit):
        return val[lit >> 1] ^ (lit & 1)

    for n in range(1, len(g.kinds)):
        k = g.kinds[n]
        if k == "and":
            a, b = g.fanins[n]
            val[n] = lit_val(a) & lit_val(b)
        elif k == "box":
            bi, which = g.box_of[n]
            box = g.boxes[bi]
            s = sum(lit_val(x) for x in box.ins)
            val[n] = (s & 1) if which == 0 else (s >> 1)
    outs = {name: sum(lit_val(lit) << k for k, lit in enumerate(lits)) for name, lits in d.outputs.items()}
    nxt = {n: lit_val(dl) for _, dl, n in d.latches}
    return outs, nxt


# --- technology mapping ----------------------------------------------------------------------------------------------

_VAR_TT = (0xAAAA, 0xCCCC, 0xF0F0, 0xFF00)


def _mask(k):
    return (1 << (1 << k)) - 1


@dataclass
class Match:
    cell: str
    area: float
    pins: tuple[str, ...]  # cell input pin for each cut leaf, in leaf order


def build_matches(lib: Library, max_inputs: int = 4) -> dict[tuple[int, int], Match]:
    """(number of leaves, truth table) -> smallest cell implementing it with some assignment of pins to leaves."""
    table: dict[tuple[int, int], Match] = {}
    skip = ("buf", "clk", "dly", "probe", "lpflow", "conb", "fill", "tap", "decap", "diode", "ebuf", "einv",
            "mux2_", "mux4", "dlygate", "dlxt", "sdlclk", "bufbuf", "bufinv", "macro_sparecell", "fa_", "ha_",
            "fah", "maj3")
    for cell in lib.cells.values():
        short = cell.name.split("__")[-1]
        if cell.sequential or any(short.startswith(s) for s in skip):
            continue
        outs = [p for p in cell.pins.values() if p.direction == "output" and p.function]
        ins = [p.name for p in cell.pins.values() if p.direction == "input"]
        if len(outs) != 1 or not 1 <= len(ins) <= max_inputs:
            continue
        variables, tt_full = compile_function(outs[0].function)
        if set(variables) - set(ins):
            continue
        k = len(ins)
        for perm in itertools.permutations(range(k)):
            # leaf i drives pin ins[perm[i]]
            tt = 0
            for row in range(1 << k):
                env = {ins[perm[i]]: (row >> i) & 1 for i in range(k)}
                idx = sum(env[v] << b for b, v in enumerate(variables))
                if tt_full[idx]:
                    tt |= 1 << row
            key = (k, tt)
            pins = tuple(ins[perm[i]] for i in range(k))
            if key not in table or cell.area < table[key].area:
                table[key] = Match(cell.name, cell.area, pins)
    return table


@dataclass
class Mapped:
    cells: dict[str, int]  # cell name -> count
    area: float
    and_nodes: int
    cover: list[tuple[int, tuple[int, ...], Match, bool]]  # (node, leaves, cell, inverted output)
    steps: list[dict]


def _cell_delay(lib: Library, cell_name: str, slew: float = 0.1, load: float = 0.005) -> float:
    """A single representative delay for a cell: worst rise/fall over its arcs at a typical slew and load."""
    cell = lib.cells[cell_name]
    worst = 0.0
    for arc in cell.arcs:
        for t in ("cell_rise", "cell_fall"):
            if t in arc.tables:
                worst = max(worst, arc.tables[t].at(input_net_transition=slew, total_output_net_capacitance=load))
    return worst


def tech_map(d: Design, lib: Library, matches: dict | None = None, cuts_per_node: int = 8,
             goal: str = "area") -> Mapped:
    """goal="area": least area flow. goal="delay": least arrival time (cell delays at a typical slew and load),
    area flow as the tie-break."""
    g = d.aig
    matches = matches or build_matches(lib)
    inv = lib.cells["sky130_fd_sc_hd__inv_1"]
    roots = [lit for lits in d.outputs.values() for lit in lits] + [dl for _, dl, _ in d.latches] + \
        [x for b in g.boxes for x in b.ins]
    # fanout counts for area flow
    fanout = [0] * len(g.kinds)
    for n, k in enumerate(g.kinds):
        if k == "and":
            for f in g.fanins[n]:
                fanout[f >> 1] += 1
    for r in roots:
        fanout[r >> 1] += 1
    cuts: dict[int, list[tuple[int, ...]]] = {}
    tts: dict[tuple[int, tuple], int] = {}
    best: dict[int, tuple[float, tuple, Match, bool]] = {}
    af = [0.0] * len(g.kinds)
    arrival = [0.0] * len(g.kinds)
    delay_of: dict[str, float] = {}

    def dly(name):
        if name not in delay_of:
            delay_of[name] = _cell_delay(lib, name)
        return delay_of[name]


    def cut_tt(n, leaves):
        key = (n, leaves)
        if key in tts:
            return tts[key]
        pos = {leaf: i for i, leaf in enumerate(leaves)}
        memo = {}

        def ev(x):
            if x in pos:
                return _VAR_TT[pos[x]]
            if x in memo:
                return memo[x]
            a, b = g.fanins[x]
            va = ev(a >> 1) ^ (0xFFFF if a & 1 else 0)
            vb = ev(b >> 1) ^ (0xFFFF if b & 1 else 0)
            memo[x] = va & vb
            return memo[x]

        tt = ev(n) & _mask(len(leaves))
        tts[key] = tt
        return tt

    for n in range(1, len(g.kinds)):
        if g.kinds[n] != "and":
            cuts[n] = [(n,)]
            if g.kinds[n] == "box":  # adder output: its inputs' arrival plus the adder cell's delay
                box = g.boxes[g.box_of[n][0]]
                arrival[n] = max(arrival[x >> 1] for x in box.ins) + dly(f"sky130_fd_sc_hd__{box.kind}_1")
            continue
        a, b = g.fanins[n][0] >> 1, g.fanins[n][1] >> 1
        cand = set()
        for ca in cuts[a]:
            for cb in cuts[b]:
                u = tuple(sorted(set(ca) | set(cb)))
                if len(u) <= 4:
                    cand.add(u)
        scored = []
        for leaves in cand:
            tt = cut_tt(n, leaves)
            k = len(leaves)
            m = matches.get((k, tt))
            mn = matches.get((k, tt ^ _mask(k)))
            options = []
            if m:
                options.append((m.area, m, False))
            if mn:
                options.append((mn.area + inv.area, mn, True))
            if not options:
                continue
            area, match, inverted = min(options, key=lambda o: o[0])
            flow = area + sum(af[leaf] / max(1, fanout[leaf]) for leaf in leaves)
            arr = max(arrival[leaf] for leaf in leaves) + dly(match.cell) + (dly(inv.name) if inverted else 0.0)
            scored.append((flow, leaves, match, inverted, arr))
        if goal == "delay":
            scored.sort(key=lambda s: (round(s[4], 3), s[0], len(s[1])))
        else:
            scored.sort(key=lambda s: (s[0], len(s[1])))
        if not scored:
            raise ValueError(f"no library match for AIG node {n}")
        best[n] = scored[0][:4]
        af[n] = scored[0][0]
        arrival[n] = scored[0][4]
        cuts[n] = [s[1] for s in scored[:cuts_per_node]] + [(n,)]
    # cover
    needed, stack, cover = set(), [r >> 1 for r in roots], []
    complemented_refs = set()
    for r in roots:
        if r & 1:
            complemented_refs.add(r >> 1)
    while stack:
        n = stack.pop()
        if n in needed or g.kinds[n] != "and":
            continue
        needed.add(n)
        _, leaves, match, inverted = best[n]
        cover.append((n, leaves, match, inverted))
        stack += list(leaves)
    counts: dict[str, int] = {}
    area = 0.0
    for _, _, m, inverted in cover:
        counts[m.cell] = counts.get(m.cell, 0) + 1
        area += m.area
        if inverted:
            counts[inv.name] = counts.get(inv.name, 0) + 1
            area += inv.area
    extra_inv = sum(1 for n in complemented_refs if g.kinds[n] in ("pi", "box"))
    if extra_inv:
        counts[inv.name] = counts.get(inv.name, 0) + extra_inv
        area += extra_inv * inv.area
    for kind, cname in (("fa", "sky130_fd_sc_hd__fa_1"), ("ha", "sky130_fd_sc_hd__ha_1")):
        k = sum(1 for b in g.boxes if b.kind == kind)
        if k:
            counts[cname] = counts.get(cname, 0) + k
            area += k * lib.cells[cname].area
    if d.latches:
        ff = lib.cells["sky130_fd_sc_hd__dfxtp_1"]
        counts[ff.name] = counts.get(ff.name, 0) + len(d.latches)
        area += len(d.latches) * ff.area
    steps = [{"step": "bit-blast", "and_nodes": g.count_ands(roots), "adder_boxes": len(g.boxes),
              "flip_flops": len(d.latches)},
             {"step": "map", "cells": sum(counts.values()), "area_um2": area}]
    return Mapped(counts, area, g.count_ands(roots), cover, steps)


def check_mapping(d: Design, mapped: Mapped, lib: Library, vectors: int = 256, seed: int = 1) -> int:
    """Simulate the mapped cover against the AIG on random input and state values; return the number of
    mismatching (vector, node) pairs (0 means the mapping is functionally identical on these vectors)."""
    import random
    rnd = random.Random(seed)
    g = d.aig
    bad = 0
    for _ in range(vectors):
        val = [0] * len(g.kinds)
        for n, k in enumerate(g.kinds):
            if k in ("pi", "box"):
                val[n] = rnd.getrandbits(1)
        for n in range(1, len(g.kinds)):
            if g.kinds[n] == "and":
                a, b = g.fanins[n]
                val[n] = (val[a >> 1] ^ (a & 1)) & (val[b >> 1] ^ (b & 1))
        for n, leaves, m, inverted in mapped.cover:
            cell = lib.cells[m.cell]
            out = next(p for p in cell.pins.values() if p.direction == "output")
            env = {pin: val[leaf] for pin, leaf in zip(m.pins, leaves)}
            variables, tt = compile_function(out.function)
            y = tt[sum(env[v] << b for b, v in enumerate(variables))]
            if (y ^ int(inverted)) != val[n]:
                bad += 1
    return bad


def to_netlist(d: Design, mapped: Mapped, lib: Library, module: str = "top"):
    """The mapped design as a gate-level Netlist (for the STA engine): one net per AIG node in positive polarity,
    plus an inverter net for nodes some consumer needs complemented."""
    from backend.engines.netlist import Instance, Netlist

    g = d.aig
    names: dict[int, str] = {}
    insts: dict[str, Instance] = {}
    inv_cell = "sky130_fd_sc_hd__inv_1"
    inputs, outputs = [], []
    for port, lits in d.inputs.items():
        for k, lit in enumerate(lits):
            bit = f"{port}[{k}]" if len(lits) > 1 else port
            inputs.append(bit)
            if lit > 1:
                names[lit >> 1] = bit
    if d.clock not in d.inputs:
        inputs.append(d.clock)
    for q, _, n in d.latches:
        names[q >> 1] = f"q_{len(names)}"
    for bi, box in enumerate(g.boxes):
        names[box.outs[0] >> 1] = f"box{bi}_s"
        names[box.outs[1] >> 1] = f"box{bi}_c"
    for n, *_ in mapped.cover:
        names[n] = f"n{n}"
    inverted_nets: dict[int, str] = {}

    def net(lit: int) -> str:
        if lit in (FALSE, TRUE):
            return f"1'b{lit}"
        node = lit >> 1
        if not lit & 1:
            return names[node]
        if node not in inverted_nets:
            inverted_nets[node] = f"{names[node]}_n"
            insts[f"inv_{node}"] = Instance(f"inv_{node}", inv_cell, {"A": names[node], "Y": inverted_nets[node]})
        return inverted_nets[node]

    for n, leaves, m, inverted in mapped.cover:
        cell = lib.cells[m.cell]
        out = next(p.name for p in cell.pins.values() if p.direction == "output")
        pins = {pin: names[leaf] for pin, leaf in zip(m.pins, leaves)}
        if inverted:
            pins[out] = f"n{n}_pre"
            insts[f"g{n}"] = Instance(f"g{n}", m.cell, pins)
            insts[f"gi{n}"] = Instance(f"gi{n}", inv_cell, {"A": f"n{n}_pre", "Y": names[n]})
        else:
            pins[out] = names[n]
            insts[f"g{n}"] = Instance(f"g{n}", m.cell, pins)
    for bi, box in enumerate(g.boxes):
        if box.kind == "fa":
            pins = {"A": net(box.ins[0]), "B": net(box.ins[1]), "CIN": net(box.ins[2])}
            cell = "sky130_fd_sc_hd__fa_1"
        else:
            pins = {"A": net(box.ins[0]), "B": net(box.ins[1])}
            cell = "sky130_fd_sc_hd__ha_1"
        pins.update({"SUM": names[box.outs[0] >> 1], "COUT": names[box.outs[1] >> 1]})
        insts[f"box{bi}"] = Instance(f"box{bi}", cell, pins)
    for k, (q, dl, _) in enumerate(d.latches):
        insts[f"ff{k}"] = Instance(f"ff{k}", "sky130_fd_sc_hd__dfxtp_1",
                                   {"CLK": d.clock, "D": net(dl), "Q": names[q >> 1]})
    assigns = []
    for port, lits in d.outputs.items():
        for k, lit in enumerate(lits):
            bit = f"{port}[{k}]" if len(lits) > 1 else port
            outputs.append(bit)
            src = net(lit)
            # drive the port through a buffer so every port has a cell driver
            insts[f"obuf_{bit}"] = Instance(f"obuf_{bit}", "sky130_fd_sc_hd__buf_1", {"A": src, "X": bit})
    return Netlist(module, inputs, outputs, insts, assigns)
