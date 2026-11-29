"""Split KLayout DRC markers into top-level and macro-internal, for the hard-macro DRC waiver (backend/gate/gate.py).

- `gds_structures(path)` lists the cell (structure) names a GDSII file defines, read straight from its STRNAME records
  (GDSII stream format: 2-byte record length, record type 0x06, data type 0x06, ASCII name padded with NUL).
- `markers_by_cell(lyrdb)` counts the markers in a KLayout report database (`6_drc.lyrdb`) by the cell each one is
  reported in. KLayout's deep (hierarchical) DRC reports a violation inside a cell once, in that cell's coordinates.

The waiver itself is a rule, not a number: it applies only when every marker outside the macro's own cells is absent
and the in-macro count equals the macro's pinned reference count (`macros/<vendor>/drc_waivers.json`).
"""

from __future__ import annotations

import json
import struct
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

STRNAME = 0x0606


def gds_structures(path: Path) -> set[str]:
    names: set[str] = set()
    with open(path, "rb") as f:
        while True:
            head = f.read(4)
            if len(head) < 4:
                break
            length, rec = struct.unpack(">HH", head)
            if length < 4:
                raise ValueError(f"{path.name}: bad GDSII record length {length}")
            body = f.read(length - 4)
            if rec == STRNAME:
                names.add(body.rstrip(b"\0").decode("ascii"))
            elif rec == 0x0400:  # ENDLIB
                break
    return names


def markers_by_cell(lyrdb: Path) -> Counter:
    counts: Counter = Counter()
    for _, el in ET.iterparse(lyrdb, events=("end",)):
        if el.tag == "item":
            counts[(el.findtext("cell") or "").strip()] += 1
            el.clear()
    return counts


def load_waivers(repo: Path) -> list[dict]:
    """Every pinned hard-macro waiver: {macro, gds (repo-relative), reference_internal_markers, measured_in, rule}."""
    out = []
    for f in sorted((repo / "macros").glob("*/drc_waivers.json")):
        out += json.loads(f.read_text())["waivers"]
    return out


def split(lyrdb: Path, repo: Path, macros: set[str]) -> dict:
    """Markers inside each listed macro's own cells, and everything else (top level). `macros` names the hard macros
    the design instantiates; only those with a pinned waiver can be split off."""
    by_cell = markers_by_cell(lyrdb)
    internal: dict[str, int] = {}
    claimed: set[str] = set()
    ref: dict[str, int] = {}
    for w in load_waivers(repo):
        if w["macro"] not in macros:
            continue
        cells = gds_structures(repo / w["gds"])
        internal[w["macro"]] = sum(n for c, n in by_cell.items() if c in cells)
        ref[w["macro"]] = int(w["reference_internal_markers"])
        claimed |= cells
    top = sum(n for c, n in by_cell.items() if c not in claimed)
    return {"total": sum(by_cell.values()), "top": top, "internal": internal, "reference": ref}
