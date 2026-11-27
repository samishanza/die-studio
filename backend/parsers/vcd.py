"""A small VCD reader for the Waves view: scalar and vector signals, value changes, timescale."""

from __future__ import annotations

import re
from pathlib import Path

_TS = re.compile(r"(\d+)\s*(s|ms|us|ns|ps|fs)")
_UNIT_PS = {"s": 1e12, "ms": 1e9, "us": 1e6, "ns": 1e3, "ps": 1.0, "fs": 1e-3}


def parse_vcd(path: Path, max_changes: int = 2_000_000) -> dict:
    """Return {timescale_ps, end, signals: [{id, name, scope, width, changes: [[t, value], ...]}]}.

    Values are strings as written in the VCD ("0", "1", "x", or a binary vector without the "b").
    """
    text = path.read_text(errors="replace")
    head, _, body = text.partition("$enddefinitions")
    ts = _TS.search(head.split("$timescale", 1)[1]) if "$timescale" in head else None
    timescale_ps = int(ts.group(1)) * _UNIT_PS[ts.group(2)] if ts else 1.0
    scope: list[str] = []
    signals, by_id = [], {}
    for tok in re.finditer(r"\$(scope|upscope|var)\b(.*?)\$end", head, re.DOTALL):
        kind, rest = tok.group(1), tok.group(2).split()
        if kind == "scope":
            scope.append(rest[1])
        elif kind == "upscope":
            scope.pop()
        else:
            width, ident, name = int(rest[1]), rest[2], rest[3]
            sig = {"id": ident, "name": name + (rest[4] if len(rest) > 4 and rest[4].startswith("[") else ""),
                   "scope": ".".join(scope), "width": width, "changes": []}
            signals.append(sig)
            by_id.setdefault(ident, []).append(sig)
    t, n = 0, 0
    for line in body.split("\n")[1:]:
        line = line.strip()
        if not line or line.startswith("$"):
            continue
        c = line[0]
        if c == "#":
            t = int(line[1:])
            continue
        if c in "bBrR":
            value, ident = line[1:].split()
        else:
            value, ident = c, line[1:]
        for sig in by_id.get(ident, ()):
            if not sig["changes"] or sig["changes"][-1][1] != value:
                sig["changes"].append([t, value])
                n += 1
        if n > max_changes:
            raise ValueError(f"{path.name}: more than {max_changes} value changes; narrow the dump")
    return {"timescale_ps": timescale_ps, "end": t, "signals": signals}
