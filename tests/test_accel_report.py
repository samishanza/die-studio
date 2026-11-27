import json
import shutil
from pathlib import Path

import pytest

from backend.accel.report import compare, roofline
from backend.store.run import Manifest

REPO = Path(__file__).resolve().parents[1]
FULL = Path(__file__).parent / "fixtures" / "orfs-mac8-full"


def metric(name, value, unit="1", stage="finish"):
    return {"name": name, "value": value, "unit": unit, "fidelity": "signoff-tool", "source": "t", "stage": stage}


def make_run(repo, design, stamp, signed=True, ws=3.0, params=None):
    folder = repo / "runs" / f"{stamp}-{design}-sky130"
    folder.mkdir(parents=True)
    finish = [metric("timing.setup.ws", ws, "ns"), metric("timing.hold.ws", 0.4, "ns"),
              metric("design.instance.area", 1000.0, "um^2"), metric("design.instance.count", 100),
              metric("power.total", 0.001, "W")]
    stages = [{"name": "finish", "command": [], "status": "ok", "metrics": finish}]
    if signed:
        stages += [{"name": "route", "command": [], "status": "ok",
                    "metrics": [metric("detailedroute.route.drc_errors", 0, stage="route")]},
                   {"name": "drc", "command": [], "status": "ok", "metrics": [metric("drc_violations", 0, stage="drc")]},
                   {"name": "lvs", "command": [], "status": "ok", "metrics": [metric("lvs_match", 1, "bool", "lvs")]}]
    m = Manifest(run_id=folder.name, design=design, pdk="sky130", library="x", design_hash="x", executor="t",
                 started_at=f"2026-11-27T{stamp[9:11]}:00:00+00:00", finished_at="2026-11-27T23:00:00+00:00",
                 stages=stages, parameters=params or {})
    (folder / "manifest.json").write_text(m.model_dump_json())


@pytest.fixture
def repo(tmp_path):
    for d in ("ws4x4", "mac8"):
        shutil.copytree(REPO / "designs" / d, tmp_path / "designs" / d)
    return tmp_path


def test_admitted_run_beats_a_newer_unsigned_one(repo):
    make_run(repo, "ws4x4", "20261127T01", signed=True, ws=3.0)
    make_run(repo, "ws4x4", "20261127T02", signed=False, ws=9.0)
    rows = compare(repo)
    assert len(rows) == 1 and rows[0]["admitted"] and rows[0]["metrics"]["setup_wns"]["value"] == 3.0


def test_unsigned_run_is_shown_but_marked(repo):
    make_run(repo, "ws4x4", "20261127T02", signed=False)
    (row,) = compare(repo)
    assert not row["admitted"] and "not admitted" in row["status"]


def test_status_says_which_checks_were_skipped(repo):
    make_run(repo, "ws4x4", "20261127T02", signed=False, params={"skipped_stages": "drc,lvs"})
    (row,) = compare(repo)
    assert row["status"] == "timing closed; DRC and LVS not run, not admitted"


def test_failed_timing_is_never_called_closed(repo):
    make_run(repo, "ws4x4", "20261127T02", signed=False, ws=-0.2, params={"skipped_stages": "drc,lvs"})
    (row,) = compare(repo)
    assert "closed" not in row["status"] and "NOT met" in row["derived"]["clock_mhz"]["source"]


def test_hand_written_designs_are_not_compared(repo):
    make_run(repo, "mac8", "20261127T01")
    assert compare(repo) == []


def test_roofline_peak_and_bandwidth(repo):
    make_run(repo, "ws4x4", "20261127T01")
    rf = roofline(repo, "ws4x4")
    f = 1e9 / json.loads((repo / "designs/ws4x4/design.json").read_text())["clock_period_ns"]
    assert rf["peak_ops"] == pytest.approx(2 * 16 * f)
    assert rf["edge_bw_bytes"] == pytest.approx((4 + 4 * 3) * f)  # 18-bit accumulators -> 3 bytes
    assert all(p["achieved_ops"] <= rf["peak_ops"] * 1.0000001 for p in rf["points"])
    with pytest.raises(LookupError):
        roofline(repo, "ws8x8")
