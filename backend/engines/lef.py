"""Minimal LEF reader: cell (MACRO) class and size, and placement sites. Enough for the educational placer."""

from __future__ import annotations

import gzip
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Macro:
    name: str
    cls: str  # CORE, CORE WELLTAP, CORE SPACER, BLOCK ...
    width: float  # microns
    height: float


def parse(text: str) -> tuple[dict[str, Macro], dict[str, tuple[float, float]]]:
    """Line-based: track the open MACRO or SITE, take its CLASS and SIZE, close it at `END <name>`."""
    macros: dict[str, Macro] = {}
    sites: dict[str, tuple[float, float]] = {}
    kind = name = None
    cls = ""
    size = None
    depth_name = None
    for raw in text.splitlines():
        f = raw.split()
        if not f:
            continue
        if kind is None:
            if f[0] in ("MACRO", "SITE") and len(f) >= 2:
                kind, name, cls, size, depth_name = f[0], f[1], "", None, f[1]
            continue
        if f[0] == "END" and len(f) >= 2 and f[1] == depth_name:
            if size:
                if kind == "MACRO":
                    macros[name] = Macro(name, cls, size[0], size[1])
                else:
                    sites[name] = size
            kind = None
            continue
        if f[0] == "CLASS" and not cls:
            cls = " ".join(f[1:]).rstrip(";").strip()
        elif f[0] == "SIZE" and size is None and len(f) >= 4 and f[2] == "BY":
            size = (float(f[1]), float(f[3].rstrip(";")))
    return macros, sites


def load(*paths: str | Path) -> tuple[dict[str, Macro], dict[str, tuple[float, float]]]:
    macros, sites = {}, {}
    for p in paths:
        p = Path(p)
        text = gzip.decompress(p.read_bytes()).decode() if p.suffix == ".gz" else p.read_text()
        m, s = parse(text)
        macros.update(m)
        sites.update(s)
    return macros, sites
