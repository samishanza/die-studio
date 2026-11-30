"""Hard-macro DRC waiver: markers inside the macro's own GDS cells are waived only when the top level is clean and the
in-macro count equals the pinned reference."""

import json
import struct

import pytest

from backend.flow import collect
from backend.gate.gate import check
from backend.model.metric import Fidelity, Metric
from backend.parsers.drc_cells import gds_structures, markers_by_cell
from backend.store.run import Run
from tests.test_gate import real_run


def rec(rtype: int, body: bytes = b"") -> bytes:
    if len(body) % 2:
        body += b"\0"
    return struct.pack(">HH", 4 + len(body), rtype) + body


def tiny_gds(path, names):
    data = rec(0x0002, b"\x00\x05") + rec(0x0102, b"\0" * 24) + rec(0x0206, b"LIB")
    for n in names:
        data += rec(0x0502, b"\0" * 24) + rec(0x0606, n.encode()) + rec(0x0700)
    path.write_bytes(data + rec(0x0400))


def lyrdb(path, cells):
    items = "".join(f"<item><category>'m1.4'</category><cell>{c}</cell><values><value>box: (0,0;1,1)</value>"
                    f"</values></item>" for c in cells)
    path.write_text(f"<?xml version='1.0'?><report-database><items>{items}</items></report-database>")


def test_gds_structures_and_marker_counts(tmp_path):
    tiny_gds(tmp_path / "m.gds", ["MAC", "MAC_bit", "odd"])
    assert gds_structures(tmp_path / "m.gds") == {"MAC", "MAC_bit", "odd"}
    lyrdb(tmp_path / "r.lyrdb", ["MAC_bit", "MAC_bit", "top"])
    assert markers_by_cell(tmp_path / "r.lyrdb") == {"MAC_bit": 2, "top": 1}


def _setup(tmp_path, monkeypatch, cells, reference=2):
    repo = tmp_path / "repo"
    (repo / "designs/d").mkdir(parents=True)
    (repo / "macros/v/MAC").mkdir(parents=True)
    tiny_gds(repo / "macros/v/MAC/MAC.gds", ["MAC", "MAC_bit"])
    (repo / "macros/v/drc_waivers.json").write_text(json.dumps({"rule": "t", "waivers": [
        {"macro": "MAC", "gds": "macros/v/MAC/MAC.gds", "reference_internal_markers": reference}]}))
    (repo / "designs/d/config.mk").write_text("export ADDITIONAL_GDS = $(DESIGN_DIR)/../../macros/v/MAC/MAC.gds\n")
    monkeypatch.setattr(collect, "REPO", repo)
    run = Run.create(tmp_path / "runs", "d", "sky130", library="x", design_hash="x", executor="fake")
    rep = run.folder / "orfs/reports/sky130hd/d/base"
    rep.mkdir(parents=True)
    (rep / "6_drc_count.rpt").write_text(f"{len(cells)}\n")
    lyrdb(rep / "6_drc.lyrdb", cells)
    return {m.name: m for m in collect.parse_drc(rep, run)}


def test_waived_only_when_top_clean_and_count_matches(tmp_path, monkeypatch):
    ms = _setup(tmp_path / "a", monkeypatch, ["MAC_bit", "MAC"])
    assert ms["drc_violations_top"].value == 0 and ms["drc_macro_internal.MAC"].value == 2
    assert ms["drc_waived"].value == 2 and "macro-internal DRC waived" in ms["drc_waived"].source
    assert "drc_waived" not in _setup(tmp_path / "b", monkeypatch, ["MAC_bit", "top"])  # top-level marker
    assert "drc_waived" not in _setup(tmp_path / "c", monkeypatch, ["MAC_bit"] * 3)  # count differs from reference


def _drc(run, metrics):
    st = next(s for s in run.manifest.stages if s.name == "drc")
    st.metrics = [Metric(name=n, value=v, unit="1", fidelity=Fidelity.SIGNOFF_TOOL, source="t", stage="drc")
                  for n, v in metrics.items()]
    return run.manifest


@pytest.mark.parametrize("metrics,admitted", [
    ({"drc_violations": 5, "drc_violations_top": 0, "drc_waived": 5}, True),
    ({"drc_violations": 5, "drc_violations_top": 1, "drc_waived": 5}, False),
    ({"drc_violations": 5, "drc_violations_top": 0, "drc_waived": 4}, False),
    ({"drc_violations": 5, "drc_violations_top": 0}, False),
])
def test_gate_uses_the_waiver(tmp_path, metrics, admitted):
    r = check(_drc(real_run(tmp_path), metrics))
    assert (r is None) == admitted, r



@pytest.mark.parametrize("lvs,code", [({"lvs_match": 0, "lvs_unsigned": 1}, "lvs_unsigned"),
                                      ({"lvs_match": 0}, "lvs_mismatch")])
def test_gate_lvs_unsigned(tmp_path, lvs, code):
    run = real_run(tmp_path)
    st = next(s for s in run.manifest.stages if s.name == "lvs")
    st.metrics = [Metric(name=n, value=v, unit="bool", fidelity=Fidelity.SIGNOFF_TOOL, source="t", stage="lvs")
                  for n, v in lvs.items()]
    assert check(run.manifest).code == code


def test_lvs_unsigned_is_label_only():
    from backend.flow.failures import classify
    o = classify([{"event": "start"}, {"event": "gate", "admitted": False, "code": "lvs_unsigned", "reason": "r"}])
    assert o.kind == "label_only" and o.code == "lvs_unsigned" and not o.counts

def test_cdl_masters_read_from_config(tmp_path):
    from backend.cli import cdl_masters
    (tmp_path / "config.mk").write_text("export A = 1\nexport DIE_CDL_MASTERS = /work/m/a.lvs.sp /work/m/b.sp\n")
    assert cdl_masters(tmp_path / "config.mk") == ["/work/m/a.lvs.sp", "/work/m/b.sp"]
    (tmp_path / "none.mk").write_text("export A = 1\n")
    assert cdl_masters(tmp_path / "none.mk") == []


def test_macro_current_sums_psm_sinks(tmp_path):
    from backend.flow.pdn_export import macro_current
    (tmp_path / "pg.sp").write_text("R0 a b R=1\n* Sink for u_m/vccd1\nI0 a 0 DC 2e-3\n* Sink for u_m/vccd2\n"
                                    "I1 b 0 DC 1e-3\n* Sink for c1/VPWR\nI2 b 0 DC 5e-6\nV0 a 0 DC 1.8\n")
    (tmp_path / "macros.csv").write_text("instance,master,x_um,y_um,w_um,h_um,orient\nu_m,SRAM,1,2,3,4,R0\n")
    assert macro_current(tmp_path / "pg.sp", tmp_path / "macros.csv", tmp_path / "out.csv") == 1
    row = (tmp_path / "out.csv").read_text().splitlines()[1].split(",")
    assert row[6] == "vccd1 vccd2" and abs(float(row[7]) - 3e-3) < 1e-12
