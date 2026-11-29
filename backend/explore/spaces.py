"""Search spaces: what a point means (design and flow settings), what is optimised, and the reference point.

Each reference point is fixed here before any of that space's runs, so hypervolumes stay comparable.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from backend.explore.core import MAC8_REF, MAC8_SPACE, Dim, Space


@dataclass(frozen=True)
class SearchSpace:
    name: str
    space: Space
    objectives: tuple[str, ...]  # all minimised
    ref: np.ndarray
    split: Callable[[dict], tuple[str, dict]]  # decoded point -> (design folder, flow settings)
    evaluate: Callable[[dict, dict, float], dict]  # (finish metrics, point, period) -> objective values
    description: str
    hv_targets: tuple[float, ...] = ()  # hypervolume levels for "runs to reach", chosen before the space's studies


def _mac8_split(point: dict) -> tuple[str, dict]:
    return "designs/mac8", point


def _mac8_eval(vals: dict, point: dict, period: float) -> dict:
    return {"clock_period_ns": period, "power_w": vals["power.total"], "die_area_um2": vals["design.die.area"]}


WS_SPACE = Space((Dim("ARRAY", 2, 4, integer=True, binned=True), Dim("CLOCK_PERIOD", 5.0, 15.0),
                  Dim("CORE_UTILIZATION", 20, 60, integer=True), Dim("DENSITY_MARGIN", 0.05, 0.30)))


def _ws_split(point: dict) -> tuple[str, dict]:
    n = int(point["ARRAY"])
    return f"designs/ws{n}x{n}", {k: v for k, v in point.items() if k != "ARRAY"}


def _ws_eval(vals: dict, point: dict, period: float) -> dict:
    n = int(point["ARRAY"])
    # peak throughput at the met clock: 2 ops per MAC per PE per cycle; minimised as time per operation
    ns_per_op = period / (2 * n * n)
    return {"ns_per_op": ns_per_op, "power_w": vals["power.total"], "die_area_um2": vals["design.die.area"]}


# Accelerator v2 (Phase 1), space C of docs/research/2026-11-27-accelerator-v2-preregistration.md, section 1. The
# design variables pick one of the 48 generated folders; the rest are flow settings. lo/hi are unused for `levels`.
def _accv2(clock_lo: float) -> Space:
    return Space((
        Dim("ARRAY", 0, 0, levels=(2, 3, 4, 6)), Dim("DATAFLOW", 0, 0, levels=("ws", "os")),
        Dim("WIDTH", 0, 0, levels=(4, 8)), Dim("PIPE", 0, 0, levels=(0, 1, 2)),
        Dim("CLOCK_PERIOD", clock_lo, 12.0), Dim("CORE_UTILIZATION", 20, 80, integer=True),
        Dim("DENSITY_MARGIN", 0.05, 0.30),
        Dim("MAX_ROUTING_LAYER", 0, 0, levels=(3, 4, 5)), Dim("ABC_AREA", 0, 0, levels=(0, 1)),
    ))


ACCV2_SPACE = _accv2(1.0)  # pre-registration Amendment 5 (the seed-0 pilot refused 8%, below the 20-50% band)
ACCV2_S0_SPACE = _accv2(2.5)  # as first pre-registered; only the seed-0 pilot used it
ACCV2_DESIGN_VARS = ("ARRAY", "DATAFLOW", "WIDTH", "PIPE")


def _accv2_split(point: dict) -> tuple[str, dict]:
    n = int(point["ARRAY"])
    design = f"designs/v2_{point['DATAFLOW']}{n}x{n}_i{int(point['WIDTH'])}_p{int(point['PIPE'])}"
    return design, {k: v for k, v in point.items() if k not in ACCV2_DESIGN_VARS}


def _accv2_eval(vals: dict, point: dict, period: float) -> dict:
    """Section 3: 2 operations per MAC per PE per cycle at the met clock. W x ns = nJ, so x 1e3 for pJ."""
    ops = 2 * int(point["ARRAY"]) ** 2
    return {"pj_per_op": vals["power.total"] * period * 1e3 / ops, "ns_per_op": period / ops,
            "die_area_um2": vals["design.die.area"]}


SPACES = {
    "mac8": SearchSpace("mac8", MAC8_SPACE, ("clock_period_ns", "power_w", "die_area_um2"), MAC8_REF,
                        _mac8_split, _mac8_eval, "mac8: clock period, utilisation, placement density",
                        (0.35, 0.36, 0.37)),
    "wsarray": SearchSpace(
        "wsarray", WS_SPACE, ("ns_per_op", "power_w", "die_area_um2"), np.array([2.0, 12e-3, 400_000.0]),
        _ws_split, _ws_eval,
        "weight-stationary array: size 2x2-4x4, clock period, utilisation, placement density; objectives "
        "time per operation at peak, total power, die area", (0.60, 0.62, 0.63)),
    # The reference point is fixed from the pilot by the section-4 rule and added by amendment; NaN until then, and
    # Study refuses to run a study on a space without one.
    "accv2_s0": SearchSpace(
        "accv2_s0", ACCV2_S0_SPACE, ("pj_per_op", "ns_per_op", "die_area_um2"), np.full(3, np.nan),
        _accv2_split, _accv2_eval, "accelerator v2 as first pre-registered (clock 2.5-12 ns): the seed-0 pilot only"),
    "accv2": SearchSpace(
        "accv2", ACCV2_SPACE, ("pj_per_op", "ns_per_op", "die_area_um2"),
        np.array([4.5, 1.6, 1.1e6]),  # pre-registration Amendment 6, from the seed-100 pilot
        _accv2_split, _accv2_eval,
        "accelerator v2: array 2x2-6x6, weight- or output-stationary, INT4/INT8, 0-2 PE pipeline stages, clock "
        "period, utilisation, placement density, top routing layer, ABC script; objectives energy and time per "
        "operation, die area"),
}
