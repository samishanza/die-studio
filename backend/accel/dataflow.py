"""Turn a generated array's simulation VCD into per-cycle PE frames for the dataflow animation."""

from __future__ import annotations

import bisect
import re

_PE = re.compile(r"(?:^|\.)pe_(\d+)_(\d+)$")
_FIELDS = ("a_out", "w", "psum_out")


def _signed(v: str, width: int) -> int | None:
    if not v or set(v) - set("01"):
        return None  # x or z
    n = int(v, 2)
    return n - (1 << width) if width > 1 and n >> (width - 1) else n


def frames(vcd: dict, max_cycles: int = 400) -> dict:
    """{rows, cols, cycles: [{t_ns, pe: [[[a, w, psum], ...], ...], load, en}]} sampled just after each rising edge."""
    sigs = vcd["signals"]
    pes: dict[tuple[int, int], dict[str, dict]] = {}
    top: dict[str, dict] = {}
    for s in sigs:
        base = s["name"].split("[")[0]
        if m := _PE.search(s["scope"]):
            if base in _FIELDS:
                pes.setdefault((int(m.group(1)), int(m.group(2))), {})[base] = s
        elif base in ("clk", "load", "en") and "." not in s["scope"].split(".", 1)[-1]:
            top.setdefault(base, s)
    if not pes or "clk" not in top:
        raise ValueError("no pe_<r>_<c> scopes with a_out/w/psum_out, or no clk, in this VCD")
    rows = 1 + max(r for r, _ in pes)
    cols = 1 + max(c for _, c in pes)
    edges = [t for (t, v), (_, prev) in zip(top["clk"]["changes"][1:], top["clk"]["changes"]) if v == "1" and prev == "0"]

    def at(sig: dict | None, t: int):
        if sig is None:
            return None
        ch = sig["changes"]
        i = bisect.bisect_right([c[0] for c in ch], t) - 1
        return _signed(ch[i][1], sig["width"]) if i >= 0 else None

    # a precomputed time index per signal keeps this linear in the number of samples
    index = {id(s): [c[0] for c in s["changes"]] for f in pes.values() for s in f.values()}

    def at_fast(sig: dict | None, t: int):
        if sig is None:
            return None
        i = bisect.bisect_right(index[id(sig)], t) - 1
        return _signed(sig["changes"][i][1], sig["width"]) if i >= 0 else None

    out = []
    for t in edges[:max_cycles]:
        grid = [[[at_fast(pes.get((r, c), {}).get(f), t) for f in _FIELDS] for c in range(cols)] for r in range(rows)]
        out.append({"t_ns": t * vcd["timescale_ps"] / 1000, "load": at(top.get("load"), t), "en": at(top.get("en"), t),
                    "pe": grid})
    return {"rows": rows, "cols": cols, "fields": list(_FIELDS), "cycles": out, "truncated": len(edges) > max_cycles,
            "source": "Icarus Verilog VCD of the cocotb testbench (values just after each rising clock edge)"}
