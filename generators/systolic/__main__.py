"""Write a complete design folder for a weight-stationary array.

    python -m generators.systolic --rows 4 --cols 4 [--period-ns 10] [--util 40]
    python -m generators.systolic --v2-all      # the 48 accelerator v2 folders of Phase 1

Creates designs/ws<R>x<C>/ with generated Verilog, design.json (recording the generator and its inputs), the ORFS
config, constraints and a cocotb testbench. Generated files are committed so the flow runner does not need Amaranth.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
from pathlib import Path

from generators.systolic.ws import acc_width, to_verilog

REPO = Path(__file__).resolve().parents[2]

TEST = '''"""cocotb: random GEMMs through {name} against NumPy (bit-exact), using the generator's schedule."""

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
        assert np.array_equal(out, A @ W), f"RTL {{out.tolist()}} != A@W {{(A @ W).tolist()}}"
'''


def write(rows: int, cols: int, period_ns: float, util: int) -> Path:
    name = f"ws{rows}x{cols}"
    d = REPO / "designs" / name
    (d / "src").mkdir(parents=True, exist_ok=True)
    (d / "test").mkdir(exist_ok=True)
    verilog = to_verilog(rows, cols)
    (d / "src" / f"{name}.v").write_text(verilog)
    gen_src = (Path(__file__).parent / "ws.py").read_bytes()
    (d / "design.json").write_text(json.dumps({
        "name": name, "top": name, "pdk": "sky130", "library": "sky130_fd_sc_hd", "clock_port": "clk",
        "clock_period_ns": period_ns, "sources": [f"src/{name}.v"], "constraints": "constraint.sdc",
        "orfs_config": "config.mk", "testbench": f"test/test_{name}.py",
        "generator": {"module": "generators.systolic.ws", "dataflow": "weight-stationary", "rows": rows,
                      "cols": cols, "width": 8, "acc_width": acc_width(rows, 8),
                      "amaranth": importlib.metadata.version("amaranth"),
                      "ws_py_sha256": hashlib.sha256(gen_src).hexdigest()},
    }, indent=2) + "\n")
    (d / "constraint.sdc").write_text(
        (REPO / "designs/mac8/constraint.sdc").read_text().replace("mac8", name)
        .replace("set clk_period 20.0", f"set clk_period {period_ns}").replace("# 50 MHz to start; tighten once the first run closes.\n", ""))
    (d / "config.mk").write_text(
        (REPO / "designs/mac8/config.mk").read_text().replace("mac8", name)
        .replace("CORE_UTILIZATION = 40", f"CORE_UTILIZATION = {util}"))
    (d / "test" / "Makefile").write_text(
        (REPO / "designs/mac8/test/Makefile").read_text().replace("mac8", name).replace("MODULE = test_" + name, f"MODULE = test_{name}"))
    (d / "test" / "dump.v").write_text((REPO / "designs/mac8/test/dump.v").read_text().replace("mac8", name))
    (d / "test" / f"test_{name}.py").write_text(TEST.format(name=name))
    return d


V2_SIZES = (2, 3, 4, 6)  # Phase 1 space C (docs/research/2026-11-27-accelerator-v2-preregistration.md, section 1)
V2_WIDTHS = (4, 8)


def write_v2(dataflow: str, n: int, width: int, pipe: int, period_ns: float = 10.0, util: int = 40) -> Path:
    """An accelerator v2 design folder (generators/systolic/v2.py). No cocotb testbench: every configuration is
    checked bit-exact against its cycle model in Amaranth's simulator (tests/test_v2_generator.py)."""
    from generators.systolic import v2

    name = v2.name(dataflow, n, n, width, pipe)
    d = REPO / "designs" / name
    (d / "src").mkdir(parents=True, exist_ok=True)
    (d / "src" / f"{name}.v").write_text(v2.to_verilog(dataflow, n, n, width, pipe))
    here = Path(__file__).parent
    (d / "design.json").write_text(json.dumps({
        "name": name, "top": name, "pdk": "sky130", "library": "sky130_fd_sc_hd", "clock_port": "clk",
        "clock_period_ns": period_ns, "sources": [f"src/{name}.v"], "constraints": "constraint.sdc",
        "orfs_config": "config.mk",
        "generator": {"module": "generators.systolic.v2", "version": 2,
                      "dataflow": {"ws": "weight-stationary", "os": "output-stationary"}[dataflow],
                      "rows": n, "cols": n, "width": width, "pipe": pipe, "acc_width": v2.acc_width(n, width),
                      "amaranth": importlib.metadata.version("amaranth"),
                      "v2_py_sha256": hashlib.sha256((here / "v2.py").read_bytes()).hexdigest(),
                      "model_v2_py_sha256": hashlib.sha256((here / "model_v2.py").read_bytes()).hexdigest()},
    }, indent=2) + "\n")
    (d / "constraint.sdc").write_text(
        (REPO / "designs/mac8/constraint.sdc").read_text().replace("mac8", name)
        .replace("set clk_period 20.0", f"set clk_period {period_ns}").replace("# 50 MHz to start; tighten once the first run closes.\n", ""))
    (d / "config.mk").write_text(
        (REPO / "designs/mac8/config.mk").read_text().replace("mac8", name)
        .replace("CORE_UTILIZATION = 40", f"CORE_UTILIZATION = {util}"))
    return d


def v2_configs():
    from generators.systolic.v2 import DATAFLOWS, PIPES
    return [(df, n, w, p) for n in V2_SIZES for df in DATAFLOWS for w in V2_WIDTHS for p in PIPES]


def main() -> None:
    import sys
    if sys.argv[1:] == ["--v2-all"]:
        for cfg in v2_configs():
            print(write_v2(*cfg))
        return
    p = argparse.ArgumentParser(prog="python -m generators.systolic")
    p.add_argument("--rows", type=int, required=True)
    p.add_argument("--cols", type=int, required=True)
    p.add_argument("--period-ns", type=float, default=10.0)
    p.add_argument("--util", type=int, default=40)
    a = p.parse_args()
    print(write(a.rows, a.cols, a.period_ns, a.util))


if __name__ == "__main__":
    main()
