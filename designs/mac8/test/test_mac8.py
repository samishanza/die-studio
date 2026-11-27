"""cocotb testbench: random and corner-case vectors against the Python reference.

Run (once a simulator is available): `make -C designs/mac8/test SIM=icarus` or via the flow's `sim` stage.
"""

import random
import sys
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, ReadOnly, RisingEdge

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ref import Mac8Model  # noqa: E402

CORNERS = [(-128, -128), (-128, 127), (127, 127), (0, 0), (-1, -1), (1, -1)]


async def drive(dut, model, a, b, en=1, clear=0):
    await FallingEdge(dut.clk)  # leave the read-only phase before driving
    dut.a.value, dut.b.value, dut.en.value, dut.clear.value = a, b, en, clear
    await RisingEdge(dut.clk)
    await ReadOnly()
    expected = model.step(a, b, bool(en), bool(clear))
    got = dut.acc.value.signed_integer
    assert got == expected, f"a={a} b={b} en={en} clear={clear}: got {got}, expected {expected}"


@cocotb.test()
async def mac8_matches_reference(dut):
    cocotb.start_soon(Clock(dut.clk, 10, units="ns").start())
    dut.rst.value, dut.en.value, dut.clear.value, dut.a.value, dut.b.value = 1, 0, 0, 0, 0
    await RisingEdge(dut.clk)
    dut.rst.value = 0
    model = Mac8Model()

    for a, b in CORNERS:
        await drive(dut, model, a, b)
    for _ in range(40):  # 40 x 16384 passes 2**19 - 1: checks the accumulator wraps
        await drive(dut, model, -128, -128)
    rng = random.Random(0)
    for _ in range(2000):
        await drive(dut, model, rng.randint(-128, 127), rng.randint(-128, 127),
                    en=int(rng.random() > 0.1), clear=int(rng.random() < 0.02))
