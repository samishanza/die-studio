"""Die Studio HTTP + WebSocket API.  Run: `.venv/bin/uvicorn backend.api.app:app --port 8000`.

Binds to localhost only by default. Every path parameter is resolved against the run index, never joined raw.
"""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, PlainTextResponse, Response
from pydantic import BaseModel

from backend.api.jobs import JobPool
from backend.flow.design import Design
from backend.flow.stages import ORFS_STAGES
from backend.geometry.layout import build_layout
from backend.store.index import find_runs, summary
from backend.store.run import Manifest

REPO = Path(__file__).resolve().parents[2]


class JobRequest(BaseModel):
    design: str
    until: str = "lvs"
    where: str = "github"  # github | dry-run


def create_app(repo: Path = REPO, pool: JobPool | None = None) -> FastAPI:
    app = FastAPI(title="Die Studio")
    runs_dir, designs_dir, cache = repo / "runs", repo / "designs", repo / "runs" / ".cache"
    state: dict[str, JobPool] = {}

    def jobs() -> JobPool:
        if "pool" not in state:
            state["pool"] = pool or JobPool(repo)
        return state["pool"]

    def run_folder(run_id: str) -> Path:
        folder = find_runs(runs_dir).get(run_id)
        if folder is None:
            raise HTTPException(404, f"no run {run_id}")
        return folder

    @app.get("/api/designs")
    def designs():
        out = []
        for f in sorted(designs_dir.glob("*/design.json")):
            d, _ = Design.load(f.parent)
            out.append({"path": f"designs/{f.parent.name}", **d.model_dump()})
        return out

    @app.get("/api/stages")
    def stages():
        return [s.name for s in ORFS_STAGES]

    @app.get("/api/runs")
    def runs():
        out = [summary(f) for f in find_runs(runs_dir).values()]
        return sorted(out, key=lambda r: r["started_at"], reverse=True)

    @app.get("/api/runs/{run_id}")
    def run(run_id: str):
        return json.loads((run_folder(run_id) / "manifest.json").read_text())

    @app.get("/api/runs/{run_id}/logs/{stage}", response_class=PlainTextResponse)
    def stage_log(run_id: str, stage: str):
        folder = run_folder(run_id)
        m = Manifest.model_validate_json((folder / "manifest.json").read_text())
        rec = next((s for s in m.stages if s.name == stage and s.log), None)
        if rec is None:
            raise HTTPException(404, f"no log for stage {stage}")
        path = (folder / rec.log).resolve()
        if folder.resolve() not in path.parents:
            raise HTTPException(400, "log path escapes the run folder")
        return PlainTextResponse(path.read_text(errors="replace"))

    def layout_dir(run_id: str) -> Path:
        folder = run_folder(run_id)
        out = cache / run_id / "layout"
        if not (out / "layout.json").exists():
            base = sorted((folder / "orfs" / "results").glob("*/*/base"))
            if not base or not (base[0] / "6_final.gds").exists():
                raise HTTPException(404, "this run has no final GDS (it did not reach finish)")
            build_layout(base[0] / "6_final.gds", base[0] / "6_final.def", out)
        return out

    @app.get("/api/pdk/sky130hd/stack")
    def stack():
        return FileResponse(REPO / "backend" / "pdk" / "sky130hd" / "stack.json", media_type="application/json")

    @app.get("/api/runs/{run_id}/layout")
    def layout_meta(run_id: str):
        return FileResponse(layout_dir(run_id) / "layout.json", media_type="application/json")

    @app.get("/api/runs/{run_id}/layout.bin")
    def layout_bin(run_id: str):
        return Response((layout_dir(run_id) / "layout.bin").read_bytes(), media_type="application/octet-stream")

    @app.post("/api/jobs")
    async def start_job(req: JobRequest):
        valid = {f"designs/{f.parent.name}" for f in designs_dir.glob("*/design.json")}
        if req.design not in valid:
            raise HTTPException(400, f"unknown design {req.design}")
        if req.until not in {s.name for s in ORFS_STAGES}:
            raise HTTPException(400, f"unknown stage {req.until}")
        if req.where == "github":
            args = ["gh-run", req.design, "--until", req.until]
        elif req.where == "dry-run":
            args = ["run", req.design, "--until", req.until, "--dry-run"]
        else:
            raise HTTPException(400, "where must be github or dry-run")
        return jobs().submit(args).public()

    @app.get("/api/jobs")
    def list_jobs():
        return [j.public() for j in sorted(jobs().jobs.values(), key=lambda j: -j.id)]

    @app.websocket("/ws/jobs/{job_id}")
    async def follow_job(ws: WebSocket, job_id: int):
        await ws.accept()
        job = jobs().jobs.get(job_id)
        if job is None:
            await ws.close(code=4404)
            return
        try:
            async for line in jobs().follow(job):
                await ws.send_json({"line": line})
            await ws.send_json({"done": True, "status": job.status, "exit_code": job.exit_code})
            await ws.close()
        except WebSocketDisconnect:
            pass

    return app


app = create_app()
