"""A study: one search strategy on one design with a fixed evaluation budget, evaluated round by round on GitHub.

State lives in explore/studies/<name>.json (committed: it is small and is the research record). Each evaluation
keeps the proposed settings, the GitHub and flow run ids, the gate verdict and the objective values read from the
run's manifest. A study resumes from its file after an interruption.
"""

from __future__ import annotations

import json
import re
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
    slurm_job: str | None = None
    outcome: dict | None = None  # backend/flow/failures.py: {kind, code, detail}
    attempts: int = 1  # infrastructure failures are re-run at the same point; this counts tries
    history: list = field(default_factory=list)  # earlier attempts replaced by a recorded re-run (see rerun_points)

    @property
    def counts(self) -> bool:
        """False for an infrastructure failure: such a point is never part of the study's record."""
        if self.outcome and self.outcome.get("kind") == "label_only":
            raise ValueError(f"{self.key}: a study run is always gated; a label-only outcome means a setup error")
        return not (self.outcome and self.outcome.get("kind") == "infra")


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
    venue: str = "github"  # github | farmshare
    task_minutes: int | None = None  # FarmShare first-try Slurm limit (None: TASK_MINUTES); a job_timeout re-runs at it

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
    @property
    def counted(self) -> list[Evaluation]:
        return [e for e in self.evaluations if e.counts]

    def propose(self) -> np.ndarray:
        done = len(self.counted)
        q = min(self.batch, self.budget - done)
        rng = np.random.default_rng(self.seed + 1000 * len(self.rounds))
        if self.strategy == "grid":  # seed 1: the endpoint lattice; other seeds: the lattice shifted at random
            shift = None if self.seed == 1 else np.random.default_rng(self.seed).random(len(self.sp.space.dims))
            return grid_points(self.sp.space, self.budget, shift)[done:done + q]
        if self.strategy == "random" or (self.strategy == "bo" and done < self.batch):
            return random_points(self.sp.space, q, rng)  # BO starts from one random batch
        ev = self.counted
        X = np.array([e.u for e in ev])
        ok = np.array([e.objectives is not None for e in ev])
        F = np.array([[e.objectives[k] for k in self.sp.objectives] if e.objectives else [np.nan] * 3 for e in ev])
        slack = np.array([e.setup_wns if e.setup_wns is not None else -1.0 for e in ev])
        feasible = np.array([e.admitted for e in ev]) & ok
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
        ev = self.counted
        for n in range(1, len(ev) + 1):
            feas = [e for e in ev[:n] if e.admitted and e.objectives]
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


MAX_INFRA_TRIES = 3


def _apply(e: Evaluation, r: dict, dest: Path, space: str) -> None:
    """Fill an evaluation from one batch result (backend/explore/batch_runner.run_item) and its fetched manifest."""
    e.outcome = r.get("outcome")
    m = dest / r["run_id"] / "manifest.json" if r.get("run_id") else None
    if e.outcome and e.outcome["kind"] != "infra" and m and m.exists():
        x = read_evaluation(m, space, e.settings)
        e.run_id, e.admitted, e.refusal = x["run_id"], x["admitted"], x["refusal"]
        e.objectives, e.setup_wns, e.flow_seconds = x.get("objectives"), x["setup_wns"], x["flow_seconds"]
        if e.outcome["kind"] == "refused" and e.outcome["code"] == "budget":
            e.admitted, e.refusal, e.objectives = False, "budget", None
    else:
        e.run_id, e.admitted, e.objectives = r.get("run_id"), False, None
        e.refusal = (e.outcome or {}).get("code") or "no_record"


def _items(study: Study, evals: list[Evaluation]) -> list[dict]:
    out = []
    for e in evals:
        design, settings = study.sp.split(e.settings)
        out.append({"key": f"{e.key}-a{e.attempts}" if e.attempts > 1 else e.key, "design": design, "set": settings})
    return out


def _collect_farmshare(study: Study, repo: Path, path: Path, rnd: int, job: str, tag: str,
                       evals: list[Evaluation]) -> list[Evaluation]:
    """Wait for a submitted round, fetch it, fill evaluations; return those that hit infrastructure failures."""
    from backend.flow.failures import classify
    from backend.flow.slurm import Venue, read_results

    v = Venue()
    tasks = v.wait(job, len(evals))
    dest = v.fetch(repo, tag)
    results = read_results(dest / "batch")
    items = _items(study, evals)
    infra = []
    for k, (e, it) in enumerate(zip(evals, items)):
        e.slurm_job = job
        r = results.get(it["key"])
        state = tasks.get(k, {}).get("state")
        if r is None:  # the task died before writing its result
            o = classify([], slurm_state=state)
            r = {"outcome": {"kind": o.kind, "code": o.code, "detail": o.detail}}
        _apply(e, r, dest, study.space)
        if e.outcome and e.outcome["kind"] == "infra":
            infra.append(e)
    rec = next(x for x in study.rounds if x["round"] == rnd and x.get("slurm_job") == job)
    rec.update(status="done", cpu_minutes=round(sum(t.get("elapsed_s", 0) * t.get("cpus", 0)
                                                   for t in tasks.values()) / 60, 1),
               wall_minutes=round(max((t.get("elapsed_s", 0) for t in tasks.values()), default=0) / 60, 1),
               infra=[e.key for e in infra])
    study.save(path)
    return infra


def run_round_farmshare(study: Study, repo: Path, path: Path, *, cpus: int = 2) -> None:
    """One round on FarmShare. Infrastructure failures are re-run at the same point (same key, attempt + 1) up to
    MAX_INFRA_TRIES; after that they stay recorded as infrastructure failures and are never counted as refusals."""
    U = study.propose()
    rnd = len({x["round"] for x in study.rounds}) + 1
    evals = []
    for k, u in enumerate(U):
        e = Evaluation(f"r{rnd}-{k}", rnd, study.sp.space.decode(u), [float(x) for x in u])
        study.evaluations.append(e)
        evals.append(e)
    _run_evals(study, repo, path, rnd, evals, cpus=cpus)


def _run_evals(study: Study, repo: Path, path: Path, rnd: int, evals: list[Evaluation], *, cpus: int = 2,
               label: str = "", minutes: int | None = None) -> None:
    from backend.flow.slurm import TASK_MINUTES, Venue

    v = Venue()
    minutes = minutes or study.task_minutes or TASK_MINUTES
    first = {e.key: e.attempts for e in evals}  # MAX_INFRA_TRIES counts tries in this call, not earlier recorded runs
    while evals:
        attempt = max(e.attempts for e in evals)
        tag = f"{study.name}-r{rnd}{label}" + (f"-a{attempt}" if attempt > 1 else "")
        commit = v.sync_code(repo)
        v.ensure_env()
        job = v.submit(_items(study, evals), tag, cpus=cpus, minutes=minutes)
        study.rounds.append({"round": rnd, "slurm_job": job, "tag": tag, "commit": commit, "status": "running",
                             "keys": [e.key for e in evals], "venue": "farmshare", "minutes": minutes})
        study.save(path)
        infra = _collect_farmshare(study, repo, path, rnd, job, tag, evals)
        evals = [e for e in infra if e.attempts - first[e.key] + 1 < MAX_INFRA_TRIES]
        if any(e.outcome["code"] == "job_timeout" for e in evals):
            minutes = TASK_MINUTES  # a short first-try limit never refuses a point: it is re-run at the full limit
        for e in evals:
            e.attempts += 1


def rerun_points(study: Study, repo: Path, path: Path, keys: list[str], reason: str) -> None:
    """Re-run evaluations at the same point after a recorded flow-setup fix (a pre-registration amendment). The
    earlier attempt moves to `history` with the reason; the point keeps its key, round and unit-cube position."""
    evals = [e for e in study.evaluations if e.key in set(keys)]
    if len(evals) != len(set(keys)):
        raise ValueError("unknown evaluation keys")
    for e in evals:
        e.history.append({"attempts": e.attempts, "run_id": e.run_id, "slurm_job": e.slurm_job, "outcome": e.outcome,
                          "refusal": e.refusal, "reason": reason})
        e.attempts += 1
        e.run_id, e.admitted, e.refusal, e.objectives, e.outcome = None, False, None, None, None
    n = max((int(m.group(1)) for r in study.rounds if (m := re.search(r"-fix(\d+)", r.get("tag", "")))), default=0) + 1
    _run_evals(study, repo, path, evals[0].round, evals, label=f"-fix{n}")


def retry_infra(study: Study, repo: Path, path: Path, keys: list[str]) -> None:
    """Continue the infrastructure re-runs of points that ran out of tries (or were collected by a resume). A
    job_timeout goes straight to the full Slurm limit, as it would have inside the round."""
    from backend.flow.slurm import TASK_MINUTES

    evals = [e for e in study.evaluations if e.key in set(keys)]
    if len(evals) != len(set(keys)) or any(e.counts for e in evals):
        raise ValueError("retry_infra takes only known keys whose last attempt was an infrastructure failure")
    minutes = TASK_MINUTES if any(e.outcome["code"] == "job_timeout" for e in evals) else None
    rnd = evals[0].round
    last = next((r["tag"] for r in reversed(study.rounds) if set(keys) <= set(r["keys"])), "")
    label = last[len(f"{study.name}-r{rnd}"):].split("-a")[0]
    for e in evals:
        e.attempts += 1
    _run_evals(study, repo, path, rnd, evals, label=label, minutes=minutes)


def resume_farmshare(study: Study, repo: Path, path: Path) -> None:
    """A round interrupted after submission (laptop asleep, session closed): collect it from its Slurm job."""
    rec = study.rounds[-1]
    evals = [e for e in study.evaluations if e.key in rec["keys"]]
    print(f"resuming round {rec['round']} from Slurm job {rec['slurm_job']}", flush=True)
    infra = _collect_farmshare(study, repo, path, rec["round"], rec["slurm_job"], rec["tag"], evals)
    if infra:
        print(f"{len(infra)} infrastructure failures in the resumed round are recorded, not re-run; "
              "they are not counted", flush=True)


def run_study(study: Study, repo: Path, path: Path) -> None:
    if study.venue == "farmshare" and study.rounds and study.rounds[-1].get("status") == "running":
        resume_farmshare(study, repo, path)
    while len(study.counted) < study.budget:
        if study.venue == "farmshare":
            run_round_farmshare(study, repo, path)
        else:
            run_round(study, repo, path)
        e = study.counted
        hv = f", hypervolume {study.hv_curve()[-1]:.4f}" if np.isfinite(study.sp.ref).all() else ""
        print(f"{study.name}: {len(e)}/{study.budget} evaluated, {sum(x.admitted for x in e)} admitted{hv}",
              flush=True)
