"""cimtile (behavioural CIM model) against backend/cim/model.py and NumPy."""
import json
import sys
from pathlib import Path

import cocotb
import numpy as np
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from backend.cim.model import CimConfig, bit_serial, reference

CFG = CimConfig(**json.loads((Path(__file__).resolve().parents[1] / "design.json").read_text())["macro"]["config"])


async def tick(dut, n=1):
    for _ in range(n):
        await RisingEdge(dut.clk)


@cocotb.test()
async def gemv_matches_reference(dut):
    cocotb.start_soon(Clock(dut.clk, 10, units="ns").start())
    rng = np.random.default_rng(4)
    for k in ("w_en", "start", "x_bits", "w_addr", "w_data"):
        getattr(dut, k).value = 0
    dut.rst.value = 1
    await tick(dut, 3)
    dut.rst.value = 0
    for trial in range(3):
        w = rng.integers(0, 1 << CFG.w_bits, (CFG.rows, CFG.cols))
        x = rng.integers(0, 1 << CFG.x_bits, CFG.rows)
        for r in range(CFG.rows):
            dut.w_en.value = 1
            dut.w_addr.value = r
            dut.w_data.value = sum(int(w[r, c]) << (c * CFG.w_bits) for c in range(CFG.cols))
            await tick(dut)
        dut.w_en.value = 0
        dut.start.value = 1
        await tick(dut)
        dut.start.value = 0
        # inputs pass through a register, so the macro sees start one cycle later and each input bit one cycle
        # after it is driven: drive bit 0 straight away, so it reaches the macro on its first compute cycle
        for t in range(CFG.x_bits):
            dut.x_bits.value = sum(((int(x[r]) >> t) & 1) << r for r in range(CFG.rows))
            await tick(dut)
        for _ in range(4):
            await tick(dut)
            if int(dut.valid.value):
                break
        assert int(dut.valid.value) == 1
        y = int(dut.y.value)
        got = [(y >> (c * CFG.acc_width)) & ((1 << CFG.acc_width) - 1) for c in range(CFG.cols)]
        want = bit_serial(CFG, x, w)[0]
        assert got == [int(v) for v in want] == [int(v) for v in reference(x, w)], (trial, got, want)
