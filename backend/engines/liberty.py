"""Liberty (.lib) reader: just enough of the format for the educational STA and power engines.

Liberty is a nested `group(args) { attr : value ; complex(v, ...) ; group ... }` format. We parse it generically,
then pull out cells, pins, NLDM timing tables and power tables. Units are taken from the library header and
converted to ns, pF, mW-free SI where needed (times stay in ns, capacitance in pF, energy in pJ as the file says).
Written from the format description; no code from OpenSTA or other Liberty readers.
"""

from __future__ import annotations

import bisect
import gzip
import pickle
import re
from dataclasses import dataclass, field
from pathlib import Path

_TOKEN = re.compile(r'"(?:[^"\\]|\\.)*"|[{}();:,]|\\\n|[^\s{}();:,"]+', re.DOTALL)


@dataclass
class Group:
    kind: str
    args: list[str]
    attrs: dict[str, object] = field(default_factory=dict)
    groups: list[Group] = field(default_factory=list)

    def sub(self, kind: str) -> list[Group]:
        return [g for g in self.groups if g.kind == kind]


def _strip(s: str) -> str:
    return s[1:-1] if len(s) >= 2 and s[0] == '"' and s[-1] == '"' else s


def parse_groups(text: str) -> Group:
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.DOTALL)
    toks = [t for t in _TOKEN.findall(text) if t != "\\\n"]
    pos = 0

    def group_body(g: Group):
        nonlocal pos
        while pos < len(toks):
            t = toks[pos]
            if t == "}":
                pos += 1
                return
            if t == ";":
                pos += 1
                continue
            name = t
            pos += 1
            if toks[pos] == ":":  # simple attribute: name : value ;
                pos += 1
                vals = []
                while toks[pos] not in (";", "}"):
                    vals.append(toks[pos])
                    pos += 1
                g.attrs[name] = _strip(" ".join(vals))
            elif toks[pos] == "(":  # complex attribute or group
                pos += 1
                args = []
                while toks[pos] != ")":
                    if toks[pos] != ",":
                        args.append(_strip(toks[pos]))
                    pos += 1
                pos += 1
                if pos < len(toks) and toks[pos] == "{":
                    pos += 1
                    child = Group(name, args)
                    group_body(child)
                    g.groups.append(child)
                else:
                    g.attrs[name] = args
            else:
                g.attrs[name] = ""

    # top level: library (name) { ... }
    assert toks[0] == "library", "not a Liberty library"
    pos = 2
    args = []
    while toks[pos] != ")":
        args.append(_strip(toks[pos]))
        pos += 1
    pos += 2  # ) {
    lib = Group("library", args)
    group_body(lib)
    return lib


def _floats(s) -> list[float]:
    if isinstance(s, list):
        s = ",".join(s)
    return [float(x) for x in re.split(r"[,\s]+", s.replace('"', "").strip()) if x]


@dataclass
class Table:
    """NLDM lookup table. index_1 is the first axis, index_2 the second (may be empty for 1-D tables)."""
    index_1: list[float]
    index_2: list[float]
    values: list[list[float]]
    var_1: str = ""
    var_2: str = ""

    def lookup(self, x1: float, x2: float = 0.0) -> float:
        """Bilinear interpolation, extrapolating linearly past the table edges (as the format intends)."""
        def bracket(axis, x):
            if len(axis) == 1:
                return 0, 0, 0.0
            i = min(max(bisect.bisect_right(axis, x) - 1, 0), len(axis) - 2)
            return i, i + 1, (x - axis[i]) / (axis[i + 1] - axis[i])
        i0, i1, t1 = bracket(self.index_1, x1)
        if not self.index_2:
            row = self.values[0] if len(self.values) == 1 else [r[0] for r in self.values]
            return row[i0] + t1 * (row[i1] - row[i0])
        j0, j1, t2 = bracket(self.index_2, x2)
        v = self.values
        a = v[i0][j0] + t2 * (v[i0][j1] - v[i0][j0])
        b = v[i1][j0] + t2 * (v[i1][j1] - v[i1][j0])
        return a + t1 * (b - a)

    def at(self, **axes: float) -> float:
        """Look up by the template's variable names, e.g. at(input_net_transition=s,
        total_output_net_capacitance=c) or at(related_pin_transition=s1, constrained_pin_transition=s2).
        A scalar table ignores its arguments; a missing variable is an error, never guessed."""
        if not self.var_1:
            return self.values[0][0] if not self.index_2 else self.lookup(0.0, 0.0)
        if not self.index_2:
            return self.lookup(axes[self.var_1])
        return self.lookup(axes[self.var_1], axes[self.var_2])


@dataclass
class Arc:
    related: str
    to: str
    kind: str  # combinational | rising_edge | falling_edge | setup_rising | hold_rising | ...
    sense: str  # positive_unate | negative_unate | non_unate
    tables: dict[str, Table]  # cell_rise, cell_fall, rise_transition, fall_transition, rise_constraint, fall_constraint


@dataclass
class PowerArc:
    related: str  # "" for pin-only (input pin) internal power
    rise: Table | None
    fall: Table | None
    when: str = ""


@dataclass
class Pin:
    name: str
    direction: str
    cap: float
    function: str = ""
    is_clock: bool = False
    power: list[PowerArc] = field(default_factory=list)


@dataclass
class Cell:
    name: str
    area: float
    leakage: float  # cell_leakage_power, library power unit
    pins: dict[str, Pin]
    arcs: list[Arc]
    leakage_when: list[tuple[str, float]] = field(default_factory=list)
    sequential: bool = False
    next_state: str = ""

    def arcs_to(self, pin: str) -> list[Arc]:
        return [a for a in self.arcs if a.to == pin]


@dataclass
class Library:
    name: str
    time_unit_ns: float
    cap_unit_pf: float
    leakage_unit_w: float
    voltage: float
    cells: dict[str, Cell]
    thresholds: dict[str, float]
    default_wire_load: str = ""


def _unit(s: str, table: dict[str, float]) -> float:
    m = re.match(r"\s*([\d.]+)\s*([a-zA-Z]+)", s)
    return float(m.group(1)) * table[m.group(2).lower()]


def _table(g: Group, templates: dict[str, Group]) -> Table:
    tmpl = templates.get(g.args[0]) if g.args else None
    def attr(name, src):
        return _floats(src.attrs[name]) if src is not None and name in src.attrs else []
    i1 = attr("index_1", g) or attr("index_1", tmpl)
    i2 = attr("index_2", g) or attr("index_2", tmpl)
    rows = g.attrs.get("values", [])
    if isinstance(rows, str):
        rows = [rows]
    values = [_floats(r) for r in rows]
    if i2 and len(values) == 1 and len(values[0]) == len(i1) * len(i2):
        flat = values[0]
        values = [flat[k * len(i2):(k + 1) * len(i2)] for k in range(len(i1))]
    var1 = tmpl.attrs.get("variable_1", "") if tmpl else ""
    var2 = tmpl.attrs.get("variable_2", "") if tmpl else ""
    if g.args and g.args[0] == "scalar":
        i1, i2, values, var1, var2 = [0.0], [], [[values[0][0]]], "", ""
    return Table(i1, i2, values, var1, var2)


def build(lib: Group) -> Library:
    a = lib.attrs
    time_ns = _unit(a.get("time_unit", "1ns"), {"ns": 1, "ps": 1e-3, "us": 1e3})
    cap = lib.attrs.get("capacitive_load_unit", ["1", "pf"])
    cap_pf = float(cap[0]) * {"pf": 1, "ff": 1e-3}[cap[1].lower()]
    leak_w = _unit(a.get("leakage_power_unit", "1nW"), {"w": 1, "mw": 1e-3, "uw": 1e-6, "nw": 1e-9, "pw": 1e-12})
    templates = {g.args[0]: g for kind in ("lu_table_template", "power_lut_template")
                 for g in lib.sub(kind) if g.args}
    thresholds = {k: float(v) for k, v in a.items() if k.startswith(("slew_", "input_threshold", "output_threshold"))}
    cells: dict[str, Cell] = {}
    for cg in lib.sub("cell"):
        pins: dict[str, Pin] = {}
        arcs: list[Arc] = []
        for pg in cg.sub("pin"):
            name = pg.args[0]
            pin = Pin(name, pg.attrs.get("direction", ""), float(pg.attrs.get("capacitance", 0) or 0),
                      pg.attrs.get("function", ""), pg.attrs.get("clock", "") == "true")
            for tg in pg.sub("timing"):
                tables = {t.kind: _table(t, templates) for t in tg.groups
                          if t.kind in ("cell_rise", "cell_fall", "rise_transition", "fall_transition",
                                        "rise_constraint", "fall_constraint")}
                for rel in str(tg.attrs.get("related_pin", "")).split():
                    arcs.append(Arc(rel, name, tg.attrs.get("timing_type", "combinational"),
                                    tg.attrs.get("timing_sense", "non_unate"), tables))
            for ig in pg.sub("internal_power"):
                r = next((t for t in ig.groups if t.kind == "rise_power"), None)
                f = next((t for t in ig.groups if t.kind == "fall_power"), None)
                pin.power.append(PowerArc(ig.attrs.get("related_pin", ""),
                                          _table(r, templates) if r else None,
                                          _table(f, templates) if f else None, ig.attrs.get("when", "")))
            pins[name] = pin
        ff = cg.sub("ff") + cg.sub("latch")
        leak_when = [(lg.attrs.get("when", ""), float(lg.attrs.get("value", 0))) for lg in cg.sub("leakage_power")]
        cells[cg.args[0]] = Cell(cg.args[0], float(cg.attrs.get("area", 0) or 0),
                                 float(cg.attrs.get("cell_leakage_power", 0) or 0), pins, arcs, leak_when,
                                 bool(ff), ff[0].attrs.get("next_state", "") if ff else "")
    volt = float(a.get("nom_voltage", 0) or 0)
    return Library(lib.args[0] if lib.args else "", time_ns, cap_pf, leak_w, volt, cells, thresholds)


def load(path: str | Path, cache_dir: str | Path | None = None) -> Library:
    """Parse a .lib or .lib.gz, caching the result as a pickle keyed by file size and mtime."""
    path = Path(path)
    cache = None
    if cache_dir is not None:
        st = path.stat()
        cache = Path(cache_dir) / f"{path.name}.{st.st_size}.{int(st.st_mtime)}.pkl"
        if cache.exists():
            return pickle.loads(cache.read_bytes())
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt") as f:
        lib = build(parse_groups(f.read()))
    if cache is not None:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_bytes(pickle.dumps(lib))
    return lib
