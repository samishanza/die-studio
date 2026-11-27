"""Educational placer, router and synthesis engines on the real mac8 data (run 20261127T035325Z)."""

import itertools
import json
import random
from pathlib import Path

import numpy as np
import pytest

from backend.engines import lef, liberty, netlist, placer, router, spef, sta, synth
from backend.parsers.defparse import parse_def
from backend.parsers.extract import parse_heatmap
from tests.designref import load_ref

REPO = Path(__file__).resolve().parents[1]
FIX = Path(__file__).parent / "fixtures" / "orfs-mac8-signoff"
PDK = REPO / "backend/pdk/sky130hd"


@pytest.fixture(scope="module")
def lib(tmp_path_factory):
    return liberty.load(PDK / "sky130_fd_sc_hd__tt_025C_1v80.lib.gz", tmp_path_factory.mktemp("libcache"))


@pytest.fixture(scope="module")
def design():
    macros, _ = lef.load(PDK / "sky130_fd_sc_hd.tlef", PDK / "sky130_fd_sc_hd_merged.lef.gz")
    return netlist.load(FIX / "6_final.v.gz"), parse_def(FIX / "6_final.def.gz"), macros


@pytest.fixture(scope="module")
def placed(design):
    nl, d, macros = design
    prob, ref = placer.problem_from_design(nl, d, macros, "clk")
    return prob, ref, placer.place(prob)


def test_placement_is_legal(placed):
    prob, _, pl = placed
    x0, _y0, x1, _y1 = prob.core
    assert np.all(pl.x - prob.width / 2 >= x0 - 1e-6) and np.all(pl.x + prob.width / 2 <= x1 + 1e-6)
    row_ys = {round(r[0] + prob.height / 2, 4) for r in prob.rows}
    assert {round(v, 4) for v in pl.y} <= row_ys
    order = np.lexsort((pl.x, pl.y))
    for a, b in itertools.pairwise(order):  # no two cells in a row overlap
        if abs(pl.y[a] - pl.y[b]) < 1e-6:
            assert pl.x[a] + prob.width[a] / 2 <= pl.x[b] - prob.width[b] / 2 + 1e-6
    for bx0, by0, bx1, by1 in prob.blockages:  # nor sit on a well tap
        on = (np.abs(pl.y - prob.height / 2 - by0) < 1e-6) & (pl.x + prob.width / 2 > bx0 + 1e-6) & \
             (pl.x - prob.width / 2 < bx1 - 1e-6)
        assert not on.any()
    sites = (pl.x - prob.width / 2 - x0) / prob.site  # every cell starts on a placement site
    assert np.all(np.abs(sites - np.round(sites)) < 1e-6)


def test_placement_wirelength_near_openroad(placed):
    """Measured: 7371 um against OpenROAD's 6102 um (1.21x). The bar: within 1.5x."""
    prob, ref, pl = placed
    rx = np.array([ref[n][0] for n in prob.names])
    ry = np.array([ref[n][1] for n in prob.names])
    assert pl.hpwl < 1.5 * placer.hpwl(prob, rx, ry)
    assert pl.snapshots[0].hpwl < pl.snapshots[-1].hpwl  # spreading costs wirelength; the animation shows it


def test_router_wirelength_near_detailed_route(design):
    """Measured: 6872 um against 6981 um routed. The bar: within 10%, no overflow."""
    nl, d, macros = design
    layers = router.layer_tracks((PDK / "sky130_fd_sc_hd.tlef").read_text())
    grid = router.make_grid(d.die, 6.9, layers)
    r = router.route(grid, router.nets_from_design(nl, d, macros))
    routed = json.loads((FIX / "5_2_route.json").read_text())["detailedroute__route__wirelength"]
    assert r.wirelength == pytest.approx(routed, rel=0.10)
    assert r.overflow == 0
    hm = parse_heatmap(FIX / "heatmap_Routing.csv")
    cong = r.congestion()
    ours = [cong[grid.cell((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)[::-1]] for b in hm.bins]
    assert np.corrcoef(ours, [b[4] for b in hm.bins])[0, 1] > 0.6


def test_router_negotiates_away_overflow(design):
    """Squeeze capacity until pattern routing overflows; negotiation must clear it."""
    nl, d, macros = design
    layers = router.layer_tracks((PDK / "sky130_fd_sc_hd.tlef").read_text())
    grid = router.make_grid(d.die, 6.9, layers, adjustment=0.85)
    r = router.route(grid, router.nets_from_design(nl, d, macros))
    assert r.snapshots[0].overflow > 0 and r.overflow < r.snapshots[0].overflow


@pytest.fixture(scope="module")
def rtl():
    return synth.flatten(synth.read_rtl([REPO / "designs/mac8/src/mac8.v"], "mac8"), "mac8")


@pytest.mark.parametrize("adder", ["ripple", "prefix"])
def test_bitblast_matches_reference_model(rtl, adder):
    d = synth.bitblast(*rtl, adder=adder)
    model = load_ref("mac8").Mac8Model()
    state, rnd = {}, random.Random(7)
    for _ in range(500):
        a, b = rnd.randrange(256), rnd.randrange(256)
        en, clear, rst = rnd.random() < 0.9, rnd.random() < 0.05, rnd.random() < 0.02
        _, state = synth.simulate(d, {"a": a, "b": b, "en": en, "clear": clear, "rst": rst}, state)
        want = model.step(a - 256 * (a > 127), b - 256 * (b > 127), en, clear, rst) & 0xFFFFF
        got = sum(v << int(n.split("[")[1][:-1]) for n, v in state.items())
        assert got == want


@pytest.mark.parametrize("width,signed", [(4, True), (4, False), (3, True)])
def test_multiplier_exhaustive(width, signed):
    ports = {"a": ("input", list(range(2, 2 + width))), "b": ("input", list(range(20, 20 + width))),
             "y": ("output", list(range(40, 40 + 2 * width)))}
    s = "1" if signed else "0"
    cells = [{"name": "m", "type": "$mul", "parameters": {"A_SIGNED": s, "B_SIGNED": s},
              "connections": {"A": ports["a"][1], "B": ports["b"][1], "Y": ports["y"][1]}}]
    for adder in ("ripple", "prefix"):
        d = synth.bitblast(ports, cells, clock="none", adder=adder)
        for a in range(1 << width):
            for b in range(1 << width):
                sa = a - (1 << width) * (signed and a >> (width - 1))
                sb = b - (1 << width) * (signed and b >> (width - 1))
                out, _ = synth.simulate(d, {"a": a, "b": b}, {})
                assert out["y"] == (sa * sb) & ((1 << 2 * width) - 1)


def test_mapping_is_correct_and_timed(rtl, lib):
    d = synth.bitblast(*rtl, adder="prefix")
    m = synth.tech_map(d, lib, goal="delay")
    assert synth.check_mapping(d, m, lib) == 0
    sdc = sta.parse_sdc((FIX / "1_synth.sdc").read_text())
    ours = sta.analyse(synth.to_netlist(d, m, lib, "mac8"), lib, spef.Spef("mac8", {}), sdc)
    abc = netlist.load(FIX / "1_2_yosys.v.gz")
    abc_area = sum(lib.cells[i.cell].area for i in abc.instances.values())
    # measured: area 3616 vs 3762 um^2, zero-wire setup slack 9.69 vs 10.79 ns at 20 ns
    assert m.area < 1.2 * abc_area
    assert ours.setup_wns > 0


def test_ws4x4_gates_match_the_array_model_cycle_by_cycle():
    """Bit-blasts the generated 4x4 array and steps it against WSModel with random load/en, including both at
    once (this test found the model using the new weight on such cycles; the hardware uses the old one)."""
    from generators.systolic.model import WSModel

    ports, cells = synth.flatten(synth.read_rtl([REPO / "designs/ws4x4/src/ws4x4.v"], "ws4x4"), "ws4x4")
    d = synth.bitblast(ports, cells)
    model, state, rnd, aw = WSModel(4, 4), {}, random.Random(11), 18

    def pack(xs):
        return sum((x & 0xFF) << (8 * k) for k, x in enumerate(xs))

    for _ in range(60):
        a = [rnd.randrange(-128, 128) for _ in range(4)]
        w = [rnd.randrange(-128, 128) for _ in range(4)]
        load, en = rnd.random() < 0.3, rnd.random() < 0.8
        _, state = synth.simulate(d, {"a_west": pack(a), "w_north": pack(w), "load": load, "en": en, "rst": 0}, state)
        want = model.step(load, en, a, w)
        out, _ = synth.simulate(d, {"rst": 0}, state)
        got = [(out["psum_south"] >> (aw * k)) & ((1 << aw) - 1) for k in range(4)]
        assert got == [int(x) & ((1 << aw) - 1) for x in want]
