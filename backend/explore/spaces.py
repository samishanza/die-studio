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


SPACES = {
    "mac8": SearchSpace("mac8", MAC8_SPACE, ("clock_period_ns", "power_w", "die_area_um2"), MAC8_REF,
                        _mac8_split, _mac8_eval, "mac8: clock period, utilisation, placement density",
                        (0.35, 0.36, 0.37)),
    "wsarray": SearchSpace(
        "wsarray", WS_SPACE, ("ns_per_op", "power_w", "die_area_um2"), np.array([2.0, 12e-3, 400_000.0]),
        _ws_split, _ws_eval,
        "weight-stationary array: size 2x2-4x4, clock period, utilisation, placement density; objectives "
        "time per operation at peak, total power, die area", (0.60, 0.62, 0.63)),
}
