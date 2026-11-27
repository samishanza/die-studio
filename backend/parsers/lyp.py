"""KLayout layer-properties (.lyp) reader: GDS layer/datatype -> display name and colour."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class LayerStyle:
    layer: int
    datatype: int
    name: str
    color: str
    visible: bool


_SRC = re.compile(r"^(\d+)/(\d+)")


def parse_lyp(path: Path) -> dict[tuple[int, int], LayerStyle]:
    out: dict[tuple[int, int], LayerStyle] = {}
    for p in ET.parse(path).getroot().iter("properties"):
        m = _SRC.match((p.findtext("source") or "").strip())
        if not m:
            continue
        key = (int(m.group(1)), int(m.group(2)))
        name = (p.findtext("name") or "").split(" - ")[0].strip() or f"{key[0]}/{key[1]}"
        out.setdefault(key, LayerStyle(key[0], key[1], name, p.findtext("fill-color") or "#888888",
                                       (p.findtext("visible") or "true") == "true"))
    return out
