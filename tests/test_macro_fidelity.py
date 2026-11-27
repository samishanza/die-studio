import json

from backend.gate.gate import check
from backend.model.metric import Fidelity
from backend.store.macros import cap_manifest
from backend.store.run import Manifest


def manifest(design):
    return Manifest.model_validate({
        "run_id": "r", "design": design, "pdk": "sky130", "library": "x", "design_hash": "x", "executor": "t",
        "started_at": "2026-11-27T00:00:00+00:00", "finished_at": "2026-11-27T00:01:00+00:00",
        "stages": [{"name": "finish", "command": [], "status": "ok", "metrics": [
            {"name": "power.total", "value": 6e-4, "unit": "W", "fidelity": "signoff-tool", "source": "OpenSTA",
             "stage": "finish"}]}]})


def test_estimated_macro_caps_every_metric(tmp_path):
    (tmp_path / "cim").mkdir()
    (tmp_path / "cim" / "design.json").write_text(json.dumps({"macro": {"name": "m", "fidelity": "estimate"}}))
    (tmp_path / "plain").mkdir()
    (tmp_path / "plain" / "design.json").write_text("{}")
    capped = cap_manifest(manifest("cim"), tmp_path)
    x = capped.stages[0].metrics[0]
    assert x.fidelity is Fidelity.ESTIMATE and "estimated macro m" in x.source and x.value == 6e-4
    assert manifest("cim").stages[0].metrics[0].fidelity is Fidelity.SIGNOFF_TOOL  # the original is untouched
    assert cap_manifest(manifest("plain"), tmp_path).stages[0].metrics[0].fidelity is Fidelity.SIGNOFF_TOOL
    assert check(capped) is not None  # such a run can never be admitted
