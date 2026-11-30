"""Find run folders on disk. A run lives at runs/<id>/ (local) or runs/github/<gh-run>/<id>/ (downloaded)."""

from __future__ import annotations

from pathlib import Path

from backend.gate.gate import check
from backend.store.macros import cap_manifest, designs_dir_for
from backend.store.run import Manifest


def find_runs(runs_dir: Path) -> dict[str, Path]:
    out = {}
    for m in runs_dir.glob("**/manifest.json"):
        if ".cache" in m.parts:
            continue
        out[m.parent.name] = m.parent
    return out


def outcome(status: str, m: Manifest) -> dict:
    """The gate's verdict in the terms of backend/flow/failures.py: admitted, refused, label_only (deliberately
    partial, or `lvs_unsigned`: every check passed except LVS of a hard macro the deck cannot compare) or running."""
    if status == "running":
        return {"kind": "running", "code": None}
    if status == "admitted":
        return {"kind": "admitted", "code": None}
    code = status.split(":", 1)[1] if ":" in status else None
    if code == "lvs_unsigned":
        return {"kind": "label_only", "code": "lvs_unsigned"}
    if status == "partial":
        failed = any(s.status not in ("ok", "skipped") for s in m.stages)
        return {"kind": "refused", "code": "stage_failed"} if failed else {"kind": "label_only", "code": "partial"}
    return {"kind": "refused", "code": code}


def summary(folder: Path) -> dict:
    m = cap_manifest(Manifest.model_validate_json((folder / "manifest.json").read_text()), designs_dir_for(folder))
    if m.finished_at is None:
        status = "running"
    elif m.refusal is not None:
        status = f"refused:{m.refusal.code}"
    elif not any(s.name == "lvs" for s in m.stages):
        status = "partial"
    else:  # re-check from the recorded metrics: a run is "admitted" only if the gate passes on what it recorded
        verdict = check(m)
        status = "admitted" if verdict is None else f"not admitted:{verdict.code}"
    key = {"finish": ["timing.setup.ws", "timing.hold.ws", "design.instance.area", "power.total",
                      "design.instance.utilization"], "drc": ["drc_violations"], "lvs": ["lvs_match"]}
    metrics = [m2.model_dump() for st in m.stages for m2 in st.metrics if m2.name in key.get(st.name, [])]
    return {"run_id": m.run_id, "design": m.design, "pdk": m.pdk, "executor": m.executor,
            "started_at": m.started_at, "finished_at": m.finished_at, "status": status,
            "outcome": outcome(status, m),
            "stages": [{"name": s.name, "status": s.status, "wall_s": s.wall_s} for s in m.stages],
            "key_metrics": metrics, "github_run": folder.parent.name if folder.parent.parent.name == "github" else None}
