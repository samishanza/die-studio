from pathlib import Path

import pytest

from backend.geometry.fold3d import fold, macros_for

REPO = Path(__file__).resolve().parents[1]
FIX = Path(__file__).parent / "fixtures" / "orfs-mac8-signoff"


@pytest.fixture(scope="module")
def result():
    return fold(FIX / "6_final.def.gz", FIX / "6_final.v.gz", macros_for(REPO / "backend/pdk/sky130hd"))


def test_fold_halves_the_footprint(result):
    assert result["footprint_um2"] == pytest.approx(result["footprint_2d_um2"] / 2)
    assert result["fidelity"] == "estimate"


def test_bonds_are_crossing_nets_and_sit_in_the_footprint(result):
    x0, y0, _, y1 = result["die"]
    assert 0 < result["bonds"] < result["nets"]
    assert all(x0 - 1e-6 <= x <= result["fold_x"] + 1e-6 and y0 <= y <= y1 for x, y in result["bond_xy"])


def test_folding_never_lengthens_a_net_in_x(result):
    # mirroring about the fold can only shrink each net's x-span, so total HPWL cannot grow
    assert result["hpwl_3d_um"] <= result["hpwl_2d_um"] + 1e-6


def test_folding_at_the_die_edge_changes_nothing():
    r = fold(FIX / "6_final.def.gz", FIX / "6_final.v.gz", macros_for(REPO / "backend/pdk/sky130hd"), fold_x=1e6)
    assert r["bonds"] == 0 and r["hpwl_3d_um"] == pytest.approx(r["hpwl_2d_um"])
