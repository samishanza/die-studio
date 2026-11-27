import numpy as np
import pytest
from amaranth.sim import Simulator

from generators.systolic.model import WSModel, cycles, gemm_schedule, run
from generators.systolic.ws import WSArray, acc_width


def rand(rng, shape):
    return rng.integers(-128, 128, size=shape, dtype=np.int64)


@pytest.mark.parametrize("R,C", [(2, 2), (4, 4), (4, 3), (8, 8), (16, 16)])
def test_model_matches_numpy(R, C):
    rng = np.random.default_rng(R * 100 + C)
    for M, K, N in [(1, R, C), (5, R, C), (3 * R, R, C), (7, max(1, R - 1), max(1, C - 1))]:
        A, W = rand(rng, (M, K)), rand(rng, (K, N))
        out, n = run(WSModel(R, C).step, A, W, R, C)
        assert np.array_equal(out, A @ W) and n == cycles(M, R, C)


def test_worst_case_fits_the_accumulator():
    for R in (4, 8, 16):
        worst = R * 128 * 128  # every product (-128)*(-128)
        assert worst < 2 ** (acc_width(R, 8) - 1)
        A, W = np.full((2, R), -128), np.full((R, R), -128)
        out, _ = run(WSModel(R, R).step, A, W, R, R)
        assert (out == worst).all()


def test_oversized_gemm_is_rejected():
    with pytest.raises(ValueError):
        gemm_schedule(np.zeros((2, 5)), np.zeros((5, 4)), 4, 4)


def signed_field(v: int, i: int, bits: int) -> int:
    x = (v >> (i * bits)) & ((1 << bits) - 1)
    return x - (1 << bits) if x >> (bits - 1) else x


def pack(vals, bits):
    return sum((int(v) & ((1 << bits) - 1)) << (i * bits) for i, v in enumerate(vals))


@pytest.mark.parametrize("R,C", [(4, 4), (3, 5)])
def test_amaranth_rtl_matches_model_and_numpy(R, C):
    """The generated hardware, simulated by Amaranth's simulator, against the model and NumPy (bit-exact)."""
    dut = WSArray(R, C)
    A_bits = acc_width(R, 8)
    rng = np.random.default_rng(7)
    cases = [(rand(rng, (6, R)), rand(rng, (R, C))), (np.full((3, R), -128), np.full((R, C), -128)),
             (rand(rng, (2, R - 1)), rand(rng, (R - 1, C - 1)))]
    results = []

    async def bench(ctx):
        for A, W in cases:
            sched = gemm_schedule(A, W, R, C)
            out = np.zeros((A.shape[0], W.shape[1]), dtype=np.int64)
            for cyc in sched:
                ctx.set(dut.load, cyc.load)
                ctx.set(dut.en, cyc.en)
                ctx.set(dut.a_west, pack(cyc.a_west, 8))
                ctx.set(dut.w_north, pack(cyc.w_north, 8))
                await ctx.tick()
                south = ctx.get(dut.psum_south)
                for m, n in cyc.capture:
                    out[m, n] = signed_field(south, n, A_bits)
            results.append(out)

    sim = Simulator(dut)
    sim.add_clock(1e-8)
    sim.add_testbench(bench)
    sim.run()
    for (A, W), out in zip(cases, results):
        expect, _ = run(WSModel(R, C).step, A, W, R, C)
        assert np.array_equal(out, expect) and np.array_equal(out, A @ W)


@pytest.mark.parametrize("n", [4, 8, 16])
def test_committed_designs_match_the_generator(n):
    """The Verilog in designs/ is exactly what the generator emits today (no hand edits, no stale files)."""
    import hashlib
    import json
    from pathlib import Path

    from generators.systolic.ws import to_verilog

    d = Path(__file__).resolve().parents[1] / "designs" / f"ws{n}x{n}"
    assert (d / "src" / f"ws{n}x{n}.v").read_text() == to_verilog(n, n)
    gen = json.loads((d / "design.json").read_text())["generator"]
    src = (Path(__file__).resolve().parents[1] / "generators/systolic/ws.py").read_bytes()
    assert gen["ws_py_sha256"] == hashlib.sha256(src).hexdigest() and gen["acc_width"] == acc_width(n, 8)
