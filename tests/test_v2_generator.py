"""Accelerator v2 (Phase 1): every configuration in the space, bit-exact against its cycle model and NumPy.

The pre-registration requires every generated configuration to be checked before the study starts; these tests are
that check (the RTL is the Amaranth design, simulated by Amaranth's simulator, driven by the same schedules).
"""

import json
from pathlib import Path

import numpy as np
import pytest
from amaranth.sim import Simulator

from generators.systolic.__main__ import v2_configs
from generators.systolic.model_v2 import cycles, model, run, schedule
from generators.systolic.v2 import Array, acc_width, name, to_verilog

REPO = Path(__file__).resolve().parents[1]
CONFIGS = v2_configs()


def pack(vals, bits):
    return sum((int(v) & ((1 << bits) - 1)) << (i * bits) for i, v in enumerate(vals))


def field(v: int, i: int, bits: int) -> int:
    x = (v >> (i * bits)) & ((1 << bits) - 1)
    return x - (1 << bits) if x >> (bits - 1) else x


def cases(df, n, w, seed):
    rng = np.random.default_rng(seed)
    lo, hi = -(1 << (w - 1)), 1 << (w - 1)
    m = 2 * n if df == "ws" else n  # WS streams any M; OS holds at most n rows
    out = [(rng.integers(lo, hi, (m, n)), rng.integers(lo, hi, (n, n))),
           (np.full((min(m, 3), n), lo), np.full((n, n), lo))]  # worst case: every product (-2^(w-1))^2
    if n > 2:
        out.append((rng.integers(lo, hi, (n - 1, n - 1)), rng.integers(lo, hi, (n - 1, n - 2))))  # partial tile
    return out


def test_space_has_48_configurations():
    assert len(CONFIGS) == 48 and len({name(df, n, n, w, p) for df, n, w, p in CONFIGS}) == 48


@pytest.mark.parametrize("df,n,w,p", CONFIGS)
def test_model_matches_numpy(df, n, w, p):
    for A, B in cases(df, n, w, 1):
        sched = schedule(df, A, B, n, n, p)
        assert np.array_equal(run(model(df, n, n, w, p).step, sched, A.shape[0], B.shape[1]), A @ B)
        assert len(sched) == cycles(df, A.shape[0], A.shape[1], n, n, p)


def test_worst_case_fits_the_accumulator():
    for n in (2, 6):
        for w in (4, 8, 16):
            assert n * (1 << (2 * w - 2)) < 2 ** (acc_width(n, w) - 1)


def test_oversized_gemms_are_rejected():
    with pytest.raises(ValueError):
        schedule("ws", np.zeros((2, 5)), np.zeros((5, 4)), 4, 4, 0)
    with pytest.raises(ValueError):
        schedule("os", np.zeros((5, 4)), np.zeros((4, 4)), 4, 4, 0)


@pytest.mark.parametrize("df,n,w,p", CONFIGS)
def test_rtl_matches_model_and_numpy(df, n, w, p):
    dut = Array(df, n, n, w, p)
    bits = acc_width(n, w)
    todo = cases(df, n, w, 2)
    got = []

    async def bench(ctx):
        for A, B in todo:
            out = np.zeros((A.shape[0], B.shape[1]), dtype=np.int64)
            for cyc in schedule(df, A, B, n, n, p):
                ctx.set(dut.en, cyc.en)
                ctx.set(dut.a_west, pack(cyc.west, w))
                if df == "ws":
                    ctx.set(dut.load, cyc.load)
                    ctx.set(dut.w_north, pack(cyc.north, w))
                else:
                    ctx.set(dut.clr, cyc.clr)
                    ctx.set(dut.drain, cyc.drain)
                    ctx.set(dut.b_north, pack(cyc.north, w))
                await ctx.tick()
                south = ctx.get(dut.psum_south if df == "ws" else dut.c_south)
                for m, k in cyc.capture:
                    out[m, k] = field(south, k, bits)
            got.append(out)

    sim = Simulator(dut)
    sim.add_clock(1e-8)
    sim.add_testbench(bench)
    sim.run()
    for (A, B), out in zip(todo, got):
        expect = run(model(df, n, n, w, p).step, schedule(df, A, B, n, n, p), A.shape[0], B.shape[1])
        assert np.array_equal(out, expect) and np.array_equal(out, A @ B)


@pytest.mark.parametrize("df,n,w,p", CONFIGS)
def test_committed_designs_match_the_generator(df, n, w, p):
    nm = name(df, n, n, w, p)
    d = REPO / "designs" / nm
    assert (d / "src" / f"{nm}.v").read_text() == to_verilog(df, n, n, w, p)
    g = json.loads((d / "design.json").read_text())["generator"]
    assert (g["rows"], g["width"], g["pipe"], g["acc_width"]) == (n, w, p, acc_width(n, w))


def test_accv2_space_points_name_committed_designs_and_allowed_knobs():
    from backend.explore.spaces import SPACES
    from backend.flow.knobs import make_overrides, validate

    sp = SPACES["accv2"]
    U = np.random.default_rng(0).random((200, len(sp.space.dims)))
    seen = set()
    for u in U:
        design, settings = sp.split(sp.space.decode(u))
        assert (REPO / design / "design.json").is_file()
        validate(settings)
        seen.add(design)
    assert len(seen) > 40
    over = make_overrides(validate({"MAX_ROUTING_LAYER": 3, "ABC_AREA": 1}), None, None)
    assert over == {"MAX_ROUTING_LAYER": "met3", "ABC_AREA": "1", "MIN_CLK_ROUTING_LAYER": "met2"}
    with pytest.raises(ValueError):
        validate({"MAX_ROUTING_LAYER": 2})
    assert list(sp.ref) == [4.5, 1.6, 1.1e6]  # Amendment 6: the seed-100 pilot's rule, never re-tuned


def test_accv2_objectives():
    from backend.explore.spaces import SPACES

    f = SPACES["accv2"].evaluate({"power.total": 2e-3, "design.die.area": 1e4}, {"ARRAY": 4}, 5.0)
    # 2 mW x 5 ns = 10 pJ per cycle over 32 operations
    assert f == {"pj_per_op": pytest.approx(10 / 32), "ns_per_op": 5 / 32, "die_area_um2": 1e4}


def test_reference_point_is_the_seed_100_pilot_rule():
    from backend.explore.pilot_report import report
    from backend.explore.spaces import SPACES
    from backend.explore.study import Study

    r = report(Study.load(REPO / "explore/studies/accv2-pilot-s100.json"))
    assert r["pass_20_50"] and r["refused"] == 12
    assert [r["reference_point"][k] for k in SPACES["accv2"].objectives] == list(SPACES["accv2"].ref)


def test_reference_point_rounds_up_to_two_significant_figures():
    from backend.explore.pilot_report import round_up_2sf

    for x, want in [(1.234, 1.3), (0.00123, 0.0013), (1200, 1200), (12001, 13000), (0.99, 0.99)]:
        assert round_up_2sf(x) == pytest.approx(want)
