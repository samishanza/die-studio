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


# The probe found make targets synth, finish, gds, drc and lvs in the pinned image; `verified` means the stage has
# also run successfully on mac8.
ORFS_STAGES = [
    Stage("synth", "synth", verified=True),
    Stage("floorplan", "floorplan", verified=True),
    Stage("place", "place", verified=True),
    Stage("cts", "cts", verified=True),
    Stage("route", "route", verified=True),
    Stage("finish", "finish", verified=True),
    Stage("drc", "drc", verified=True),
    Stage("lvs", "lvs", verified=True),
]

Parser = Callable[[Path, Run], list[Metric]]


def orfs_command(stage: Stage, design_config: str, work_home: str, flow_dir: str = ORFS_FLOW_DIR) -> list[str]:
    """ORFS writes results, reports and logs under WORK_HOME, which we point into the run folder."""
    return ["make", "-C", flow_dir, f"DESIGN_CONFIG={design_config}", f"WORK_HOME={work_home}", stage.target]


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
