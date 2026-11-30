"""`die` command line.

  die check                         what this machine can run today
  die run designs/mac8 --dry-run    show the stage commands without creating a run
  die run designs/mac8 --executor docker|apptainer|remote|local [--until synth] [--json]
  die gh-run designs/mac8 [--until synth]   run on a GitHub x86 runner and download the run folder
  die gh-fetch <github-run-id>              download a finished GitHub run
  die fs-run designs/mac8 [--set K=V] [--cpus 2] [--repeat 3] --tag T
                                            run on FarmShare (Slurm + Apptainer) and copy slim records back
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import os
import platform
import shutil
import sys
from pathlib import Path

from backend.flow.collect import parser_for
from backend.flow.design import Design
from backend.flow.executor import ApptainerExecutor, DockerExecutor, LocalExecutor, RemoteExecutor
from backend.flow.knobs import make_overrides, parse_settings, sdc_with_period
from backend.flow.pg_sources import pg_sources
from backend.flow.stages import ORFS_STAGES, budget_timeout, orfs_command, run_stage, sim_command
from backend.gate.gate import check as gate_check
from backend.store.diskguard import DiskSpaceError, free_gb, require_free
from backend.store.macros import cap_manifest
from backend.store.run import Refusal, Run

REPO = Path(__file__).resolve().parents[1]
FLOW_NEEDS_GB = 25.0  # image + PDK + a small run (decision D3)


def cmd_check(_args) -> int:
    print(f"free disk: {free_gb(REPO):.1f} GB (flow needs about {FLOW_NEEDS_GB:.0f} GB, floor 5 GB)")
    for tool in ["docker", "yosys", "verilator", "iverilog", "ssh"]:
        print(f"{tool:10} {shutil.which(tool) or 'not found'}")
    return 0


def make_executor(args):
    if args.executor == "docker":
        return DockerExecutor(REPO)
    if args.executor == "apptainer":
        sif = args.sif or os.environ.get("DIE_SIF")
        if not sif or not Path(sif).is_file():
            sys.exit("--executor apptainer needs --sif (or DIE_SIF) naming the pulled image file")
        return ApptainerExecutor(REPO, Path(sif))
    if args.executor == "remote":
        if not (args.host and args.remote_dir):
            sys.exit("--executor remote needs --host and --remote-dir")
        return RemoteExecutor(args.host, args.remote_dir, REPO)
    return LocalExecutor()


class Events:
    """`die run` output: human lines by default; with --json, one JSON object per line on stdout, which the batch
    runners read instead of matching text. Events: start, stage, refused, gate."""

    def __init__(self, as_json: bool):
        self.as_json = as_json

    def __call__(self, event: str, text: str, **fields) -> None:
        if self.as_json:
            print(json.dumps({"event": event, **fields}), flush=True)
        else:
            print(text, flush=True)


def runtime_info() -> dict:
    """Where a run happened: kept in the manifest's parameters for cost accounting, never used as an objective."""
    info = {"host": platform.node(), "cpus": len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity")
            else os.cpu_count()}
    for k in ("SLURM_JOB_ID", "SLURM_ARRAY_JOB_ID", "SLURM_ARRAY_TASK_ID", "GITHUB_RUN_ID"):
        if os.environ.get(k):
            info[k.lower()] = os.environ[k]
    return info


# The sky130hd platform's CDL masters in the pinned ORFS image (platforms/sky130hd/config.mk sets CDL_FILE to this,
# unconditionally, so a design's config.mk cannot extend it; a make command-line value takes precedence).
PLATFORM_CDL = "/OpenROAD-flow-scripts/flow/platforms/sky130hd/cdl/sky130hd.cdl"


def cdl_masters(config_mk: Path) -> list[str]:
    """In-container paths a design lists in `DIE_CDL_MASTERS` (its hard macros' LVS netlists). ORFS's write_cdl takes
    -masters as a Tcl list and its 6_final_concat.cdl rule cats every file in CDL_FILE, so both see the macros."""
    for line in config_mk.read_text().splitlines():
        line = line.replace("export", "", 1).strip()
        if line.startswith("DIE_CDL_MASTERS") and "=" in line:
            return line.split("=", 1)[1].split()
    return []


def cmd_run(args) -> int:
    emit = Events(args.json)
    design, folder = Design.load(Path(args.design).resolve())
    stages = ORFS_STAGES
    if args.until:
        names = [s.name for s in stages]
        if args.until not in names:
            sys.exit(f"--until must be one of {names}")
        stages = stages[: names.index(args.until) + 1]
    if args.skip:
        skip = set(args.skip.split(","))
        if unknown := skip - {s.name for s in ORFS_STAGES}:
            sys.exit(f"--skip names unknown stages: {sorted(unknown)}")
        stages = [s for s in stages if s.name not in skip]
    try:
        settings = parse_settings(args.set or [])
    except ValueError as e:
        sys.exit(f"--set: {e}")
    ex = make_executor(args)
    cfg = f"/work/{(folder / design.orfs_config).relative_to(REPO).as_posix()}"
    rel_design = folder.relative_to(REPO).as_posix()

    if args.dry_run:
        print(f"design {design.name}  hash {design.hash(folder)[:12]}  executor {ex.name}")
        for st in stages:
            if st.host:
                print(f"[{st.name}, on the host] {' '.join(sim_command(rel_design, design.top, 'runs/<run-id>'))}")
                continue
            cmd = orfs_command(st, cfg, "/work/runs/<run-id>/orfs",
                               overrides=make_overrides(settings, Path("constraint.sdc"), "/work/runs/<run-id>/constraint.sdc"))
            print(f"[{st.name}{'' if st.verified else ', target unverified'}] {' '.join(ex.wrap(cmd, REPO))}")
        return 0

    try:
        require_free(f"start a flow run of {design.name}", FLOW_NEEDS_GB if ex.name == "docker" else 5.0, REPO)
    except DiskSpaceError as e:
        emit("refused", str(e), code="disk_guard", reason=str(e))
        if not args.json:
            print(e, file=sys.stderr)
        return 2

    run = Run.create(REPO / "runs", design.name, design.pdk, library=design.library,
                     design_hash=design.hash(folder), executor=ex.name,
                     image=getattr(ex, "image", None),
                     parameters={"clock_period_ns": settings.get("CLOCK_PERIOD", design.clock_period_ns),
                                 "skipped_stages": args.skip or None, "settings": settings or None,
                                 **({"post_pdn_cuts": args.post_pdn_cuts} if getattr(args, "post_pdn_cuts", None) else {}),
                                 "pg_sources": pg_sources(folder / design.orfs_config),
                                 "runtime": runtime_info()})
    emit("start", f"run folder: {run.folder}", run_id=run.manifest.run_id,  # first, so a failed run can be found
         folder=str(run.folder))
    work_home = f"/work/{(run.folder / 'orfs').relative_to(REPO).as_posix()}"
    run_sdc = run.folder / "constraint.sdc"
    if "CLOCK_PERIOD" in settings:
        run_sdc.write_text(sdc_with_period((folder / design.constraints).read_text(), settings["CLOCK_PERIOD"]))
    overrides = make_overrides(settings, run_sdc, f"/work/{run_sdc.relative_to(REPO).as_posix()}")
    if getattr(args, "post_pdn_cuts", None):  # strap-removal re-flow check (backend/flow/strap_cut.py)
        cut = (REPO / args.post_pdn_cuts).resolve()
        overrides["POST_PDN_TCL"] = "/work/backend/flow/tcl/strap_cut_post_pdn.tcl"
        overrides["DIE_STRAP_CUTS_FILE"] = f"/work/{cut.relative_to(REPO).as_posix()}"
    if masters := cdl_masters(folder / design.orfs_config):  # hard-macro LVS: platform CDL + the macros' netlists
        overrides["CDL_FILE"] = " ".join([PLATFORM_CDL, *masters])
        run.manifest.parameters["cdl_masters"] = masters
        run.save()
    budget_s = args.flow_budget_min * 60 if getattr(args, "flow_budget_min", None) else None
    used_s = 0.0
    for st in stages:
        if budget_s is not None:
            st = dataclasses.replace(st, timeout_s=budget_timeout(st, budget_s, used_s))
        if st.host:
            cmd = sim_command(rel_design, design.top, run.folder.relative_to(REPO).as_posix())
            rec = run_stage(run, st, cmd, LocalExecutor(), REPO, parser_for(st.name))
        else:
            rec = run_stage(run, st, orfs_command(st, cfg, work_home, overrides=overrides), ex, REPO,
                            parser_for(st.name))
        used_s += rec.wall_s or 0
        emit("stage", f"{st.name:10} {rec.status:8} {rec.wall_s or 0:8.1f} s  {rec.log or rec.note}",
             stage=st.name, status=rec.status, exit_code=rec.exit_code, wall_s=rec.wall_s, note=rec.note)
        if rec.status != "ok" and st.optional:
            continue  # recorded in the manifest; a missing Phase 3 file never refuses a design
        if rec.status != "ok":
            refusal = Refusal(code="stage_failed", reason=f"{st.name}: {rec.note or f'exit {rec.exit_code}'}")
            run.finish(refusal)
            emit("gate", f"gate: REFUSED {refusal.code}: {refusal.reason}", admitted=False, code=refusal.code,
                 reason=refusal.reason, stage=st.name, exit_code=rec.exit_code)
            return 1

    run.manifest = cap_manifest(run.manifest, REPO / "designs")  # an estimated macro caps every metric
    gated = any(st.name == "lvs" for st in stages)
    refusal = gate_check(run.manifest) if gated else None
    run.finish(refusal)
    emit("gate", f"gate: {'REFUSED ' + refusal.code + ': ' + refusal.reason if refusal else ('admitted' if gated else 'not checked (partial run)')}",
         admitted=(refusal is None) if gated else None, code=refusal.code if refusal else None,
         reason=refusal.reason if refusal else None)
    return 0


def cmd_gh_run(args) -> int:
    from backend.flow.github import dispatch_and_fetch

    _, folder = Design.load(Path(args.design).resolve())
    try:
        dispatch_and_fetch(REPO, folder.relative_to(REPO).as_posix(), args.until, args.skip)
    except DiskSpaceError as e:
        print(f"{e}. Nothing was started on GitHub.", file=sys.stderr)
        return 2
    return 0


def cmd_explore(args) -> int:
    from backend.explore.study import STRATEGIES, Study, run_study

    path = REPO / "explore" / "studies" / f"{args.name}.json"
    if path.exists():
        study = Study.load(path)
        print(f"resuming {args.name}: {len(study.evaluations)}/{study.budget} evaluated")
    else:
        if args.strategy not in STRATEGIES:
            sys.exit(f"--strategy must be one of {STRATEGIES}")
        from backend.explore.spaces import SPACES
        if args.space not in SPACES:
            sys.exit(f"--space must be one of {sorted(SPACES)}")
        import numpy as np

        if not np.isfinite(SPACES[args.space].ref).all() and not args.pilot:
            sys.exit(f"space {args.space} has no reference point yet (fixed from its pilot by amendment); only a "
                     "--pilot run is allowed")
        study = Study(args.name, f"space:{args.space}", args.strategy, args.budget, args.batch, args.seed,
                      space=args.space, venue=args.venue, task_minutes=args.minutes)
    if study.venue == "github" and study.rounds and study.rounds[-1].get("status") == "running":
        sys.exit(f"round {study.rounds[-1]['round']} (GitHub run {study.rounds[-1]['github_run']}) did not finish "
                 "recording; fetch it with `die gh-fetch` and finish the study file by hand")
    try:
        run_study(study, REPO, path)
    except DiskSpaceError as e:
        print(e, file=sys.stderr)
        return 2
    return 0


def cmd_explore_rerun(args) -> int:
    from backend.explore.study import Study, rerun_points

    path = REPO / "explore" / "studies" / f"{args.name}.json"
    study = Study.load(path)
    if study.venue != "farmshare":
        sys.exit("re-runs are implemented for FarmShare studies only")
    rerun_points(study, REPO, path, args.keys, args.reason)
    return 0


def cmd_explore_retry(args) -> int:
    from backend.explore.study import Study, retry_infra

    path = REPO / "explore" / "studies" / f"{args.name}.json"
    study = Study.load(path)
    if study.venue != "farmshare":
        sys.exit("re-runs are implemented for FarmShare studies only")
    retry_infra(study, REPO, path, args.keys)
    return 0


def cmd_fs_run(args) -> int:
    from backend.explore.batch_runner import check_items
    from backend.flow.slurm import NoSession, run_batch

    try:
        settings = parse_settings(args.set or [])
    except ValueError as e:
        sys.exit(f"--set: {e}")
    items = []
    for d in args.designs:
        _, folder = Design.load(Path(d).resolve())
        for r in range(args.repeat):
            key = f"{folder.name}-{r}" if args.repeat > 1 else folder.name
            items.append({"key": key, "design": folder.relative_to(REPO).as_posix(), "set": settings,
                          "skip": [x for x in (args.skip or "").split(",") if x],
                          **({"post_pdn_cuts": args.post_pdn_cuts} if args.post_pdn_cuts else {})})
    items = check_items(items)
    try:
        dest, prov = run_batch(REPO, items, args.tag, cpus=args.cpus, mem_gb=args.mem, until=args.until,
                               minutes=args.minutes, full_results=args.full_results,
                               on_submit=lambda job, commit: print(f"submitted Slurm job {job} from {commit}",
                                                                   flush=True))
    except NoSession as e:
        print(e, file=sys.stderr)
        return 2
    from backend.flow.slurm import read_results
    for key, r in read_results(dest / "batch").items():
        o = r.get("outcome", {})
        t = prov["tasks"].get(key, {})
        print(f"{key:24} {o.get('kind', '?'):9} {o.get('code') or '':16} {t.get('elapsed_s', 0) / 60:6.1f} min  "
              f"{t.get('node', '')}  {r.get('run_id')}")
    print(f"records in {dest}")
    return 0


def cmd_gh_fetch(args) -> int:
    from backend.flow.github import fetch

    try:
        print(f"results in {fetch(REPO, args.run_id)}")
    except (DiskSpaceError, FileExistsError) as e:
        print(e, file=sys.stderr)
        return 2
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="die")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check").set_defaults(fn=cmd_check)
    r = sub.add_parser("run")
    r.add_argument("design")
    r.add_argument("--executor", choices=["docker", "apptainer", "remote", "local"], default="docker")
    r.add_argument("--sif", help="Apptainer image file (default: env DIE_SIF)")
    r.add_argument("--json", action="store_true", help="one JSON event per line on stdout")
    r.add_argument("--flow-budget-min", type=float, help="time out only when the whole flow passes this many "
                   "minutes (each stage gets what is left) instead of per-stage limits")
    r.add_argument("--post-pdn-cuts", help="remove these VDD met4 strap segments right after PDN generation "
                   "(a cut file, see backend/flow/tcl/strap_cut_lib.tcl)")
    r.add_argument("--host")
    r.add_argument("--remote-dir")
    r.add_argument("--until")
    r.add_argument("--dry-run", action="store_true")
    r.add_argument("--skip", default="", help="comma-separated stages to leave out; a run without lvs is never admitted")
    r.add_argument("--set", action="append", metavar="NAME=VALUE",
                   help="per-run flow setting: CLOCK_PERIOD (ns), CORE_UTILIZATION (%%), PLACE_DENSITY")
    r.set_defaults(fn=cmd_run)
    g = sub.add_parser("gh-run")
    g.add_argument("design")
    g.add_argument("--until", default="synth")
    g.add_argument("--skip", default="")
    g.set_defaults(fn=cmd_gh_run)
    f = sub.add_parser("gh-fetch", help="download a finished GitHub flow run")
    f.add_argument("run_id", type=int)
    x = sub.add_parser("explore", help="run a design-space study (each round is a GitHub batch run)")
    x.add_argument("name")
    x.add_argument("--strategy", default="bo")
    x.add_argument("--space", default="mac8", help="search space (backend/explore/spaces.py)")
    x.add_argument("--budget", type=int, default=18)
    x.add_argument("--batch", type=int, default=6)
    x.add_argument("--seed", type=int, default=1)
    x.add_argument("--venue", default="github", choices=["github", "farmshare"],
                   help="where rounds run (new studies only; a resumed study keeps its venue)")
    x.add_argument("--minutes", type=int, help="FarmShare first-try Slurm limit per task; a task that hits it is an "
                   "infrastructure failure and is re-run at the full 330 minutes, so this never refuses a point")
    x.add_argument("--pilot", action="store_true", help="allow a space without a reference point (its pilot)")
    x.set_defaults(fn=cmd_explore)
    xr = sub.add_parser("explore-rerun", help="re-run study points at the same position after a recorded setup fix")
    xr.add_argument("name")
    xr.add_argument("--keys", nargs="+", required=True)
    xr.add_argument("--reason", required=True, help="why (cite the pre-registration amendment)")
    xr.set_defaults(fn=cmd_explore_rerun)
    xi = sub.add_parser("explore-retry", help="continue the infrastructure re-runs of points that ran out of tries")
    xi.add_argument("name")
    xi.add_argument("--keys", nargs="+", required=True)
    xi.set_defaults(fn=cmd_explore_retry)
    f.set_defaults(fn=cmd_gh_fetch)
    fs = sub.add_parser("fs-run", help="run designs on FarmShare (Slurm array, Apptainer) and fetch slim records")
    fs.add_argument("designs", nargs="+")
    fs.add_argument("--tag", required=True)
    fs.add_argument("--set", action="append", metavar="NAME=VALUE")
    fs.add_argument("--cpus", type=int, default=2)
    fs.add_argument("--mem", type=int, default=8, help="GB per task")
    fs.add_argument("--repeat", type=int, default=1, help="identical runs per design (noise floor, determinism)")
    fs.add_argument("--until", default="gr_label")
    fs.add_argument("--minutes", type=int, default=330, help="Slurm time limit per task (shorter starts sooner)")
    fs.add_argument("--skip", default="", help="also skip these stages (drc,lvs): the gate then does not check the run")
    fs.add_argument("--post-pdn-cuts", help="cut file applied after PDN generation in every run (strap-removal check)")
    fs.add_argument("--full-results", action="store_true",
                    help="copy back orfs/results (final DEF/SPEF/ODB) as well as the slim record")
    fs.set_defaults(fn=cmd_fs_run)
    args = p.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
