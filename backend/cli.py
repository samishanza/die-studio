"""`die` command line.

  die check                         what this machine can run today
  die run designs/mac8 --dry-run    show the stage commands without creating a run
  die run designs/mac8 --executor docker|remote|local [--until synth]
  die gh-run designs/mac8 [--until synth]   run on a GitHub x86 runner and download the run folder
  die gh-fetch <github-run-id>              download a finished GitHub run
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

from backend.flow.collect import parser_for
from backend.flow.design import Design
from backend.flow.executor import DockerExecutor, LocalExecutor, RemoteExecutor
from backend.flow.knobs import make_overrides, parse_settings, sdc_with_period
from backend.flow.stages import ORFS_STAGES, orfs_command, run_stage, sim_command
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
    if args.executor == "remote":
        if not (args.host and args.remote_dir):
            sys.exit("--executor remote needs --host and --remote-dir")
        return RemoteExecutor(args.host, args.remote_dir, REPO)
    return LocalExecutor()


def cmd_run(args) -> int:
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
        print(e, file=sys.stderr)
        return 2

    run = Run.create(REPO / "runs", design.name, design.pdk, library=design.library,
                     design_hash=design.hash(folder), executor=ex.name,
                     image=getattr(ex, "image", None),
                     parameters={"clock_period_ns": settings.get("CLOCK_PERIOD", design.clock_period_ns),
                                 "skipped_stages": args.skip or None, "settings": settings or None})
    print(f"run folder: {run.folder}", flush=True)  # first, so a failed run can still be found
    work_home = f"/work/{(run.folder / 'orfs').relative_to(REPO).as_posix()}"
    run_sdc = run.folder / "constraint.sdc"
    if "CLOCK_PERIOD" in settings:
        run_sdc.write_text(sdc_with_period((folder / design.constraints).read_text(), settings["CLOCK_PERIOD"]))
    overrides = make_overrides(settings, run_sdc, f"/work/{run_sdc.relative_to(REPO).as_posix()}")
    for st in stages:
        if st.host:
            cmd = sim_command(rel_design, design.top, run.folder.relative_to(REPO).as_posix())
            rec = run_stage(run, st, cmd, LocalExecutor(), REPO, parser_for(st.name))
        else:
            rec = run_stage(run, st, orfs_command(st, cfg, work_home, overrides=overrides), ex, REPO,
                            parser_for(st.name))
        print(f"{st.name:10} {rec.status:8} {rec.wall_s or 0:8.1f} s  {rec.log or rec.note}")
        if rec.status != "ok":
            run.finish(Refusal(code="stage_failed", reason=f"{st.name}: {rec.note or f'exit {rec.exit_code}'}"))
            return 1

    run.manifest = cap_manifest(run.manifest, REPO / "designs")  # an estimated macro caps every metric
    gated = any(st.name == "lvs" for st in stages)
    refusal = gate_check(run.manifest) if gated else None
    run.finish(refusal)
    print(f"gate: {'REFUSED ' + refusal.code + ': ' + refusal.reason if refusal else ('admitted' if gated else 'not checked (partial run)')}")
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
        study = Study(args.name, f"space:{args.space}", args.strategy, args.budget, args.batch, args.seed,
                      space=args.space)
    if study.rounds and study.rounds[-1].get("status") == "running":
        sys.exit(f"round {study.rounds[-1]['round']} (GitHub run {study.rounds[-1]['github_run']}) did not finish "
                 "recording; fetch it with `die gh-fetch` and finish the study file by hand")
    try:
        run_study(study, REPO, path)
    except DiskSpaceError as e:
        print(e, file=sys.stderr)
        return 2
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
    r.add_argument("--executor", choices=["docker", "remote", "local"], default="docker")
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
    x.set_defaults(fn=cmd_explore)
    f.set_defaults(fn=cmd_gh_fetch)
    args = p.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
