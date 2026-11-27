"""Weight-stationary systolic array generator (Amaranth).

Array of R x C processing elements. Weights W (K x N, K <= R, N <= C) are shifted down the columns while `load` is
high and then stay put. Activations A (M x K) enter row k from the west, skewed by k cycles, and move east; partial
sums move south and leave the bottom row. Output column n carries C[m][n] = sum_k A[m][k] * W[k][n] during cycle
m + R + n after the first activation (see `schedule` and `model.py`). Accumulators are wide enough that a full
R-term dot product of signed `width`-bit values never overflows, so results are bit-exact against NumPy.
"""

from __future__ import annotations

import math

from amaranth import Module, Signal, signed
from amaranth.lib import wiring
from amaranth.lib.wiring import In, Out


def acc_width(rows: int, width: int) -> int:
    """Bits for a sum of `rows` products of two signed `width`-bit values (worst case (-2^(w-1))^2 * rows)."""
    max_mag = rows * (1 << (2 * width - 2))
    return max_mag.bit_length() + 1  # +1 sign bit


class PE(wiring.Component):
    def __init__(self, width: int, acc: int):
        self.width, self.acc = width, acc
        super().__init__({
            "load": In(1), "en": In(1),
            "a_in": In(signed(width)), "a_out": Out(signed(width)),
            "w_in": In(signed(width)), "w_out": Out(signed(width)),
            "psum_in": In(signed(acc)), "psum_out": Out(signed(acc)),
        })

    def elaborate(self, platform):
        m = Module()
        w = Signal(signed(self.width), name="w")
        with m.If(self.load):
            m.d.sync += w.eq(self.w_in)
        m.d.comb += self.w_out.eq(w)
        with m.If(self.en):
            m.d.sync += [self.a_out.eq(self.a_in), self.psum_out.eq(self.psum_in + self.a_in * w)]
        return m


class WSArray(wiring.Component):
    def __init__(self, rows: int, cols: int, width: int = 8):
        self.rows, self.cols, self.width = rows, cols, width
        self.acc = acc_width(rows, width)
        super().__init__({
            "load": In(1),
            "en": In(1),
            "a_west": In(rows * width),  # a_west[k*width +: width] feeds row k
            "w_north": In(cols * width),  # w_north[n*width +: width] feeds column n during load
            "psum_south": Out(cols * self.acc),  # psum_south[n*acc +: acc] leaves column n
        })

    def elaborate(self, platform):
        m = Module()
        R, C, W, A = self.rows, self.cols, self.width, self.acc
        pes = [[PE(W, A) for _ in range(C)] for _ in range(R)]
        for r in range(R):
            for c in range(C):
                pe = pes[r][c]
                m.submodules[f"pe_{r}_{c}"] = pe
                m.d.comb += [pe.load.eq(self.load), pe.en.eq(self.en)]
                m.d.comb += pe.a_in.eq(self.a_west[r * W:(r + 1) * W] if c == 0 else pes[r][c - 1].a_out)
                m.d.comb += pe.w_in.eq(self.w_north[c * W:(c + 1) * W] if r == 0 else pes[r - 1][c].w_out)
                m.d.comb += pe.psum_in.eq(0 if r == 0 else pes[r - 1][c].psum_out)
        for c in range(C):
            m.d.comb += self.psum_south[c * A:(c + 1) * A].eq(pes[R - 1][c].psum_out)
        return m


def to_verilog(rows: int, cols: int, width: int = 8) -> str:
    from amaranth.back import verilog

    top = WSArray(rows, cols, width)
    return verilog.convert(top, name=f"ws{rows}x{cols}", emit_src=False)


def latency(rows: int, cols: int) -> dict[str, int]:
    """Cycle counts used by the testbench and the mapping model (checked against simulation in tests)."""
    return {"load": rows, "first_out": rows, "last_col_extra": cols - 1, "acc_width": acc_width(rows, 8)}


def log2_ceil(n: int) -> int:
    return max(1, math.ceil(math.log2(n)))
