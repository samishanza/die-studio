"""The gate: a run is admitted only if the deterministic tools say it is clean. Agents never bypass this.

Checks run on the final metrics in the manifest; a missing metric is a refusal, never a pass.
"""

from __future__ import annotations

from backend.model.metric import Fidelity, Metric
from backend.store.run import Manifest, Refusal


def _find(manifest: Manifest, stage: str, name: str) -> Metric | None:
    for st in manifest.stages:
        if st.name == stage:
            for m in st.metrics:
                if m.name == name:
                    return m
    return None


def check(manifest: Manifest, *, budget_s: float | None = None) -> Refusal | None:
    """Return the first refusal, or None if the run is admitted. Only signoff-tool metrics can admit a run."""
    def need(stage: str, name: str) -> Metric:
        m = _find(manifest, stage, name)
        if m is None:
            raise LookupError(f"{stage}.{name} missing")
        if m.fidelity is not Fidelity.SIGNOFF_TOOL:
            raise LookupError(f"{stage}.{name} is {m.fidelity.value}, not signoff-tool")
        return m

    try:
        if any(st.name == "sim" for st in manifest.stages):  # runs from before the sim stage have none
            if need("sim", "tests").value < 1:
                return Refusal(code="sim_failed", reason="no cocotb testcases ran")
            if (failed := need("sim", "tests_failed").value) > 0:
                return Refusal(code="sim_failed", reason=f"{failed:.0f} cocotb testcases failed")
        drc = need("drc", "drc_violations").value
        if drc > 0:
            waived = _find(manifest, "drc", "drc_waived")  # hard-macro waiver: see backend/flow/collect.py
            if not (waived is not None and waived.fidelity is Fidelity.SIGNOFF_TOOL and waived.value == drc
                    and need("drc", "drc_violations_top").value == 0):
                return Refusal(code="drc_violations", reason=f"KLayout DRC reports {drc:.0f} violations")
        lvs_unsigned = None
        if need("lvs", "lvs_match").value != 1.0:
            u = _find(manifest, "lvs", "lvs_unsigned")  # hard macro the deck cannot compare: see collect.parse_lvs
            if u is None or u.fidelity is not Fidelity.SIGNOFF_TOOL or u.value != 1.0:
                return Refusal(code="lvs_mismatch", reason="KLayout LVS did not report matching netlists")
            lvs_unsigned = Refusal(code="lvs_unsigned", reason=u.source)
        route_drc = need("route", "detailedroute.route.drc_errors").value
        if route_drc > 0:
            return Refusal(code="route_overflow", reason=f"detailed router left {route_drc:.0f} DRC errors")
        for name in ("timing.setup.ws", "timing.hold.ws"):
            ws = need("finish", name).value
            if ws < 0:
                return Refusal(code="timing_violated", reason=f"{name} = {ws:.3f} ns")
    except LookupError as e:
        return Refusal(code="incomplete", reason=f"cannot admit: {e}")
    if lvs_unsigned is not None:  # every other check passed; the run is data, never admitted
        return lvs_unsigned
    if budget_s is not None:
        total = sum(st.wall_s or 0 for st in manifest.stages)
        if total > budget_s:
            return Refusal(code="budget_exceeded", reason=f"{total:.0f} s > budget {budget_s:.0f} s")
    return None
