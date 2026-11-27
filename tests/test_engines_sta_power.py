"""Educational STA and power engines against OpenSTA on the real mac8 sign-off data (run 20261127T035325Z)."""

import csv
import itertools
import json
import statistics
from pathlib import Path

import pytest

from backend.engines import liberty, netlist, power, spef, sta
from backend.parsers.extract import parse_power_groups

REPO = Path(__file__).resolve().parents[1]
FIX = Path(__file__).parent / "fixtures" / "orfs-mac8-signoff"
LIB = REPO / "backend/pdk/sky130hd/sky130_fd_sc_hd__tt_025C_1v80.lib.gz"


@pytest.fixture(scope="module")
def lib(tmp_path_factory):
    return liberty.load(LIB, tmp_path_factory.mktemp("libcache"))


@pytest.fixture(scope="module")
def design(lib):
    nl = netlist.load(FIX / "6_final.v.gz")
    sdc = sta.parse_sdc((FIX / "6_final.sdc").read_text())
    timing = sta.analyse(nl, lib, spef.load(FIX / "6_final.spef.gz"), sdc)
    return nl, sdc, timing


def test_liberty_tables_and_units(lib):
    assert lib.time_unit_ns == 1.0 and lib.cap_unit_pf == 1.0 and lib.voltage == 1.8
    nand = lib.cells["sky130_fd_sc_hd__nand2_1"]
    arc = next(a for a in nand.arcs if a.related == "A" and a.to == "Y")
    t = arc.tables["cell_rise"]
    # on a grid point the lookup returns the table value exactly
    assert t.at(input_net_transition=t.index_1[2], total_output_net_capacitance=t.index_2[3]) == t.values[2][3]
    setup = next(a for a in lib.cells["sky130_fd_sc_hd__dfxtp_1"].arcs if a.kind == "setup_rising")
    with pytest.raises(KeyError):  # constraint tables are looked up by their own axis names, never guessed
        setup.tables["rise_constraint"].at(input_net_transition=0.1, total_output_net_capacitance=0.01)


def test_spef_caps_add_up():
    s = spef.load(FIX / "6_final.spef.gz")
    assert len(s.nets) == 539
    for n in s.nets.values():
        assert sum(n.node_cap.values()) == pytest.approx(n.total_cap, rel=1e-5, abs=1e-12)  # header total has 6 significant figures


def test_sta_wns_within_5_percent_of_opensta(design):
    """The Phase 5 agreement test. Measured: setup 10.4246 vs 10.4478 ns, hold 0.4797 vs 0.4768 ns."""
    _, _, r = design
    rep = json.loads((FIX / "6_report.json").read_text())
    assert r.setup_wns == pytest.approx(rep["finish__timing__setup__ws"], rel=0.05)
    assert r.hold_wns == pytest.approx(rep["finish__timing__hold__ws"], rel=0.05)


def test_sta_instance_slack_tracks_opensta(design):
    _, _, r = design
    ours = r.instance_slack()
    ref = list(csv.DictReader((FIX / "instance_slack.tsv").open(), delimiter="\t"))
    diffs = [abs(ours[row["instance"]][0] - float(row["slack_max_ns"])) for row in ref
             if row["slack_max_ns"] and row["instance"] in ours]
    assert len(diffs) > 0.9 * sum(1 for row in ref if row["slack_max_ns"])
    assert statistics.median(diffs) < 0.05 and max(diffs) < 0.25


def test_sta_critical_path_is_connected(design):
    _, _, r = design
    worst = min((e for e in r.endpoints if e.kind == "setup"), key=lambda e: e.slack)
    path = r.path(worst.pin, 0 if worst.edge == "rise" else 1)
    assert path[-1]["pin"] == worst.pin
    assert all(b["arrival"] >= a["arrival"] for a, b in itertools.pairwise(path))


def test_power_groups_within_5_percent_of_opensta(design, lib):
    nl, sdc, timing = design
    p = power.analyse(nl, lib, sdc, timing)
    ref = parse_power_groups(FIX / "power.txt")
    for g in ("Sequential", "Combinational", "Clock"):
        assert p.groups[g]["total"] == pytest.approx(ref[g]["total"], rel=0.05), g
        assert p.groups[g]["leakage"] == pytest.approx(ref[g]["leakage"], rel=0.05), g
    assert p.total == pytest.approx(ref["Total"]["total"], rel=0.05)


def test_glitch_counting_model_overestimates_arithmetic(design, lib):
    """Najm's density sum counts glitches; on the multiplier it is far above the zero-delay estimate."""
    nl, sdc, timing = design
    zd = power.analyse(nl, lib, sdc, timing)
    nj = power.analyse(nl, lib, sdc, timing, comb_model="najm")
    assert nj.groups["Combinational"]["total"] > 2 * zd.groups["Combinational"]["total"]


@pytest.mark.parametrize("expr,probs,expected", [
    ("(!A) | (!B)", {"A": 0.5, "B": 0.5}, 0.75),
    ("(A&B) | (A&CIN) | (B&CIN)", {"A": 0.5, "B": 0.5, "CIN": 0.5}, 0.5),
    ("A^B", {"A": 1.0, "B": 0.0}, 1.0),
    ("!(A1&A2 | B1)", {"A1": 1, "A2": 1, "B1": 0}, 0.0),
])
def test_liberty_functions(expr, probs, expected):
    assert power.prob_true(expr, probs) == pytest.approx(expected)


def test_zero_delay_transition_of_xor():
    # XOR flips when exactly one input flips: 2 x 0.1 x 0.9 = 0.18 with each input toggling 10% of cycles
    a = {"A": power.Activity(0.5, 0.1), "B": power.Activity(0.5, 0.1)}
    assert power.transition_prob("A^B", a) == pytest.approx(0.18)


def test_netlist_bus_pins_concatenations_and_vectors():
    n = netlist.parse("""module t(a, y); input [2:0] a; output [1:0] y; wire [1:0] w; wire q;
      M u (.x({a[2], q, 1'b0}), .z(w), .o(y[1:0])); assign w = a[1:0]; endmodule""")
    assert n.instances["u"].pins == {"x[0]": "1'b0", "x[1]": "q", "x[2]": "a[2]", "z[0]": "w[0]", "z[1]": "w[1]",
                                     "o[0]": "y[0]", "o[1]": "y[1]"}
    assert n.assigns == [("w[0]", "a[0]"), ("w[1]", "a[1]")]
