"""Run flow evaluations: a whole batch in turn on one GitHub runner, or one item per Slurm array task.

Input: a JSON list of {"key": str, "design": "designs/<name>", "set": {KNOB: value}} (env BATCH, or --items FILE).
Every item is checked against the knob allowlist and the designs folder before anything runs. Each item runs
`die run --json`; its events, the outcome class (backend/flow/failures.py) and its run folder are recorded.
Output: runs/batch-<tag>.json (whole batch) or runs/batch-<tag>/<key>.json (one item). A failed evaluation never
stops the batch. After each run: slim record (backend/flow/slim.py), then prune.

  python -m backend.explore.batch_runner                                  # env BATCH, TAG, UNTIL; Docker
  python -m backend.explore.batch_runner --items F --tag T --index I --executor apptainer
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from backend.flow.failures import FLOW_BUDGET_S, classify
from backend.flow.knobs import validate

REPO = Path(__file__).resolve().parents[2]
# Stages an item may skip besides sim. Without drc and lvs the gate does not check the run (an `infra`/`no_record`
# outcome), so this is only for data sets that are not studies, e.g. designs with an estimated macro that has no GDS.
SKIPPABLE = {"drc", "lvs"}


def check_items(items: list) -> list[dict]:
    out = []
    for it in items:
        key = str(it["key"])
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", key):
            raise ValueError(f"bad key {key!r}")
        design = (REPO / it["design"]).resolve()
        if design.parent != REPO / "designs" or not (design / "design.json").is_file():
            raise ValueError(f"not a design folder: {it['design']}")
        skip = [str(x) for x in it.get("skip", [])]
        if not set(skip) <= SKIPPABLE:
            raise ValueError(f"cannot skip {sorted(set(skip) - SKIPPABLE)}; allowed: {sorted(SKIPPABLE)}")
        x = {"key": key, "design": design.relative_to(REPO).as_posix(), "set": validate(it.get("set", {}))}
        if skip:
            x["skip"] = skip
        cuts = it.get("post_pdn_cuts")
        if cuts:  # strap-removal re-flow check: a cut file under runs/farmshare/strap-cut/cuts/
            c = (REPO / cuts).resolve()
            if c.parent != REPO / "runs/farmshare/strap-cut/cuts" or c.suffix != ".txt":
                raise ValueError(f"post_pdn_cuts must be a .txt under runs/farmshare/strap-cut/cuts/: {cuts}")
            x["post_pdn_cuts"] = c.relative_to(REPO).as_posix()
        out.append(x)
    return out


def prune(folder: str) -> None:
    """Delete a finished run's intermediate files, which the workflow does not upload (same patterns as batch.yml).

    Without this, five ws4x4 runs left the runner just under the flow's free-disk floor and the sixth was refused.
    On a GitHub runner the flow container writes these files as root, so they are removed through the flow image
    (already pulled). Pruning only saves space: a failure is logged and never stops the batch.
    """
    orfs = (REPO / "runs" / folder / "orfs").resolve()
    if orfs.parent.parent != (REPO / "runs").resolve() or not orfs.is_dir():
        return
    try:
        shutil.rmtree(orfs / "objects")
        for f in [*orfs.glob("results/**/[1-5]_*.odb"), *orfs.glob("results/**/6_1_*")]:
            f.unlink(missing_ok=True)
        return
    except FileNotFoundError:
        return
    except PermissionError:
        pass
    image = os.environ.get("IMAGE")
    if not image:
        print(f"prune {folder}: permission denied and no flow image to delete with; left in place", flush=True)
        return
    script = "rm -rf /w/objects; find /w/results \\( -name '[1-5]_*.odb' -o -name '6_1_*' \\) -delete"
    p = subprocess.run(["docker", "run", "--rm", "-v", f"{orfs}:/w", "--entrypoint", "sh", image, "-c", script],
                       text=True, capture_output=True, check=False)
    if p.returncode:
        print(f"prune {folder}: docker delete failed ({p.stderr.strip()[-200:]}); left in place", flush=True)


def run_item(it: dict, until: str, executor: str = "docker", slim: bool = True) -> dict:
    """Run one checked item through `die run --json`; never raises for a flow failure."""
    cmd = [sys.executable, "-m", "backend.cli", "run", it["design"], "--executor", executor, "--until", until, "--skip", ",".join(["sim", *it.get("skip", [])]), "--json",
           "--flow-budget-min", str(FLOW_BUDGET_S / 60)]
    for k, v in it["set"].items():
        cmd += ["--set", f"{k}={v}"]
    if it.get("post_pdn_cuts"):
        cmd += ["--post-pdn-cuts", it["post_pdn_cuts"]]
    print(f"== {it['key']}: {' '.join(cmd)}", flush=True)
    p = subprocess.run(cmd, cwd=REPO, text=True, capture_output=True, check=False)  # a failure is recorded
    print(p.stdout[-3000:], p.stderr[-2000:], flush=True)
    events = []
    for line in p.stdout.splitlines():
        if line.startswith("{"):
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                continue  # only our own event lines are JSON; anything else is ignored
    start = next((e for e in events if e.get("event") == "start"), None)
    folder = start["run_id"] if start else None
    flow_s = sum(e.get("wall_s") or 0 for e in events if e.get("event") == "stage")
    log_tail = ""
    bad = next((e for e in reversed(events) if e.get("event") == "stage" and e.get("status") == "failed"), None)
    if folder and bad:
        logs = sorted((REPO / "runs" / folder / "logs").glob(f"*-{bad['stage']}.log"))
        if logs:
            log_tail = logs[-1].read_text(errors="replace")[-2000:]
    outcome = classify(events, flow_seconds=flow_s, log_tail=log_tail)
    result = {"run_id": folder, "exit": p.returncode, "set": it["set"], "design": it["design"], "events": events,
              "outcome": {"kind": outcome.kind, "code": outcome.code, "detail": outcome.detail}}
    if folder is None:  # refused before starting: keep the reason (e.g. the free-disk guard)
        result["reason"] = (p.stdout + p.stderr).strip()[-300:]
    else:
        if slim:
            try:
                from backend.flow.slim import make_slim
                result["slim"] = make_slim(REPO / "runs" / folder)
            except Exception as e:  # noqa: BLE001  a slim-record failure is recorded, never fatal
                result["slim_error"] = f"{type(e).__name__}: {e}"
        prune(folder)
    return result


def _tag(tag: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", tag):
        sys.exit("bad tag")
    return tag


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="batch_runner")
    ap.add_argument("--items", help="JSON file of items (default: env BATCH)")
    ap.add_argument("--tag", default=os.environ.get("TAG", "batch"))
    ap.add_argument("--until", default=os.environ.get("UNTIL", "gr_label"))
    ap.add_argument("--index", type=int, help="run only this item (a Slurm array task)")
    ap.add_argument("--executor", default="docker", choices=["docker", "apptainer"])
    a = ap.parse_args(argv)
    raw = json.loads(Path(a.items).read_text()) if a.items else json.loads(os.environ["BATCH"])
    items = check_items(raw)
    tag = _tag(a.tag)
    if a.index is not None:
        it = items[a.index]
        out = REPO / "runs" / f"batch-{tag}"
        out.mkdir(parents=True, exist_ok=True)
        (out / f"{it['key']}.json").write_text(json.dumps(run_item(it, a.until, a.executor), indent=1))
        return 0
    results = {}
    for it in items:
        results[it["key"]] = run_item(it, a.until, a.executor)
        (REPO / "runs" / f"batch-{tag}.json").write_text(json.dumps(results, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
