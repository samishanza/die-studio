"""Layout2D data: GDS polygons -> per-layer rectangles, plus DEF names for click-to-inspect.

SKY130 standard-cell layouts are rectilinear; every polygon is split into axis-aligned rectangles (horizontal slabs),
so the browser draws one instanced quad per rectangle. A non-rectilinear polygon raises instead of being approximated.
"""

from __future__ import annotations

import itertools
import json
from array import array
from dataclasses import asdict, dataclass
from pathlib import Path

import gdstk

from backend.parsers.defparse import Def, parse_def
from backend.parsers.lyp import parse_lyp

LYP = Path(__file__).resolve().parents[1] / "pdk" / "sky130hd" / "sky130hd.lyp"
# Shown when the view opens; the rest are listed but off. A display choice, not a PDK fact.
DEFAULT_ON = {"diff.drawing", "tap.drawing", "poly.drawing", "li1.drawing", "mcon.drawing", "met1.drawing",
              "via.drawing", "met2.drawing", "via2.drawing", "met3.drawing", "via3.drawing", "met4.drawing",
              "via4.drawing", "met5.drawing"}


def rects_from_polygon(pts: list[tuple[float, float]]) -> list[tuple[float, float, float, float]]:
    """Split a rectilinear polygon (any winding, may be non-convex) into rectangles (x0, y0, x1, y1)."""
    n = len(pts)
    if n == 4:
        xs, ys = {p[0] for p in pts}, {p[1] for p in pts}
        if len(xs) == 2 and len(ys) == 2:
            return [(min(xs), min(ys), max(xs), max(ys))]
    vertical = []
    for i in range(n):
        (xa, ya), (xb, yb) = pts[i], pts[(i + 1) % n]
        if abs(xa - xb) < 1e-9:
            if abs(ya - yb) > 1e-9:
                vertical.append((xa, min(ya, yb), max(ya, yb)))
        elif abs(ya - yb) > 1e-9:
            raise ValueError("non-rectilinear polygon")
    ys = sorted({p[1] for p in pts})
    out = []
    for y0, y1 in itertools.pairwise(ys):
        ym = (y0 + y1) / 2
        xs = sorted(x for x, lo, hi in vertical if lo < ym < hi)
        for xa, xb in zip(xs[0::2], xs[1::2]):
            out.append((xa, y0, xb, y1))
    return out


@dataclass
class LayerInfo:
    key: str  # "68/20"
    name: str
    color: str
    on: bool
    offset: int  # rectangle index into the binary buffer
    count: int


def build_layout(gds: Path, def_path: Path, out_dir: Path,
                 abstract_sizes: dict[str, tuple[float, float]] | None = None) -> dict:
    """Write layout.bin (float32 x0,y0,x1,y1 per rect, grouped by layer) and layout.json; return the json.
    `abstract_sizes` gives the LEF size of macros that have no GDS (an abstract view), so they still get an
    outline; they are listed under "abstract_macros"."""
    lib = gdstk.read_gds(str(gds))
    top = lib.top_level()
    if len(top) != 1:
        raise ValueError(f"expected one top cell, found {[c.name for c in top]}")
    top = top[0]
    styles = parse_lyp(LYP)
    by_layer: dict[tuple[int, int], list] = {}
    for poly in top.get_polygons():
        by_layer.setdefault((poly.layer, poly.datatype), []).extend(
            rects_from_polygon([tuple(p) for p in poly.points]))
    buf, layers = array("f"), []
    for key in sorted(by_layer):
        rects = by_layer[key]
        st = styles.get(key)
        name = st.name if st else f"{key[0]}/{key[1]}"
        layers.append(LayerInfo(f"{key[0]}/{key[1]}", name, st.color if st else "#888888", name in DEFAULT_ON,
                                len(buf) // 4, len(rects)))
        for r in rects:
            buf.extend(r)

    d = parse_def(def_path)
    cell_size = {c.name: size for c in lib.cells if (size := _cell_size(c))}
    abstract = {k: v for k, v in (abstract_sizes or {}).items() if k not in cell_size}
    cell_size.update(abstract)
    meta = {
        "design": d.design, "die": d.die, "units": "um", "rect_count": len(buf) // 4,
        "layers": [asdict(x) for x in layers],
        "instances": _instances(d, cell_size),
        "nets": {n.name: {"use": n.use, "pins": n.pins,
                          "segments": [[s.layer, s.x1, s.y1, s.x2, s.y2] for s in n.segments]}
                 for n in d.nets.values()},
        "abstract_macros": sorted(abstract),
        "source": {"gds": gds.name, "def": def_path.name, "layer_map": "ORFS sky130hd.lyp @ 8ba54e723"},
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "layout.bin").write_bytes(buf.tobytes())
    (out_dir / "layout.json").write_text(json.dumps(meta))
    return meta


CELL_OUTLINE = (81, 4)  # areaid.standardc: the cell's placement outline (the full bbox includes nwell overhang)


def _cell_size(cell: gdstk.Cell) -> tuple[float, float] | None:
    outline = [p for p in cell.get_polygons(layer=CELL_OUTLINE[0], datatype=CELL_OUTLINE[1])]
    pts = [pt for p in outline for pt in p.points] if outline else None
    if pts is None:
        bb = cell.bounding_box()
        return None if bb is None else (bb[1][0] - bb[0][0], bb[1][1] - bb[0][1])
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return (float(max(xs) - min(xs)), float(max(ys) - min(ys)))


def _instances(d: Def, cell_size: dict[str, tuple[float, float]]) -> list[list]:
    """[name, macro, x0, y0, w, h] per placed component; E/W orientations swap width and height."""
    out = []
    for c in d.components.values():
        if c.status == "UNPLACED" or c.macro not in cell_size:
            continue
        w, h = cell_size[c.macro]
        if c.orient in ("E", "W", "FE", "FW"):
            w, h = h, w
        out.append([c.name, c.macro, c.x, c.y, round(w, 4), round(h, 4)])
    return out
