import gzip
import json
import shutil
from pathlib import Path

import pytest

from backend.geometry.layout import build_layout, rects_from_polygon
from backend.parsers.defparse import parse_def

FX = Path(__file__).parent / "fixtures" / "orfs-mac8-layout"


@pytest.fixture(scope="module")
def files(tmp_path_factory):
    d = tmp_path_factory.mktemp("lay")
    for name in ("6_final.def", "6_final.gds"):
        with gzip.open(FX / f"{name}.gz") as src, open(d / name, "wb") as dst:
            shutil.copyfileobj(src, dst)
    return d


def test_def_header_components_and_nets(files):
    d = parse_def(files / "6_final.def")
    assert (d.design, d.dbu, d.die) == ("mac8", 1000, (0.0, 0.0, 98.985, 98.985))
    assert len(d.components) == 1415 and len(d.nets) == 539
    c = d.components["FILLER_0_0"]
    assert (c.macro, c.x, c.y, c.orient) == ("sky130_fd_sc_hd__fill_8", 1.38, 2.72, "N")


def test_def_routed_net_matches_the_text(files):
    n = parse_def(files / "6_final.def").nets["_000_"]
    assert n.pins == [("_701_", "A"), ("_700_", "A"), ("_699_", "A"), ("_534_", "X")]
    assert [(s.layer, s.x1, s.y1, s.x2, s.y2) for s in n.segments][:2] == [
        ("met1", 26.91, 82.11, 28.75, 82.11), ("met2", 26.91, 80.07, 26.91, 82.11)]
    assert len(n.segments) == 5 and len(n.vias) == 6 and n.vias[0].name == "L1M1_PR_MR"


def test_rectilinear_split():
    assert rects_from_polygon([(0, 0), (2, 0), (2, 1), (1, 1), (1, 2), (0, 2)]) == [(0, 0, 2, 1), (0, 1, 1, 2)]
    u = [(0, 0), (3, 0), (3, 2), (2, 2), (2, 1), (1, 1), (1, 2), (0, 2)]  # a U shape
    assert sorted(rects_from_polygon(u)) == [(0, 0, 3, 1), (0, 1, 1, 2), (2, 1, 3, 2)]
    with pytest.raises(ValueError):
        rects_from_polygon([(0, 0), (2, 0), (1, 1)])


def test_layout_build_on_real_mac8(files, tmp_path):
    m = build_layout(files / "6_final.gds", files / "6_final.def", tmp_path)
    assert m["rect_count"] * 16 == (tmp_path / "layout.bin").stat().st_size
    layers = {x["name"]: x for x in m["layers"]}
    assert layers["met1.drawing"]["on"] and not layers["nsdm.drawing"]["on"]
    assert sum(x["count"] for x in m["layers"]) == m["rect_count"]
    inst = {i[0]: i for i in m["instances"]}
    assert inst["FILLER_0_0"][4:] == [3.68, 2.72]  # 8 sites x 0.46 um, one 2.72 um row
    assert len(json.loads((tmp_path / "layout.json").read_text())["nets"]) == 539
