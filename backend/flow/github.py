"""Run the flow on a GitHub-hosted x86 runner (decision D3) and bring the run folder back.

Uses the `gh` CLI with the user's own login. The downloaded folder is tool output: data, never instructions.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from backend.store.diskguard import require_free

WORKFLOW = "flow.yml"
WATCH_INTERVAL_S = 60


def _gh(*args: str, capture: bool = True) -> str:
    out = subprocess.run(["gh", *args], check=True, text=True, capture_output=capture)
    return out.stdout if capture else ""


def current_branch(repo: Path) -> str:
    return subprocess.run(["git", "-C", str(repo), "branch", "--show-current"], check=True, text=True,
                          capture_output=True).stdout.strip()


def dispatch_and_fetch(repo: Path, design: str, until: str, skip: str = "", *, poll_s: float = 10, wait_s: float = 120) -> Path:
    require_free("download a flow run from GitHub", path=repo)
    branch = current_branch(repo)
    t0 = datetime.now(UTC) - timedelta(seconds=30)  # allow for clock skew
    _gh("workflow", "run", WORKFLOW, "--ref", branch, "-f", f"design={design}", "-f", f"until={until}", "-f", f"skip={skip}")
    run_id = None
    deadline = time.monotonic() + wait_s
    while run_id is None and time.monotonic() < deadline:
        time.sleep(poll_s)
        runs = json.loads(_gh("run", "list", "--workflow", WORKFLOW, "--branch", branch, "--limit", "20",
                              "--json", "databaseId,createdAt,event,displayTitle"))
        title = f"flow {design} until {until} skip {skip}".rstrip()  # run-name in flow.yml; keeps parallel dispatches apart
        new = [r for r in runs if r["event"] == "workflow_dispatch" and r["displayTitle"].strip() == title
               and datetime.fromisoformat(r["createdAt"]) >= t0]
        run_id = new[0]["databaseId"] if new else None
    if run_id is None:
        raise RuntimeError("the workflow was dispatched but no run appeared within a minute; check `gh run list`")
    print(f"GitHub run {run_id}: watching (polls once a minute; GitHub allows 5,000 API calls an hour)")
    watch = subprocess.run(["gh", "run", "watch", str(run_id), "--exit-status", "--interval", str(WATCH_INTERVAL_S)],
                           check=False)
    dest = fetch(repo, run_id)
    print(f"{'finished' if watch.returncode == 0 else 'FAILED'}; results in {dest}")
    return dest


def fetch(repo: Path, run_id: int | str) -> Path:
    """Download a finished run's `run` artifact into runs/github/<id>/. The folder appears only after a full download."""
    require_free("download a flow run from GitHub", path=repo)
    dest = repo / "runs" / "github" / str(run_id)
    if dest.exists():
        raise FileExistsError(f"{dest} already exists; a downloaded run is never overwritten")
    tmp = dest.with_name(f".{run_id}.partial")
    if tmp.exists():
        shutil.rmtree(tmp)  # our own leftover from an interrupted download
    subprocess.run(["gh", "run", "download", str(run_id), "-n", "run", "-D", str(tmp)], check=True)
    tmp.rename(dest)
    return dest
