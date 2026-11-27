"""Comparing strategies across seeds: exact Mann-Whitney U, and runs needed to reach a hypervolume."""

from __future__ import annotations

import itertools

import numpy as np


def mann_whitney_greater(a: list[float], b: list[float]) -> tuple[float, float]:
    """U statistic for 'a tends to be larger than b' and its exact one-sided p-value (all relabellings
    enumerated; ties count one half). Small samples only, which is what a handful of seeds gives."""
    a, b = list(a), list(b)

    def u(x, y):
        return sum(1.0 if xi > yi else 0.5 if xi == yi else 0.0 for xi in x for yi in y)

    u_obs = u(a, b)
    pooled = a + b
    n = len(a)
    count = total = 0
    for idx in itertools.combinations(range(len(pooled)), n):
        s = set(idx)
        x = [pooled[i] for i in idx]
        y = [pooled[i] for i in range(len(pooled)) if i not in s]
        total += 1
        if u(x, y) >= u_obs - 1e-12:
            count += 1
    return u_obs, count / total


def runs_to_reach(curve: list[float], target: float) -> int | None:
    for i, v in enumerate(curve):
        if v >= target:
            return i + 1
    return None


def summarise(curves: dict[str, list[list[float]]], targets=(0.35, 0.36, 0.37)) -> dict:
    out = {"final": {}, "tests": {}, "runs_to_reach": {}}
    for k, cs in curves.items():
        f = [c[-1] for c in cs]
        out["final"][k] = {"mean": float(np.mean(f)), "sd": float(np.std(f, ddof=1)) if len(f) > 1 else 0.0,
                           "values": f, "seeds": len(f)}
        out["runs_to_reach"][k] = {str(t): [runs_to_reach(c, t) for c in cs] for t in targets}
    keys = list(curves)
    for x, y in itertools.permutations(keys, 2):
        u, p = mann_whitney_greater([c[-1] for c in curves[x]], [c[-1] for c in curves[y]])
        out["tests"][f"{x}>{y}"] = {"U": u, "p_one_sided": p}
    return out
