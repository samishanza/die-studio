"""cocotb: GEMMs through the array match both the cycle model and A @ B (bit-exact, 20-bit wrap)."""

import random
import sys
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, ReadOnly, RisingEdge, Timer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ref import Array4x4Model, N, gemm_schedule, matmul


def pack(vals):
    return sum((v & 0xFF) << (8 * k) for k, v in enumerate(vals))


async def read_all(dut):
    out = [[0] * N for _ in range(N)]
    for i in range(N):
        for j in range(N):
            dut.sel.value = N * i + j
            await Timer(1, units="ns")
            out[i][j] = dut.acc_out.value.signed_integer
    return out


@cocotb.test()
async def gemm_matches_reference(dut):
    cocotb.start_soon(Clock(dut.clk, 10, units="ns").start())
    dut.rst.value, dut.en.value, dut.clear.value, dut.sel.value = 1, 0, 0, 0
    dut.a_west.value, dut.b_north.value = 0, 0
    await RisingEdge(dut.clk)
    rng = random.Random(0)
    cases = [(4, -128, -128), (4, -128, 127), (8, -128, 127), (40, -128, -128)] + [(rng.randint(1, 12), -128, 127) for _ in range(20)]
    for K, lo, hi in cases:
        if lo == hi or (lo, hi) == (-128, -128):
            A = [[lo] * K for _ in range(N)]
            B = [[lo] * N for _ in range(K)]
        else:
            A = [[rng.randint(lo, hi) for _ in range(K)] for _ in range(N)]
            B = [[rng.randint(lo, hi) for _ in range(N)] for _ in range(K)]
        await FallingEdge(dut.clk)
        dut.rst.value = 0
        dut.en.value, dut.clear.value = 1, 1  # one clearing cycle with zero operands
        dut.a_west.value, dut.b_north.value = 0, 0
        model = Array4x4Model()
        model.step([0] * N, [0] * N, clear=True)
        await FallingEdge(dut.clk)
        dut.clear.value = 0
        for aw, bn in gemm_schedule(A, B):
            dut.a_west.value, dut.b_north.value = pack(aw), pack(bn)
            model.step(aw, bn)
            await FallingEdge(dut.clk)
        dut.en.value = 0
        dut.a_west.value, dut.b_north.value = 0, 0
        await ReadOnly()
        await FallingEdge(dut.clk)
        got = await read_all(dut)
        assert got == model.acc, f"K={K}: RTL {got} != cycle model {model.acc}"
        assert got == matmul(A, B), f"K={K}: RTL {got} != A@B {matmul(A, B)}"
