"""PSM network export for finished GitHub runs (pre-registered in docs/research/2026-11-29-github-pdn-export-sample.md).

    python -m backend.flow.github_export plan                      # on the Mac: reads chip-tdl's unit list read-only
    python -m backend.flow.github_export one --index I --executor apptainer   # on FarmShare, one Slurm task

`one` copies the parent's orfs/ (from the FarmShare backup of runs/github, `DIE_GITHUB_RUNS`) into a new run and runs
only pg_export.tcl with the parent's settings; the parent is never edited. It then writes macro_current.csv.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path

from backend.flow.pg_sources import pg_sources

REPO = Path(__file__).resolve().parents[2]
OUT = REPO / "runs" / "farmshare" / "github-export"
INDEX = Path.home() / "chip-tdl" / "data" / "v2" / "index.json"
SEED = 20261129
TOTAL = 30
MIN_PER_DESIGN = 3
FIRST = "cim16x4"


def allocate(counts: dict[str, int], total: int = TOTAL, floor: int = MIN_PER_DESIGN) -> dict[str, int]:
    """Single-unit (any design with <= floor units) strata take all their units; the rest share what is left with a
    floor, then in proportion by largest remainder."""
    k = {d: n for d, n in counts.items() if n <= floor}
    rest = {d: n for d, n in counts.items() if n > floor}
    left = total - sum(k.values())
    while True:
        tot = sum(n for d, n in rest.items() if d not in k)
        share = {d: left * n / tot for d, n in rest.items() if d not in k}
        low = [d for d, s in share.items() if s < floor]
        if not low:
            break
        for d in low:
            k[d] = floor
        left = total - sum(k.values())
    base = {d: int(s) for d, s in share.items()}
    extra = left - sum(base.values())
    for d in sorted(share, key=lambda d: (-(share[d] - base[d]), d))[:extra]:
        base[d] += 1
    return {**k, **base}


def plan(index: Path = INDEX) -> dict:
    import numpy as np

    raw = index.read_bytes()
    units = json.loads(raw)["units"]
    by: dict[str, list[dict]] = {}
    for u in units:
        by.setdefault(u["design"], []).append(u)
    alloc = allocate({d: len(v) for d, v in by.items()})
    rng = np.random.default_rng(SEED)
    picked = []
    for d in sorted(by):
        us = sorted(by[d], key=lambda u: u["run"])
        idx = sorted(int(i) for i in rng.choice(len(us), alloc[d], replace=False))
        picked += [us[i] for i in idx]
    picked.sort(key=lambda u: (u["design"] != FIRST, u["design"], u["run"]))
    runs = []
    for u in picked:
        rel = "github/" + Path(u["def"]).as_posix().split("/runs/github/", 1)[1].split("/orfs/", 1)[0]
        runs.append({"key": f"{u['design']}_{u['run']}", "design": u["design"], "unit_run": u["run"],
                     "parent": rel, "settings": u.get("settings", {})})
    return {"rule": "docs/research/2026-11-29-github-pdn-export-sample.md", "seed": SEED,
            "population": {"file": str(index), "sha256": hashlib.sha256(raw).hexdigest(), "units": len(units),
                           "per_design": {d: len(v) for d, v in sorted(by.items())}},
            "allocation": dict(sorted(alloc.items())), "runs": runs}


def one(plan_file: Path, index: int, executor_name: str) -> int:
    from backend.flow import pdn_export
    from backend.flow.collect import parser_for
    from backend.flow.executor import ApptainerExecutor
    from backend.flow.stages import Stage, orfs_command, run_stage
    from backend.store.run import Run

    it = json.loads(plan_file.read_text())["runs"][index]
    parent = Path(os.environ["DIE_GITHUB_RUNS"]) / it["parent"]  # DIE_GITHUB_RUNS holds github/<gh run>/<run_id>
    pm = json.loads((parent / "manifest.json").read_text())
    ex = ApptainerExecutor(REPO, Path(os.environ["DIE_SIF"])) if executor_name == "apptainer" else None
    design = it["design"]
    cfg_local = REPO / "designs" / design / "config.mk"
    run = Run.create(REPO / "runs", design, "sky130", library=pm.get("library"), design_hash=pm.get("design_hash"),
                     executor=executor_name, image=getattr(ex, "image", None),
                     parameters={**pm["parameters"], "ir_only_of": pm["run_id"], "ir_only_of_path": it["parent"],
                                 "skipped_stages": "everything but pg_export (layout is the parent run's)",
                                 "pg_sources": pg_sources(cfg_local), "export_plan": it["key"]})
    shutil.copytree(parent / "orfs", run.folder / "orfs", symlinks=True)
    rep = run.folder / f"orfs/reports/sky130hd/{design}/base/die_pg"
    if rep.exists():
        shutil.rmtree(rep)
    work = f"/work/{(run.folder / 'orfs').relative_to(REPO).as_posix()}"
    over = {k: str(v) for k, v in it["settings"].items()}
    st = Stage("pg_export", "run", needs_gb=2.0, timeout_s=3600, script="pg_export.tcl")
    rec = run_stage(run, st, orfs_command(st, f"/work/designs/{design}/config.mk", work, overrides=over), ex, REPO,
                    parser_for(st.name))
    print(f"{st.name:10} {rec.status:8} {rec.wall_s or 0:8.1f} s  {rec.log or rec.note}", flush=True)
    run.finish(None)
    ok = rec.status == "ok"
    n_macros = None
    sp = rep / "BUMPS" / "pg_VDD.sp"
    if ok and sp.exists() and (rep / "macros.csv").exists():
        exp = pdn_export.EXPORTS / run.manifest.run_id
        exp.mkdir(parents=True, exist_ok=True)
        n_macros = pdn_export.macro_current(sp, rep / "macros.csv", exp / "macro_current.csv")
    result = {"key": it["key"], "run_id": run.manifest.run_id, "of_run": pm["run_id"], "macros": n_macros,
              "outcome": {"kind": "label_only" if ok else "refused", "code": None if ok else "stage_failed",
                          "detail": "" if ok else "pg_export"}}
    (plan_file.parent / "batch").mkdir(parents=True, exist_ok=True)
    (plan_file.parent / "batch" / f"{it['key']}.json").write_text(json.dumps(result))
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m backend.flow.github_export")
    sub = p.add_subparsers(dest="cmd", required=True)
    pl = sub.add_parser("plan")
    pl.add_argument("--index", type=Path, default=INDEX)
    o = sub.add_parser("one")
    o.add_argument("--plan", type=Path, default=OUT / "plan.json")
    o.add_argument("--index", type=int, required=True)
    o.add_argument("--executor", default="apptainer")
    a = p.parse_args(argv)
    if a.cmd == "plan":
        pln = plan(a.index)
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / "plan.json").write_text(json.dumps(pln, indent=1))
        print(json.dumps(pln["allocation"]), len(pln["runs"]))
        return 0
    return one(a.plan, a.index, a.executor)


if __name__ == "__main__":
    sys.exit(main())
