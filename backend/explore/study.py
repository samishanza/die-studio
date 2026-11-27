"""A study: one search strategy on one design with a fixed evaluation budget, evaluated round by round on GitHub.

State lives in explore/studies/<name>.json (committed: it is small and is the research record). Each evaluation
keeps the proposed settings, the GitHub and flow run ids, the gate verdict and the objective values read from the
run's manifest. A study resumes from its file after an interruption.
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np

from backend.explore.core import (
    grid_points,
    hypervolume,
    parego_batch,
    pareto_mask,
    random_points,
)
from backend.explore.spaces import SPACES
from backend.gate.gate import check as gate_check
from backend.store.run import Manifest

STRATEGIES = ("grid", "random", "bo")


@dataclass
class Evaluation:
    key: str
    round: int
    settings: dict
    u: list[float]
    github_run: int | None = None
    run_id: str | None = None
    admitted: bool = False
    refusal: str | None = None
    objectives: dict | None = None  # clock_period_ns, power_w, die_area_um2
    setup_wns: float | None = None
    flow_seconds: float | None = None


@dataclass
class Study:
    name: str
    design: str
    strategy: str
    budget: int
    batch: int
    seed: int
    evaluations: list[Evaluation] = field(default_factory=list)
    rounds: list[dict] = field(default_factory=list)  # {round, github_run, minutes}
    space: str = "mac8"

    @property
    def sp(self):
        return SPACES[self.space]

    @classmethod
    def load(cls, path: Path) -> Study:
        d = json.loads(path.read_text())
        d["evaluations"] = [Evaluation(**e) for e in d["evaluations"]]
        return cls(**d)

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self), indent=1))
        tmp.replace(path)

    # --- proposals ----------------------------------------------------------------------------------------------
    def propose(self) -> np.ndarray:
        done = len(self.evaluations)
        q = min(self.batch, self.budget - done)
        rng = np.random.default_rng(self.seed + 1000 * len(self.rounds))
        if self.strategy == "grid":  # seed 1: the endpoint lattice; other seeds: the lattice shifted at random
            shift = None if self.seed == 1 else np.random.default_rng(self.seed).random(len(self.sp.space.dims))
            return grid_points(self.sp.space, self.budget, shift)[done:done + q]
        if self.strategy == "random" or (self.strategy == "bo" and done < self.batch):
            return random_points(self.sp.space, q, rng)  # BO starts from one random batch
        X = np.array([e.u for e in self.evaluations])
        ok = np.array([e.objectives is not None for e in self.evaluations])
        F = np.array([[e.objectives[k] for k in self.sp.objectives] if e.objectives else [np.nan] * 3
                      for e in self.evaluations])
        slack = np.array([e.setup_wns if e.setup_wns is not None else -1.0 for e in self.evaluations])
        feasible = np.array([e.admitted for e in self.evaluations]) & ok
        return parego_batch(self.sp.space, X, F, feasible, slack, self.sp.ref, q, rng)

    # --- results ------------------------------------------------------------------------------------------------
    def front(self) -> list[Evaluation]:
        feas = [e for e in self.evaluations if e.admitted and e.objectives]
        if not feas:
            return []
        F = np.array([[e.objectives[k] for k in self.sp.objectives] for e in feas])
        return [e for e, keep in zip(feas, pareto_mask(F)) if keep]

    def hv_curve(self) -> list[float]:
        out = []
        for n in range(1, len(self.evaluations) + 1):
            feas = [e for e in self.evaluations[:n] if e.admitted and e.objectives]
            F = np.array([[e.objectives[k] for k in self.sp.objectives] for e in feas]) if feas else np.zeros((0, 3))
            out.append(hypervolume(F, self.sp.ref) / float(np.prod(self.sp.ref)))
        return out


def read_evaluation(manifest_path: Path, space: str = "mac8", point: dict | None = None) -> dict:
    """Objective values and gate verdict from a finished run's manifest (finish-stage signoff metrics)."""
    m = Manifest.model_validate_json(manifest_path.read_text())
    refusal = m.refusal or gate_check(m)
    finish = next((s for s in m.stages if s.name == "finish"), None)
    vals = {x.name: x.value for x in finish.metrics} if finish else {}
    period = float((m.parameters or {}).get("clock_period_ns") or 0)
    out = {"run_id": m.run_id, "admitted": refusal is None, "refusal": refusal.code if refusal else None,
           "setup_wns": vals.get("timing.setup.ws"),
           "flow_seconds": sum(s.wall_s or 0 for s in m.stages)}
    if "power.total" in vals and "design.die.area" in vals:
        out["objectives"] = SPACES[space].evaluate(vals, point or {}, period)
    return out


def run_round(study: Study, repo: Path, path: Path) -> None:
    from backend.flow.github import dispatch, watch_and_fetch

    U = study.propose()
    rnd = len(study.rounds) + 1
    items = []
    for k, u in enumerate(U):
        key = f"r{rnd}-{k}"
        point = study.sp.space.decode(u)
        design, settings = study.sp.split(point)
        study.evaluations.append(Evaluation(key, rnd, point, [float(x) for x in u]))
        items.append({"key": key, "design": design, "set": settings})
    tag = f"{study.name}-r{rnd}"
    t0 = time.time()
    gh = dispatch(repo, "batch.yml", {"tag": tag, "batch": json.dumps(items), "until": "extract"}, f"batch {tag}")
    study.rounds.append({"round": rnd, "github_run": gh, "status": "running"})
    study.save(path)
    ok, dest = watch_and_fetch(repo, gh)
    index = json.loads((dest / f"batch-{tag}.json").read_text()) if (dest / f"batch-{tag}.json").exists() else {}
    for e in study.evaluations:
        if e.round != rnd:
            continue
        e.github_run = gh
        hit = index.get(e.key, {})
        if hit.get("run_id") and (dest / hit["run_id"] / "manifest.json").exists():
            r = read_evaluation(dest / hit["run_id"] / "manifest.json", study.space, e.settings)
            e.run_id, e.admitted, e.refusal = r["run_id"], r["admitted"], r["refusal"]
            e.objectives, e.setup_wns, e.flow_seconds = r.get("objectives"), r["setup_wns"], r["flow_seconds"]
        else:
            e.refusal = "not_run"
    study.rounds[-1].update(status="done" if ok else "failed", wall_minutes=round((time.time() - t0) / 60, 1))
    study.save(path)


def run_study(study: Study, repo: Path, path: Path) -> None:
    while len(study.evaluations) < study.budget:
        run_round(study, repo, path)
        e = study.evaluations
        print(f"{study.name}: {len(e)}/{study.budget} evaluated, {sum(x.admitted for x in e)} admitted, "
              f"hypervolume {study.hv_curve()[-1]:.4f}", flush=True)
