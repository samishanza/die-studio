"""cocotb: random GEMMs through ws16x16 against NumPy (bit-exact), using the generator's schedule."""

import json
import sys
from pathlib import Path

import cocotb
import numpy as np
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, ReadOnly, RisingEdge

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))
from generators.systolic.model import gemm_schedule

P = json.loads((Path(__file__).resolve().parents[1] / "design.json").read_text())["generator"]
R, C, ACC = P["rows"], P["cols"], P["acc_width"]


def pack(vals, bits):
    return sum((int(v) & ((1 << bits) - 1)) << (i * bits) for i, v in enumerate(vals))


def field(v, i, bits):
    x = (v >> (i * bits)) & ((1 << bits) - 1)
    return x - (1 << bits) if x >> (bits - 1) else x


@cocotb.test()
async def gemm_matches_numpy(dut):
    cocotb.start_soon(Clock(dut.clk, 10, units="ns").start())
    dut.rst.value, dut.load.value, dut.en.value, dut.a_west.value, dut.w_north.value = 1, 0, 0, 0, 0
    await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)
    dut.rst.value = 0
    rng = np.random.default_rng(0)
    cases = [(rng.integers(-128, 128, (2 * R, R)), rng.integers(-128, 128, (R, C))),
             (np.full((2, R), -128), np.full((R, C), -128)),
             (rng.integers(-128, 128, (3, max(1, R - 1))), rng.integers(-128, 128, (max(1, R - 1), max(1, C - 1))))]
    for A, W in cases:
        out = np.zeros((A.shape[0], W.shape[1]), dtype=np.int64)
        for cyc in gemm_schedule(A, W, R, C):
            dut.load.value, dut.en.value = int(cyc.load), int(cyc.en)
            dut.a_west.value, dut.w_north.value = pack(cyc.a_west, 8), pack(cyc.w_north, 8)
            await RisingEdge(dut.clk)
            await ReadOnly()
            south = int(dut.psum_south.value)
            for m, n in cyc.capture:
                out[m, n] = field(south, n, ACC)
            await FallingEdge(dut.clk)
        assert np.array_equal(out, A @ W), f"RTL {out.tolist()} != A@W {(A @ W).tolist()}"
