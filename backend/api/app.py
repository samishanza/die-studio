"""Die Studio HTTP + WebSocket API.  Run: `.venv/bin/uvicorn backend.api.app:app --port 8000`.

Binds to localhost only by default. Every path parameter is resolved against the run index, never joined raw.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, PlainTextResponse, Response
from pydantic import BaseModel

from backend.api.jobs import JobPool
from backend.engines import compare as engines
from backend.flow.design import Design
from backend.flow.stages import ORFS_STAGES
from backend.geometry.layout import build_layout
from backend.parsers.defparse import parse_def
from backend.parsers.extract import (
    parse_heatmap,
    parse_instance_power,
    parse_instance_slack,
    parse_paths,
    parse_power_groups,
)
from backend.parsers.vcd import parse_vcd
from backend.store.index import find_runs, summary
from backend.store.run import Manifest

REPO = Path(__file__).resolve().parents[2]


class SourceEdit(BaseModel):
    text: str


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
        from backend.store.macros import cap_manifest
        folder = run_folder(run_id)
        m = Manifest.model_validate_json((folder / "manifest.json").read_text())
        return json.loads(cap_manifest(m, designs_dir).model_dump_json())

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
            from backend.engines import lef as lef_mod
            design_lefs = sorted((designs_dir / base[0].parent.name / "macro").glob("*.lef"))
            sizes = {m.name: (m.width, m.height) for m in lef_mod.load(*design_lefs)[0].values()} if design_lefs else {}
            build_layout(base[0] / "6_final.gds", base[0] / "6_final.def", out, sizes)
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

    def extract_dir(run_id: str) -> Path:
        hits = sorted((run_folder(run_id) / "orfs" / "reports").glob("*/*/base/die_extract"))
        if not hits:
            raise HTTPException(404, "this run has no extract step (runs from before Phase 3 do not)")
        return hits[0]

    @app.get("/api/runs/{run_id}/heatmaps")
    def heatmaps(run_id: str):
        out = {}
        for f in sorted(extract_dir(run_id).glob("heatmap_*.csv")):
            hm = parse_heatmap(f)
            if hm.bins:  # an empty heatmap (e.g. IR drop without a layer) is listed as missing, not as zeros
                out[hm.name] = {"unit": hm.unit, "fidelity": hm.fidelity, "bins": hm.bins,
                                "source": f"OpenROAD gui::dump_heatmap {hm.name}"}
        return out

    @app.get("/api/runs/{run_id}/paths")
    def paths(run_id: str, kind: str = "max"):
        if kind not in ("max", "min"):
            raise HTTPException(400, "kind is max or min")
        d = extract_dir(run_id)
        text = d / f"paths_{kind}.txt"
        return parse_paths(d / f"paths_{kind}.json", text if text.exists() else None)

    @app.get("/api/runs/{run_id}/instance_metrics")
    def instance_metrics(run_id: str):
        d = extract_dir(run_id)
        return {"slack": parse_instance_slack(d / "instance_slack.tsv"),
                "power_w": parse_instance_power(d / "instance_power.txt"),
                "source": "OpenSTA via extract.tcl (default switching activity for power)"}

    @app.get("/api/runs/{run_id}/power")
    def power(run_id: str):
        return {"groups_w": parse_power_groups(extract_dir(run_id) / "power.txt"),
                "source": "OpenSTA report_power, default switching activity", "fidelity": "signoff-tool"}

    @app.get("/api/runs/{run_id}/waves")
    def waves(run_id: str):
        vcds = sorted((run_folder(run_id) / "sim").glob("*.vcd"))
        if not vcds:
            raise HTTPException(404, "this run has no simulation waveform")
        return {"file": vcds[0].name, **parse_vcd(vcds[0])}

    @app.get("/api/accel/compare")
    def accel_compare():
        from backend.accel.report import compare

        return compare(repo)

    @app.get("/api/accel/roofline")
    def accel_roofline(design: str):
        from backend.accel.report import roofline

        try:
            return roofline(repo, design)
        except LookupError as e:
            raise HTTPException(404, str(e)) from e

    @app.get("/api/cim/estimates")
    def cim_estimates():
        from backend.cim.model import CimConfig, estimate
        from backend.engines import liberty as lib_mod
        lib = lib_mod.load(REPO / "backend/pdk/sky130hd/sky130_fd_sc_hd__tt_025C_1v80.lib.gz", cache / "liberty")
        rows = []
        for cfg in (CimConfig(16, 4, 4, 4), CimConfig(64, 16, 4, 4), CimConfig(64, 16, 8, 8), CimConfig(128, 32, 4, 4)):
            e = estimate(cfg, lib)
            rows.append({k: e[k] for k in ("config", "cells", "area_um2", "min_period_ns", "fmax_mhz",
                                            "energy_per_cycle_pj", "power_w_at_fmax", "throughput_gops",
                                            "tops_per_w", "critical_path")})
        return {"rows": rows, "fidelity": "estimate", "assumptions": e["assumptions"],
                "source": "Die Studio CIM cost model built from SKY130 HD Liberty cells (backend/cim/model.py)"}

    @app.get("/api/runs/{run_id}/dataflow")
    def dataflow(run_id: str, max_cycles: int = 400):
        """Per-PE register values at each rising clock edge, from the simulation VCD of a generated array."""
        vcds = sorted((run_folder(run_id) / "sim").glob("*.vcd"))
        if not vcds:
            raise HTTPException(404, "this run has no simulation waveform")
        from backend.accel.dataflow import frames

        try:
            return frames(parse_vcd(vcds[0]), max_cycles)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e

    @app.get("/api/runs/{run_id}/floorplan")
    def floorplan(run_id: str):
        base = sorted((run_folder(run_id) / "orfs" / "results").glob("*/*/base"))
        if not base or not (base[0] / "6_final.def").exists():
            raise HTTPException(404, "this run has no final DEF")
        d = parse_def(base[0] / "6_final.def")
        rows = d.rows
        core = (min(r.x for r in rows), min(r.y for r in rows),
                max(r.x + r.count * r.step for r in rows), max(r.y for r in rows) + 2.72) if rows else None
        return {"die": d.die, "core": core, "core_note": "core from DEF rows (row height 2.72 um, unithd)",
                "rows": [r.__dict__ for r in rows], "pins": [p.__dict__ for p in d.pins]}

    def design_folder(name: str) -> Path:
        folder = designs_dir / name
        if not (folder / "design.json").is_file() or folder.parent != designs_dir:
            raise HTTPException(404, f"no design {name}")
        return folder

    @app.get("/api/designs/{name}/sources")
    def sources(name: str):
        folder = design_folder(name)
        d, _ = Design.load(folder)
        return [{"path": p, "text": (folder / p).read_text()} for p in [*d.sources, d.constraints]]

    @app.put("/api/designs/{name}/sources/{path:path}")
    def save_source(name: str, path: str, edit: SourceEdit):
        folder = design_folder(name)
        d, _ = Design.load(folder)
        if path not in [*d.sources, d.constraints]:  # only files design.json names; never an arbitrary path
            raise HTTPException(400, f"{path} is not a source of {name}")
        (folder / path).write_text(edit.text)
        return {"saved": path, "bytes": len(edit.text.encode())}

    # --- educational engines beside the real tools (Phase 5) ---------------------------------------------------
    def engine_files(run_id: str) -> engines.RunFiles:
        try:
            return engines.RunFiles(run_folder(run_id), cache)
        except FileNotFoundError as e:
            raise HTTPException(404, str(e)) from e
        except ValueError as e:
            raise HTTPException(422, str(e)) from e

    def engine_call(fn, *args, **kw):
        try:
            return fn(*args, **kw)
        except FileNotFoundError as e:
            raise HTTPException(404, str(e)) from e
        except (ValueError, NotImplementedError) as e:
            raise HTTPException(422, str(e)) from e

    @app.get("/api/engines/runs")
    def engine_runs():
        out = []
        for rid, folder in sorted(find_runs(runs_dir).items(), reverse=True):
            base = sorted((folder / "orfs" / "results").glob("*/*/base"))
            if base and (base[0] / "6_final.v").exists() and (base[0] / "6_final.spef").exists():
                has_extract = bool(sorted((folder / "orfs" / "reports").glob("*/*/base/die_extract")))
                out.append({"run_id": rid, "design": base[0].parent.name, "extract": has_extract})
        return out

    @app.get("/api/runs/{run_id}/engines/sta")
    def engine_sta(run_id: str):
        return engine_call(engines.sta_compare, engine_files(run_id))

    @app.get("/api/runs/{run_id}/engines/power")
    def engine_power(run_id: str, model: str = "zero_delay"):
        return engine_call(engines.power_compare, engine_files(run_id), model)

    @app.get("/api/runs/{run_id}/engines/placer")
    def engine_placer(run_id: str):
        return engine_call(engines.placer_compare, engine_files(run_id))

    @app.get("/api/runs/{run_id}/engines/router")
    def engine_router(run_id: str, adjustment: float = 0.5):
        return engine_call(engines.router_compare, engine_files(run_id), round(adjustment, 2))

    @app.get("/api/runs/{run_id}/engines/synth")
    def engine_synth(run_id: str, adder: str = "prefix", goal: str = "delay"):
        rf = engine_files(run_id)
        folder = design_folder(rf.design)
        d, _ = Design.load(folder)
        return engine_call(engines.synth_compare, rf, folder, list(d.sources), d.top, adder, goal)

    # --- two-tier 3D estimate (Phase 7) ------------------------------------------------------------------------
    @app.get("/api/runs/{run_id}/fold3d")
    def fold3d(run_id: str):
        from backend.geometry.fold3d import fold, macros_for
        folder = run_folder(run_id)
        out = cache / run_id / "fold3d.json"
        if out.exists():
            return json.loads(out.read_text())
        base = sorted((folder / "orfs" / "results").glob("*/*/base"))
        if not base or not (base[0] / "6_final.def").exists():
            raise HTTPException(404, "this run has no final DEF (it did not reach finish)")
        design = base[0].parent.name
        extra = sorted((designs_dir / design / "macro").glob("*.lef")) if (designs_dir / design).is_dir() else []
        try:
            r = fold(base[0] / "6_final.def", base[0] / "6_final.v", macros_for(REPO / "backend/pdk/sky130hd", extra))
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(r))
        return r

    # --- design-space exploration (Phase 6) ----------------------------------------------------------------------
    studies_dir = repo / "explore" / "studies"

    def finite(x):
        """JSON has no NaN or infinity: a missing or unbounded objective goes out as null."""
        if isinstance(x, float):
            return x if math.isfinite(x) else None
        if isinstance(x, dict):
            return {k: finite(v) for k, v in x.items()}
        if isinstance(x, list | tuple):
            return [finite(v) for v in x]
        return x

    def study_summary(path):
        from backend.explore.study import Study
        st = Study.load(path)
        front = {e.key for e in st.front()}
        evals = [{**e.__dict__, "on_front": e.key in front} for e in st.evaluations]
        return {"name": st.name, "strategy": st.strategy, "design": st.design, "budget": st.budget, "batch": st.batch,
                "seed": st.seed, "rounds": st.rounds, "evaluations": evals, "hv_curve": st.hv_curve(),
                "space": st.space, "objectives": list(st.sp.objectives), "reference": st.sp.ref.tolist(),
                "fidelity": {"objectives": "signoff-tool", "hypervolume": "educational"},
                "source": "objectives from each run's finish report (OpenROAD/OpenSTA); admitted by the gate"}

    # --- research notes (rendered read-only in the Research page) ---------------------------------------------------
    research_dir = repo / "docs" / "research"

    def research_files() -> dict[str, Path]:
        """Markdown notes under docs/research (and docs/research/external, copies of other projects' summaries).
        Names are looked up here, never joined from the request."""
        files = sorted(research_dir.glob("*.md")) + sorted((research_dir / "external").glob("*.md"))
        return {(f"external/{f.stem}" if f.parent.name == "external" else f.stem): f for f in files}

    @app.get("/api/research")
    def research():
        out = []
        for name, f in research_files().items():
            title = next((ln.lstrip("# ").strip() for ln in f.read_text(errors="replace").splitlines()
                          if ln.startswith("# ")), name)
            out.append({"name": name, "title": title, "external": name.startswith("external/"),
                        "date": name.split("/")[-1][:10] if name.split("/")[-1][:4].isdigit() else None})
        return sorted(out, key=lambda d: (d["date"] or "", d["name"]), reverse=True)

    @app.get("/api/research/{name:path}", response_class=PlainTextResponse)
    def research_doc(name: str):
        f = research_files().get(name)
        if f is None:
            raise HTTPException(404, f"no research note {name}")
        return PlainTextResponse(f.read_text(errors="replace"))

    @app.get("/api/explore/studies")
    def studies():
        return [finite(study_summary(p)) for p in sorted(studies_dir.glob("*.json"))] if studies_dir.exists() else []

    @app.get("/api/explore/summary")
    def explore_summary(space: str = "mac8"):
        from backend.explore.spaces import SPACES
        from backend.explore.stats import summarise
        from backend.explore.study import Study
        if space not in SPACES:
            raise HTTPException(404, f"unknown space {space}")
        done = []
        for p in sorted(studies_dir.glob("*.json")) if studies_dir.exists() else []:
            st = Study.load(p)
            if st.space != space:
                continue
            if len(st.evaluations) == st.budget and all(e.refusal != "not_run" or e.run_id for e in st.evaluations):
                done.append(st)
        # compare like with like: only the full-budget studies (a pilot with a smaller budget is not a seed)
        budget = max((st.budget for st in done), default=0)
        curves: dict[str, list[list[float]]] = {}
        for st in done:
            if st.budget == budget:
                curves.setdefault(st.strategy, []).append(st.hv_curve())
        out = summarise(curves, SPACES[space].hv_targets) if curves else {"final": {}, "tests": {}, "runs_to_reach": {}}
        out["budget"] = budget
        out["fidelity"] = "educational"
        out["source"] = "Die Studio hypervolume of gate-admitted points; exact one-sided Mann-Whitney U across seeds"
        out["curves"] = curves
        return out

    @app.get("/api/explore/ml")
    def ml_results():
        f = repo / "explore" / "ml" / "congestion.json"
        if not f.exists():
            raise HTTPException(404, "no congestion-model results yet (die ml-congestion)")
        return json.loads(f.read_text())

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
