"""The stage list and how one stage runs. Each stage: disk guard, then the executor, then a StageRecord."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from backend.flow.executor import Executor
from backend.model.metric import Metric
from backend.store.diskguard import DiskSpaceError, require_free
from backend.store.run import Run, StageRecord

ORFS_FLOW_DIR = "/OpenROAD-flow-scripts/flow"  # verified by the image probe, GitHub run 45929082863


@dataclass(frozen=True)
class Stage:
    name: str
    target: str  # ORFS make target
    needs_gb: float = 5.0
    timeout_s: float = 3600
    verified: bool = False  # True once the target has been checked against the pinned image
    host: bool = False  # runs on the host (the GitHub runner), not in the ORFS image: simulation
    script: str | None = None  # our Tcl script for ORFS `make run`, under backend/flow/tcl/
    optional: bool = False  # a failure is recorded but does not stop the run or refuse the design


# The probe found make targets synth, finish, gds, drc and lvs in the pinned image; `verified` means the stage has
# also run successfully on mac8.
ORFS_STAGES = [
    Stage("sim", "sim", host=True, timeout_s=600),  # cocotb + Icarus on the runner; writes the VCD for Waves
    Stage("synth", "synth", verified=True),
    Stage("floorplan", "floorplan", verified=True),
    Stage("place", "place", verified=True),
    Stage("cts", "cts", verified=True),
    Stage("route", "route", verified=True, timeout_s=16200),  # 16x16 needs more than an hour
    Stage("finish", "finish", verified=True),
    Stage("drc", "drc", verified=True),
    Stage("lvs", "lvs", verified=True),
    Stage("extract", "run", needs_gb=5.0, timeout_s=1800, script="extract.tcl"),
    # Phase 3 inputs, written before the intermediate ODBs are pruned: the 3_place DEF and tool feature maps, and the
    # global-route label grids read right after 5_1_grt (docs/research/2026-11-27-congestion-label-code-read.md).
    Stage("place_def", "run", needs_gb=2.0, timeout_s=1800, script="place_def.tcl", optional=True),
    Stage("gr_label", "run", needs_gb=2.0, timeout_s=1800, script="gr_label.tcl", optional=True),
    # Power-grid export for chip-tdl (PSM network, terminal voltages, branch currents); only with --until pg_export.
    Stage("pg_export", "run", needs_gb=2.0, timeout_s=1800, script="pg_export.tcl", optional=True),
]

Parser = Callable[[Path, Run], list[Metric]]


def budget_timeout(stage: Stage, budget_s: float, used_s: float) -> float:
    """A stage's time limit under a whole-flow budget (Phase 1 pre-registration, section 3: only the flow budget can
    time a run out). Each stage gets what is left; an optional stage keeps its own limit if that is shorter."""
    left = max(budget_s - used_s, 1.0)
    return min(stage.timeout_s, left) if stage.optional else left


TCL_DIR = "/work/backend/flow/tcl"


def orfs_command(stage: Stage, design_config: str, work_home: str, flow_dir: str = ORFS_FLOW_DIR,
                 overrides: dict[str, str] | None = None) -> list[str]:
    """ORFS writes results, reports and logs under WORK_HOME, which we point into the run folder.
    `overrides` are make variables given on the command line, which take precedence over the design's config.mk."""
    cmd = ["make", "-C", flow_dir, f"DESIGN_CONFIG={design_config}", f"WORK_HOME={work_home}",
           *(f"{k}={v}" for k, v in sorted((overrides or {}).items())), stage.target]
    if stage.script:
        cmd += [f"RUN_SCRIPT={TCL_DIR}/{stage.script}", f"RUN_LOG_NAME_STEM=die_{stage.name}"]
    return cmd


def run_stage(run: Run, stage: Stage, command: list[str], executor: Executor, workdir: Path,
              parser: Parser | None = None, *, _free: float | None = None) -> StageRecord:
    log_rel = f"logs/{len(run.manifest.stages):02d}-{stage.name}.log"
    try:
        require_free(f"run stage {stage.name}", stage.needs_gb, path=run.folder, _free=_free)
    except DiskSpaceError as e:
        rec = StageRecord(name=stage.name, command=executor.wrap(command, workdir), status="refused", note=str(e))
        run.add_stage(rec)
        return rec
    res = executor.run(command, workdir, run.folder / log_rel, stage.timeout_s)
    metrics: list[Metric] = []
    note = None
    if res.exit_code == 0 and parser is not None:
        try:
            metrics = parser(res.log, run)
        except Exception as e:  # noqa: BLE001  a parser failure is recorded, never hidden
            note = f"parser failed: {type(e).__name__}: {e}"
    rec = StageRecord(name=stage.name, command=executor.wrap(command, workdir),
                      status="ok" if res.exit_code == 0 and note is None else "failed",
                      exit_code=res.exit_code, wall_s=round(res.wall_s, 3), log=log_rel, metrics=metrics, note=note)
    run.add_stage(rec)
    return rec


def sim_command(design_dir: str, top: str, run_dir: str) -> list[str]:
    """Run the design's cocotb testbench and copy its results and VCD into the run folder."""
    test = f"{design_dir}/test"
    return ["bash", "-c", f"make -C {test} && mkdir -p {run_dir}/sim && cp {test}/results.xml {test}/{top}.vcd {run_dir}/sim/"]
