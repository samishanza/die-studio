"""Accelerator v2 generator (Amaranth): weight- or output-stationary systolic arrays, INT4/INT8/INT16, 0-2 PE
pipeline stages. Phase 1 of docs/plans/2026-11-27-next-phase-plan.md.

Both dataflows use the same accumulator width (`acc_width(rows, width)`: a sum of `rows` worst-case products never
overflows), so the dataflow is the only difference in what each register holds.

Pipeline stages split the multiply-accumulate:
  0: acc <= acc_in + a*b                              (one register stage)
  1: p <= a*b;                 acc <= acc_in + p      (product registered)
  2: lo <= a*b_lo, hi <= a*b_hi;  p <= lo + (hi << h);  acc <= acc_in + p
     (b split into an unsigned low half of h = width // 2 bits and a signed high half: two narrower multipliers)
Every stage of the pipeline holds still when `en` is low, so a stall freezes the array. Each stage adds one cycle of
latency to every result and nothing else; the schedules in `model_v2.py` drive both the RTL and the cycle model.

Weight-stationary (ports load, en, a_west, w_north, psum_south): weights shift down while `load` is high and stay;
activations move east, partial sums move south and leave the bottom row. A (M x K) @ W (K x N), K <= rows, N <= cols.

Output-stationary (ports clr, en, drain, a_west, b_north, c_south): `clr` zeroes every register; while `en` is high A
(row r from the west, skewed r cycles) moves east and B (column c from the north, skewed c cycles) moves south, and
each PE accumulates its own C[r][c]; while `drain` is high the accumulators shift south one row per cycle and the
bottom row is visible on `c_south`. A (M x K) @ B (K x N), M <= rows, N <= cols, K <= rows (the accumulator bound).
"""

from __future__ import annotations

from amaranth import Module, Signal, signed
from amaranth.lib import wiring
from amaranth.lib.wiring import In, Out

DATAFLOWS = ("ws", "os")
WIDTHS = (4, 8, 16)
PIPES = (0, 1, 2)


def acc_width(rows: int, width: int) -> int:
    """Bits for a sum of `rows` products of two signed `width`-bit values (worst case (-2^(w-1))^2 * rows)."""
    return (rows * (1 << (2 * width - 2))).bit_length() + 1


def name(dataflow: str, rows: int, cols: int, width: int, pipe: int) -> str:
    """Design and top-module name, e.g. v2_os4x4_i8_p1."""
    return f"v2_{dataflow}{rows}x{cols}_i{width}_p{pipe}"


def _mac(m: Module, en, a, b, acc_in, acc, width: int, pipe: int, tag: str) -> None:
    """acc <= acc_in + a*b through `pipe` extra register stages, all held while en is low."""
    if pipe == 0:
        with m.If(en):
            m.d.sync += acc.eq(acc_in + a * b)
        return
    p = Signal(signed(2 * width), name=f"{tag}_p")
    if pipe == 1:
        with m.If(en):
            m.d.sync += [p.eq(a * b), acc.eq(acc_in + p)]
        return
    h = width // 2
    lo = Signal(signed(width + h + 1), name=f"{tag}_lo")
    hi = Signal(signed(2 * width - h), name=f"{tag}_hi")
    with m.If(en):
        m.d.sync += [lo.eq(a * b[:h]), hi.eq(a * b[h:].as_signed()), p.eq(lo + (hi << h)), acc.eq(acc_in + p)]


class WSPE(wiring.Component):
    def __init__(self, width: int, acc: int, pipe: int):
        self.width, self.acc, self.pipe = width, acc, pipe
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
            m.d.sync += self.a_out.eq(self.a_in)
        _mac(m, self.en, self.a_in, w, self.psum_in, self.psum_out, self.width, self.pipe, "mac")
        return m


class OSPE(wiring.Component):
    def __init__(self, width: int, acc: int, pipe: int):
        self.width, self.acc, self.pipe = width, acc, pipe
        super().__init__({
            "clr": In(1), "en": In(1), "drain": In(1),
            "a_in": In(signed(width)), "a_out": Out(signed(width)),
            "b_in": In(signed(width)), "b_out": Out(signed(width)),
            "acc_in": In(signed(acc)), "acc_out": Out(signed(acc)),
        })

    def elaborate(self, platform):
        m = Module()
        acc = self.acc_out
        # Priority clr > drain > en; clr also zeroes the pipeline and the passing operands.
        W, P = self.width, self.pipe
        h = W // 2
        p = Signal(signed(2 * W), name="mac_p") if P >= 1 else None
        lo = Signal(signed(W + h + 1), name="mac_lo") if P == 2 else None
        hi = Signal(signed(2 * W - h), name="mac_hi") if P == 2 else None
        a, b = self.a_in, self.b_in
        with m.If(self.clr):
            m.d.sync += [acc.eq(0), self.a_out.eq(0), self.b_out.eq(0)]
            m.d.sync += [x.eq(0) for x in (p, lo, hi) if x is not None]
        with m.Elif(self.drain):
            m.d.sync += acc.eq(self.acc_in)
        with m.Elif(self.en):
            m.d.sync += [self.a_out.eq(a), self.b_out.eq(b)]
            if P == 0:
                m.d.sync += acc.eq(acc + a * b)
            elif P == 1:
                m.d.sync += [p.eq(a * b), acc.eq(acc + p)]
            else:
                m.d.sync += [lo.eq(a * b[:h]), hi.eq(a * b[h:].as_signed()), p.eq(lo + (hi << h)),
                             acc.eq(acc + p)]
        return m


class Array(wiring.Component):
    def __init__(self, dataflow: str, rows: int, cols: int, width: int, pipe: int):
        if dataflow not in DATAFLOWS or width not in WIDTHS or pipe not in PIPES:
            raise ValueError(f"unsupported configuration {dataflow} {width} {pipe}")
        self.dataflow, self.rows, self.cols, self.width, self.pipe = dataflow, rows, cols, width, pipe
        self.acc = acc_width(rows, width)
        W, A = width, self.acc
        if dataflow == "ws":
            sig = {"load": In(1), "en": In(1), "a_west": In(rows * W), "w_north": In(cols * W),
                   "psum_south": Out(cols * A)}
        else:
            sig = {"clr": In(1), "en": In(1), "drain": In(1), "a_west": In(rows * W), "b_north": In(cols * W),
                   "c_south": Out(cols * A)}
        super().__init__(sig)

    def elaborate(self, platform):
        m = Module()
        R, C, W, A = self.rows, self.cols, self.width, self.acc
        ws = self.dataflow == "ws"
        pes = [[(WSPE if ws else OSPE)(W, A, self.pipe) for _ in range(C)] for _ in range(R)]
        north = self.w_north if ws else self.b_north
        for r in range(R):
            for c in range(C):
                pe = pes[r][c]
                m.submodules[f"pe_{r}_{c}"] = pe
                m.d.comb += pe.a_in.eq(self.a_west[r * W:(r + 1) * W] if c == 0 else pes[r][c - 1].a_out)
                if ws:
                    m.d.comb += [pe.load.eq(self.load), pe.en.eq(self.en)]
                    m.d.comb += pe.w_in.eq(north[c * W:(c + 1) * W] if r == 0 else pes[r - 1][c].w_out)
                    m.d.comb += pe.psum_in.eq(0 if r == 0 else pes[r - 1][c].psum_out)
                else:
                    m.d.comb += [pe.clr.eq(self.clr), pe.en.eq(self.en), pe.drain.eq(self.drain)]
                    m.d.comb += pe.b_in.eq(north[c * W:(c + 1) * W] if r == 0 else pes[r - 1][c].b_out)
                    m.d.comb += pe.acc_in.eq(0 if r == 0 else pes[r - 1][c].acc_out)
        out = self.psum_south if ws else self.c_south
        for c in range(C):
            m.d.comb += out[c * A:(c + 1) * A].eq(pes[R - 1][c].psum_out if ws else pes[R - 1][c].acc_out)
        return m


def to_verilog(dataflow: str, rows: int, cols: int, width: int, pipe: int) -> str:
    from amaranth.back import verilog

    return verilog.convert(Array(dataflow, rows, cols, width, pipe), name=name(dataflow, rows, cols, width, pipe),
                           emit_src=False)
