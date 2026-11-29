"""Failure taxonomy: what happened to one flow evaluation, and whether it counts.

The Phase 1 pre-registration (section 3) says a point counts only if the gate admits it; design failures, gate
refusals and runs past the flow budget count as refused; infrastructure failures are re-run at the same point and
never counted. This module is the single place that decides which is which, from the evidence a runner leaves:
the `die run --json` events, the manifest, and (on Slurm) the job's final state.

Outcome kinds:
- `admitted`: the gate admitted the run.
- `refused`: counts against the strategy. Codes: the gate's own (timing_violated, drc_violations, ...),
  `stage_failed` (a flow tool exited non-zero), `budget` (a stage timed out or the flow ran past the budget).
- `label_only`: a deliberate partial run (DRC/LVS skipped, or `--until` before them) whose stages all succeeded. It
  is data for labels, never gated, never admitted and never part of a study; it is not an infrastructure failure.
  Code `lvs_unsigned`: a full run that passed every check except LVS of a hard macro the deck cannot compare.
- `infra`: re-run, never counted. Codes: `disk_guard`, `executor_missing` (127), `container` (the container runtime
  itself failed), `node_lost` (Slurm node failure, pre-emption, cancellation), `out_of_memory`, `job_timeout` (the
  Slurm job hit its wall limit before the flow budget did), `no_record` (nothing came back: the run never started
  or its folder was not fetched).
"""

from __future__ import annotations

from dataclasses import dataclass

FLOW_BUDGET_S = 300 * 60  # Phase 1 pre-registration, section 3

# Exit codes that mean the wrapper, not the tool, failed. Docker: 125 daemon/run error, 126 cannot invoke.
# Apptainer prints "FATAL:" and exits 255 when it cannot start the container.
_CONTAINER_EXITS = {125, 126, 255}
_SLURM_INFRA = {"NODE_FAIL": "node_lost", "PREEMPTED": "node_lost", "CANCELLED": "node_lost", "BOOT_FAIL": "node_lost",
                "OUT_OF_MEMORY": "out_of_memory", "TIMEOUT": "job_timeout"}


@dataclass(frozen=True)
class Outcome:
    kind: str  # admitted | refused | label_only | infra
    code: str | None = None
    detail: str = ""

    @property
    def counts(self) -> bool:
        """Whether this evaluation enters the study (admitted or refused) or must be re-run."""
        return self.kind in ("admitted", "refused")


def classify(events: list[dict], *, slurm_state: str | None = None, flow_seconds: float | None = None,
             log_tail: str = "") -> Outcome:
    """Classify one evaluation from its `die run --json` events (in order), the Slurm job state if any, the total
    flow wall time, and the tail of the failing stage's log (used only to recognise container start failures)."""
    state = (slurm_state or "").split()[0].upper() if slurm_state else ""
    started = any(e.get("event") == "start" for e in events)
    gate = next((e for e in reversed(events) if e.get("event") == "gate"), None)
    refused_early = next((e for e in events if e.get("event") == "refused"), None)

    if refused_early is not None:
        return Outcome("infra", refused_early.get("code") or "disk_guard", refused_early.get("reason", ""))
    if gate is None:  # the run did not finish: the job ended under it, or it never started
        if state in _SLURM_INFRA:
            return Outcome("infra", _SLURM_INFRA[state], f"Slurm state {state}")
        return Outcome("infra", "no_record", "started but no gate verdict" if started else "never started")

    if gate.get("admitted"):
        if flow_seconds is not None and flow_seconds > FLOW_BUDGET_S:
            return Outcome("refused", "budget", f"flow took {flow_seconds / 60:.0f} min > {FLOW_BUDGET_S / 60:.0f}")
        return Outcome("admitted")
    if gate.get("admitted") is None:
        return Outcome("label_only", None, "partial run: every stage that ran succeeded; DRC/LVS not checked")

    code = gate.get("code") or "refused"
    if code == "lvs_unsigned":  # hard macro the LVS deck cannot compare (backend/gate/gate.py): label data only
        return Outcome("label_only", code, gate.get("reason", ""))
    if code != "stage_failed":
        return Outcome("refused", code, gate.get("reason", ""))
    # A failed stage: decide whether the tool or the machinery failed.
    stage = next((e for e in reversed(events) if e.get("event") == "stage" and e.get("status") != "ok"), {})
    exit_code = stage.get("exit_code", gate.get("exit_code"))
    if stage.get("status") == "refused":
        return Outcome("infra", "disk_guard", stage.get("note") or "")
    if exit_code == 127:
        return Outcome("infra", "executor_missing", stage.get("note") or "")
    if exit_code in _CONTAINER_EXITS or "FATAL:" in log_tail:
        return Outcome("infra", "container", f"exit {exit_code}")
    if exit_code == 124:
        return Outcome("refused", "budget", f"stage {stage.get('stage')} timed out")
    if state in _SLURM_INFRA:  # the tool died because the job was killed under it
        return Outcome("infra", _SLURM_INFRA[state], f"Slurm state {state}")
    return Outcome("refused", "stage_failed", gate.get("reason", ""))
