import gzip
import shutil
from pathlib import Path

import pytest

from backend.parsers.extract import (
    parse_heatmap,
    parse_instance_power,
    parse_instance_slack,
    parse_paths,
    parse_power_groups,
)
from backend.parsers.vcd import parse_vcd

FX = Path(__file__).parent / "fixtures" / "orfs-mac8-extract"
FULL = Path(__file__).parent / "fixtures" / "orfs-mac8-full"


def area(b):
    return (b[2] - b[0]) * (b[3] - b[1])


def test_power_heatmap_sums_to_the_reported_total():
    hm = parse_heatmap(FX / "heatmap_Power.csv")
    total = parse_power_groups(FX / "power.txt")["Total"]["total"]
    assert hm.unit == "uW" and hm.fidelity == "signoff-tool"
    assert sum(b[4] for b in hm.bins) == pytest.approx(total * 1e6, rel=1e-4)  # 184.493 vs 184.499 uW


def test_instance_power_sums_to_the_reported_total():
    per = parse_instance_power(FX / "instance_power.txt")
    total = parse_power_groups(FX / "power.txt")["Total"]["total"]
    assert sum(per.values()) == pytest.approx(total, rel=1e-4)
    assert per["clkbuf_1_0__f_clk"] == pytest.approx(1.06829048e-05)


def test_power_groups_match_finish_metric():
    import json

    finish = json.loads((FULL / "6_report.json").read_text())["finish__power__total"]
    assert parse_power_groups(FX / "power.txt")["Total"]["total"] == pytest.approx(finish, rel=1e-4)


def test_placement_heatmap_accounts_for_the_placed_cell_area():
    hm = parse_heatmap(FX / "heatmap_Placement.csv")
    occupied = sum(area(b) * b[4] / 100 for b in hm.bins)
    # equals the stdcell instance area in 6_report.json (4077.66 um^2); tap and fill cells are not counted
    assert occupied == pytest.approx(4077.66, rel=1e-4)


def test_rudy_is_tagged_as_an_estimate():
    assert parse_heatmap(FX / "heatmap_RUDY.csv").fidelity == "estimate"


def test_paths_use_text_slack_and_carry_geometry(tmp_path):
    with gzip.open(FX / "paths_max.json.gz") as s, open(tmp_path / "p.json", "wb") as d:
        shutil.copyfileobj(s, d)
    paths = parse_paths(tmp_path / "p.json", FX / "paths_max.txt")
    assert len(paths) == 10 and paths[0]["slack_ns"] == 10.4478  # matches finish timing.setup.ws
    p0 = paths[0]["pins"]
    assert p0[0]["pin"] == "b[2]" and p0[-1]["pin"].endswith("/D")
    assert all(0 <= p["x"] <= 99 and 0 <= p["y"] <= 99 for p in p0)
    assert p0[-1]["arrival_ns"] == pytest.approx(paths[0]["arrival_ns"], abs=0.01)


def test_instance_slack_worst_equals_reported_wns():
    s = parse_instance_slack(FX / "instance_slack.tsv")
    worst = min(v[0] for v in s.values() if v[0] is not None)
    assert worst == pytest.approx(10.4478, abs=1e-3)


def test_vcd_reads_mac8_signals(tmp_path):
    with gzip.open(FX / "mac8.vcd.gz") as s, open(tmp_path / "mac8.vcd", "wb") as d:
        shutil.copyfileobj(s, d)
    v = parse_vcd(tmp_path / "mac8.vcd")
    names = {s["name"] for s in v["signals"]}
    assert {"clk", "a[7:0]", "acc[19:0]"} <= names and v["timescale_ps"] == 1
    clk = next(s for s in v["signals"] if s["name"] == "clk")
    assert len(clk["changes"]) > 4000  # >2000 cycles of a 10 ns clock
    acc = next(s for s in v["signals"] if s["name"] == "acc[19:0]")
    assert acc["width"] == 20 and all(set(val) <= set("01xz") for _, val in acc["changes"])


ARR = Path(__file__).parent / "fixtures" / "orfs-array4x4-extract"


def test_array4x4_heatmaps_match_the_final_report():
    import json

    rep = json.loads((ARR / "6_report.json").read_text())
    power = sum(b[4] for b in parse_heatmap(ARR / "heatmap_Power.csv").bins)
    assert power == pytest.approx(rep["finish__power__total"] * 1e6, rel=1e-4)
    occupied = sum(area(b) * b[4] / 100 for b in parse_heatmap(ARR / "heatmap_Placement.csv").bins)
    assert occupied == pytest.approx(rep["finish__design__instance__area__stdcell"], rel=1e-3)
    ir = parse_heatmap(ARR / "heatmap_IRDrop.csv")
    assert ir.unit == "uV"
    worst = rep["finish__design_powergrid__drop__worst__net:VDD__corner:default"]
    assert max(b[4] for b in ir.bins) == pytest.approx(worst * 1e6, rel=1e-4)
