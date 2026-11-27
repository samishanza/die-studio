"""A small DEF reader: units, die area, components and routed nets. Enough for Layout2D's click-to-inspect.

Geometry comes from the GDS; DEF supplies names (instances, nets) and connectivity. Input is tool output, read as
data only. Unsupported sections are skipped, not guessed at.
"""

from __future__ import annotations

import gzip
import re
from dataclasses import dataclass, field
from pathlib import Path

_TOKEN = re.compile(r"[()]|[^\s()]+")


@dataclass
class Component:
    name: str
    macro: str
    status: str  # PLACED | FIXED | COVER | UNPLACED
    x: float = 0.0  # microns
    y: float = 0.0
    orient: str = "N"


@dataclass
class Segment:
    layer: str
    x1: float
    y1: float
    x2: float
    y2: float


@dataclass
class Via:
    name: str
    layer: str  # the routing layer the via was written on
    x: float
    y: float


@dataclass
class Net:
    name: str
    pins: list[tuple[str, str]] = field(default_factory=list)  # (instance or "PIN", pin)
    use: str = "SIGNAL"
    segments: list[Segment] = field(default_factory=list)
    vias: list[Via] = field(default_factory=list)


@dataclass
class Row:
    name: str
    site: str
    x: float
    y: float
    orient: str
    count: int
    step: float


@dataclass
class IoPin:
    name: str
    net: str
    direction: str
    layer: str | None = None
    x: float | None = None
    y: float | None = None


@dataclass
class Def:
    design: str = ""
    dbu: int = 1000
    die: tuple[float, float, float, float] = (0, 0, 0, 0)
    components: dict[str, Component] = field(default_factory=dict)
    nets: dict[str, Net] = field(default_factory=dict)
    rows: list[Row] = field(default_factory=list)
    pins: list[IoPin] = field(default_factory=list)


class _Toks:
    def __init__(self, text: str):
        self.t = _TOKEN.findall(text)
        self.i = 0

    def peek(self, k: int = 0) -> str | None:
        j = self.i + k
        return self.t[j] if j < len(self.t) else None

    def next(self) -> str:
        tok = self.t[self.i]
        self.i += 1
        return tok

    def skip_statement(self) -> None:
        while self.next() != ";":
            pass

    def point(self, prev: tuple[float, float] | None) -> tuple[float, float]:
        assert self.next() == "("
        vals = []
        while (tok := self.next()) != ")":
            vals.append(tok)
        x = prev[0] if vals[0] == "*" else float(vals[0])
        y = prev[1] if vals[1] == "*" else float(vals[1])
        return x, y


def parse_def(path: Path) -> Def:
    path = Path(path)
    raw = gzip.decompress(path.read_bytes()).decode(errors="replace") if path.suffix == ".gz" \
        else path.read_text(errors="replace")
    text = re.sub(r"#[^\n]*", "", raw)
    tk, d = _Toks(text), Def()
    while (tok := tk.peek()) is not None:
        if tok == "END":  # END DESIGN (other END x lines are consumed by their sections)
            tk.next()
            if tk.peek() is not None:
                tk.next()
        elif tok == "DESIGN":
            tk.next()
            d.design = tk.next()
            tk.skip_statement()
        elif tok == "UNITS":
            tk.next(), tk.next(), tk.next()  # UNITS DISTANCE MICRONS
            d.dbu = int(tk.next())
            tk.skip_statement()
        elif tok == "DIEAREA":
            tk.next()
            (x1, y1), (x2, y2) = tk.point(None), tk.point(None)
            s = d.dbu
            d.die = (x1 / s, y1 / s, x2 / s, y2 / s)
            tk.skip_statement()
        elif tok == "COMPONENTS":
            tk.next()
            tk.skip_statement()
            _components(tk, d)
        elif tok == "NETS" and tk.peek(1) != ";":
            tk.next()
            tk.skip_statement()
            _nets(tk, d)
        elif tok == "ROW":
            tk.next()
            name, site, x, y, orient = tk.next(), tk.next(), float(tk.next()), float(tk.next()), tk.next()
            count, step = 1, 0.0
            if tk.peek() == "DO":
                tk.next()
                nx = int(tk.next())
                tk.next()  # BY
                ny = int(tk.next())
                count = nx * ny
                if tk.peek() == "STEP":
                    tk.next()
                    step = float(tk.next()) / d.dbu
                    tk.next()
            d.rows.append(Row(name, site, x / d.dbu, y / d.dbu, orient, count, step))
            tk.skip_statement()
        elif tok == "PINS":
            tk.next()
            tk.skip_statement()
            _pins(tk, d)
        elif tok in ("SPECIALNETS", "VIAS", "BLOCKAGES", "GROUPS", "REGIONS", "FILLS",
                     "NONDEFAULTRULES", "PROPERTYDEFINITIONS"):
            _skip_section(tk, tok)
        else:
            tk.next()
    return d


def _skip_section(tk: _Toks, name: str) -> None:
    while not (tk.next() == "END" and tk.peek() == name):
        pass
    tk.next()


def _pins(tk: _Toks, d: Def) -> None:
    s = d.dbu
    while (tok := tk.next()) != "END":
        if tok != "-":
            continue
        pin = IoPin(name=tk.next(), net="", direction="")
        while (tok := tk.next()) != ";":
            if tok == "+" and tk.peek() == "NET":
                tk.next()
                pin.net = tk.next()
            elif tok == "+" and tk.peek() == "DIRECTION":
                tk.next()
                pin.direction = tk.next()
            elif tok == "+" and tk.peek() == "LAYER":
                tk.next()
                pin.layer = tk.next()
            elif tok == "+" and tk.peek() in ("PLACED", "FIXED"):
                tk.next()
                pin.x, pin.y = (v / s for v in tk.point(None))
        d.pins.append(pin)
    tk.next()  # PINS


def _components(tk: _Toks, d: Def) -> None:
    s = d.dbu
    while (tok := tk.next()) != "END":
        if tok != "-":
            continue
        c = Component(name=tk.next(), macro=tk.next(), status="UNPLACED")
        while (tok := tk.next()) != ";":
            if tok == "+" and tk.peek() in ("PLACED", "FIXED", "COVER"):
                c.status = tk.next()
                c.x, c.y = (v / s for v in tk.point(None))
                c.orient = tk.next()
        d.components[c.name] = c
    tk.next()  # COMPONENTS


_ROUTE_KEYS = {"ROUTED", "FIXED", "COVER", "NOSHIELD"}


def _nets(tk: _Toks, d: Def) -> None:
    s = d.dbu
    while (tok := tk.next()) != "END":
        if tok != "-":
            continue
        net = Net(name=tk.next())
        while tk.peek() == "(":
            tk.next()
            inst, pin = tk.next(), tk.next()
            while tk.next() != ")":
                pass
            net.pins.append((inst, pin))
        layer, prev = None, None
        while (tok := tk.next()) != ";":
            if tok == "+" and tk.peek() == "USE":
                tk.next()
                net.use = tk.next()
            elif tok in _ROUTE_KEYS or tok == "NEW":
                layer, prev = tk.next(), None
            elif tok == "(" and layer is not None:
                tk.i -= 1
                pt = tk.point(prev)
                if prev is not None and pt != prev:
                    net.segments.append(Segment(layer, prev[0] / s, prev[1] / s, pt[0] / s, pt[1] / s))
                prev = pt
            elif tok == "RECT":  # RECT ( dx1 dy1 dx2 dy2 ): a patch relative to the last point; not drawn here
                while tk.next() != ")":
                    pass
            elif tok == "VIRTUAL":  # a virtual (non-physical) connection to a new point
                prev = tk.point(prev)
            elif tok in ("MASK", "TAPERRULE", "STYLE", "SHAPE"):
                tk.next()
            elif tok == "TAPER":
                pass
            elif layer is not None and prev is not None and tok not in ("+",) and not tok[0].isdigit():
                net.vias.append(Via(tok, layer, prev[0] / s, prev[1] / s))
        d.nets[net.name] = net
    tk.next()  # NETS
