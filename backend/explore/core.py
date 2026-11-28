"""Design-space exploration: search space, Pareto front and hypervolume, Gaussian-process Bayesian optimisation.

Search strategies only *propose* settings. Every proposal is evaluated by the real flow on GitHub, and the gate
decides whether it counts: a point the gate refuses (timing, DRC, LVS, routing) is recorded as infeasible with the
gate's reason, and never enters the Pareto front. Written with NumPy only; no code from BO libraries.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

# --- search space ---------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Dim:
    name: str
    lo: float
    hi: float
    integer: bool = False
    binned: bool = False  # integer levels with equal shares of the unit interval (a categorical-like choice)
    levels: tuple = ()  # explicit choices, each with an equal share of the unit interval (a categorical variable)


@dataclass(frozen=True)
class Space:
    """Unit-cube parameterisation. PLACE_DENSITY is set as a margin above the utilisation so every point is valid."""
    dims: tuple[Dim, ...]

    def decode(self, u: np.ndarray) -> dict[str, float]:
        vals = {}
        for d, x in zip(self.dims, np.clip(u, 0, 1)):
            if d.levels:
                vals[d.name] = d.levels[min(int(float(x) * len(d.levels)), len(d.levels) - 1)]
                continue
            if d.binned:
                levels = int(d.hi - d.lo) + 1
                vals[d.name] = int(d.lo + min(int(float(x) * levels), levels - 1))
                continue
            v = d.lo + float(x) * (d.hi - d.lo)
            vals[d.name] = round(v) if d.integer else round(v, 3)
        settings = {k: v for k, v in vals.items() if k != "DENSITY_MARGIN"}
        if "DENSITY_MARGIN" in vals:
            settings["PLACE_DENSITY"] = round(min(0.95, vals["CORE_UTILIZATION"] / 100 + vals["DENSITY_MARGIN"]), 3)
        return settings

    def encode(self, settings: dict[str, float]) -> np.ndarray:
        vals = dict(settings)
        if "PLACE_DENSITY" in vals and "CORE_UTILIZATION" in vals:
            vals["DENSITY_MARGIN"] = vals["PLACE_DENSITY"] - vals["CORE_UTILIZATION"] / 100
        return np.array([(d.levels.index(vals[d.name]) + 0.5) / len(d.levels) if d.levels
                         else (vals[d.name] - d.lo) / (d.hi - d.lo) for d in self.dims])


MAC8_SPACE = Space((Dim("CLOCK_PERIOD", 3.0, 15.0), Dim("CORE_UTILIZATION", 20, 65, integer=True),
                    Dim("DENSITY_MARGIN", 0.05, 0.30)))

# objectives, all minimised; reference point fixed before any evaluation (see the research note)
OBJECTIVES = ("clock_period_ns", "power_w", "die_area_um2")
MAC8_REF = np.array([16.0, 2e-3, 30_000.0])


# --- Pareto and hypervolume ------------------------------------------------------------------------------------------


def pareto_mask(F: np.ndarray) -> np.ndarray:
    """True for points no other point dominates (all objectives minimised)."""
    n = len(F)
    keep = np.ones(n, dtype=bool)
    for i in range(n):
        if not keep[i]:
            continue
        dominated = np.all(F <= F[i], axis=1) & np.any(F < F[i], axis=1)
        if dominated.any():
            keep[i] = False
    return keep


def hypervolume(F: np.ndarray, ref: np.ndarray) -> float:
    """Exact hypervolume dominated by F and bounded by ref, by slicing along the first objective (fine for the
    few dozen points a study has). Points not strictly better than ref in every objective add nothing."""
    F = np.asarray(F, dtype=float)
    if F.size == 0:
        return 0.0
    F = F[np.all(F < ref, axis=1)]
    if len(F) == 0:
        return 0.0
    if F.shape[1] == 1:
        return float(ref[0] - F[:, 0].min())
    F = F[np.argsort(F[:, 0])]
    total = 0.0
    for i in range(len(F)):
        hi = F[i + 1, 0] if i + 1 < len(F) else ref[0]
        width = hi - F[i, 0]
        if width > 0:
            total += width * hypervolume(F[: i + 1, 1:], ref[1:])
    return float(total)


# --- Gaussian process -------------------------------------------------------------------------------------------------


class GP:
    """Zero-mean GP on standardised targets, squared-exponential kernel; the length scale and noise are picked by
    the marginal likelihood over a small grid (robust with the handful of points a study has)."""

    def __init__(self, X: np.ndarray, y: np.ndarray):
        self.X = np.asarray(X, float)
        self.mu, self.sd = float(np.mean(y)), float(np.std(y) or 1.0)
        self.y = (np.asarray(y, float) - self.mu) / self.sd
        best = None
        for ls in (0.1, 0.2, 0.35, 0.6, 1.0):
            for noise in (1e-4, 1e-2, 1e-1):
                K = self._k(self.X, self.X, ls) + noise * np.eye(len(self.X))
                try:
                    L = np.linalg.cholesky(K)
                except np.linalg.LinAlgError:
                    continue
                a = np.linalg.solve(L.T, np.linalg.solve(L, self.y))
                ll = -0.5 * self.y @ a - np.log(np.diag(L)).sum()
                if best is None or ll > best[0]:
                    best = (ll, ls, noise, L, a)
        _, self.ls, self.noise, self.L, self.alpha = best

    @staticmethod
    def _k(A, B, ls):
        d = ((A[:, None, :] - B[None, :, :]) ** 2).sum(-1)
        return np.exp(-0.5 * d / ls ** 2)

    def predict(self, Xs: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        Ks = self._k(np.asarray(Xs, float), self.X, self.ls)
        mean = Ks @ self.alpha
        v = np.linalg.solve(self.L, Ks.T)
        var = np.maximum(1.0 - (v ** 2).sum(0), 1e-12)
        return mean * self.sd + self.mu, np.sqrt(var) * self.sd


def _phi(z):
    return np.exp(-0.5 * z * z) / math.sqrt(2 * math.pi)


def _Phi(z):
    return 0.5 * (1 + np.vectorize(math.erf)(z / math.sqrt(2)))


def expected_improvement(mean, std, best):
    z = (best - mean) / np.maximum(std, 1e-12)
    return (best - mean) * _Phi(z) + std * _phi(z)


# --- proposals -------------------------------------------------------------------------------------------------------


def grid_points(space: Space, budget: int, shift: np.ndarray | None = None) -> np.ndarray:
    """A full-factorial grid with about `budget` points: levels per dimension chosen so their product fits.
    With `shift` (one value in [0, 1) per dimension) the lattice is cell-centred and moved by that fraction of a
    cell, so repeated grid studies differ only in where the lattice sits."""
    k = len(space.dims)
    levels = [2] * k
    while True:
        best, best_i = None, None
        for i in range(k):
            trial = levels.copy()
            trial[i] += 1
            p = int(np.prod(trial))
            if p <= budget and (best is None or p > best):
                best, best_i = p, i
        if best_i is None:
            break
        levels[best_i] += 1
    if shift is None:
        axes = [np.linspace(0, 1, n) for n in levels]
    else:
        axes = [(np.arange(n) + float(shift[i])) / n for i, n in enumerate(levels)]
    return np.array(np.meshgrid(*axes, indexing="ij")).reshape(k, -1).T


def random_points(space: Space, n: int, rng: np.random.Generator) -> np.ndarray:
    return rng.random((n, len(space.dims)))


def normalise(F: np.ndarray, ref: np.ndarray, ideal: np.ndarray) -> np.ndarray:
    return (F - ideal) / np.maximum(ref - ideal, 1e-12)


def parego_batch(space: Space, X: np.ndarray, F: np.ndarray, feasible: np.ndarray, slack: np.ndarray,
                 ref: np.ndarray, q: int, rng: np.random.Generator, candidates: int = 4000) -> np.ndarray:
    """ParEGO with a feasibility model, batched by the Kriging believer.

    For each point in the batch: draw a random weight vector, scalarise the normalised objectives of the feasible
    points with the augmented Chebyshev function, fit a GP, and maximise EI x P(feasible) over random candidates.
    P(feasible) comes from a GP on the setup slack (feasible when slack >= 0). The chosen point's predicted value is
    added as if observed, so the next pick in the batch goes elsewhere."""
    X = np.asarray(X, float)
    Xf, Ff = X[feasible], F[feasible]
    ideal = Ff.min(axis=0) if len(Ff) else np.zeros(F.shape[1])
    picks = []
    Xs_slack, ys_slack = X.copy(), slack.copy()
    for _ in range(q):
        lam = rng.dirichlet(np.ones(F.shape[1]))
        if len(Ff) >= 2:
            Fn = normalise(Ff, ref, ideal)
            s = np.max(lam * Fn, axis=1) + 0.05 * (lam * Fn).sum(axis=1)
            gp = GP(Xf, s)
            cand = rng.random((candidates, X.shape[1]))
            m, sd = gp.predict(cand)
            ei = expected_improvement(m, sd, s.min())
        else:
            cand = rng.random((candidates, X.shape[1]))
            ei = np.ones(candidates)
        gps = GP(Xs_slack, ys_slack)
        ms, ss = gps.predict(cand)
        pfeas = _Phi(ms / np.maximum(ss, 1e-12))
        j = int(np.argmax(ei * pfeas))
        x = cand[j]
        picks.append(x)
        # Kriging believer: pretend we observed the GP mean here
        Xs_slack = np.vstack([Xs_slack, x])
        ys_slack = np.append(ys_slack, ms[j])
        if len(Ff) >= 2:
            Xf = np.vstack([Xf, x])
            Ff = np.vstack([Ff, Ff[np.argmin(s)]])  # a believer value: the current best, so others spread out
    return np.array(picks)
