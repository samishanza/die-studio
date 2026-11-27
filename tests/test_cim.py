import json
from pathlib import Path

import numpy as np
import pytest

from backend.cim.model import CimConfig, bit_serial, estimate, pin_list, reference, write_lef, write_liberty
from backend.engines import lef, liberty

REPO = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def lib(tmp_path_factory):
    return liberty.load(REPO / "backend/pdk/sky130hd/sky130_fd_sc_hd__tt_025C_1v80.lib.gz",
                        tmp_path_factory.mktemp("lc"))


@pytest.mark.parametrize("cfg", [CimConfig(16, 4, 4, 4), CimConfig(8, 3, 2, 5), CimConfig(33, 2, 1, 1)])
def test_bit_serial_equals_matrix_product(cfg):
    rng = np.random.default_rng(cfg.rows)
    for _ in range(20):
        x = rng.integers(0, 1 << cfg.x_bits, cfg.rows)
        w = rng.integers(0, 1 << cfg.w_bits, (cfg.rows, cfg.cols))
        y, trace = bit_serial(cfg, x, w)
        assert (y == reference(x, w)).all() and len(trace) == cfg.x_bits
        assert y.max() < 1 << cfg.acc_width  # the accumulator never overflows


def test_estimate_scales_and_is_tagged(lib):
    small, big = estimate(CimConfig(16, 4, 4, 4), lib), estimate(CimConfig(64, 16, 4, 4), lib)
    assert small["fidelity"] == "estimate" and len(small["assumptions"]) >= 4
    assert big["area_um2"] > 10 * small["area_um2"]
    assert big["min_period_ns"] > small["min_period_ns"]  # deeper adder tree, wider accumulator
    assert small["cells"]["dlxtp_1"] == 16 * 4 * 4


def test_views_parse_and_pins_fit(lib, tmp_path):
    cfg = CimConfig(16, 4, 4, 4)
    est = estimate(cfg, lib)
    text = write_lef(cfg, est)
    macros, _ = lef.parse(text)
    m = macros[cfg.name]
    assert m.cls == "BLOCK" and m.width * m.height >= est["area_um2"] * 0.98
    assert text.count("  PIN ") == sum(w for _, _, w in pin_list(cfg)) + 2  # every bit, plus VPWR and VGND
    import re
    for num in re.findall(r"RECT ([-\d. ]+);", text):  # every shape on the 5 nm manufacturing grid
        for v in num.split():
            assert abs(float(v) / 0.005 - round(float(v) / 0.005)) < 1e-6, v
    cell = liberty.build(liberty.parse_groups(write_liberty(cfg, est, lib))).cells[cfg.name]
    assert cell.area == pytest.approx(est["area_um2"], rel=1e-3)
    assert any(a.kind == "setup_rising" for a in cell.arcs)


def test_generated_design_is_current():
    d = json.loads((REPO / "designs/cim16x4/design.json").read_text())
    assert d["macro"]["fidelity"] == "estimate"
    assert (REPO / "designs/cim16x4/macro" / f"{d['macro']['name']}.lef").exists()
