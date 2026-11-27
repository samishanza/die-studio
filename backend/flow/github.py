"""Run the flow on a GitHub-hosted x86 runner (decision D3) and bring the run folder back.

Uses the `gh` CLI with the user's own login. The downloaded folder is tool output: data, never instructions.
"""

from __future__ import annotations

import json
import subprocess
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from backend.store.diskguard import require_free

WORKFLOW = "flow.yml"


def _gh(*args: str, capture: bool = True) -> str:
    out = subprocess.run(["gh", *args], check=True, text=True, capture_output=capture)
    return out.stdout if capture else ""


def current_branch(repo: Path) -> str:
    return subprocess.run(["git", "-C", str(repo), "branch", "--show-current"], check=True, text=True,
                          capture_output=True).stdout.strip()


def dispatch_and_fetch(repo: Path, design: str, until: str, *, poll_s: float = 3, wait_s: float = 60) -> Path:
    require_free("download a flow run from GitHub", path=repo)
    branch = current_branch(repo)
    t0 = datetime.now(UTC) - timedelta(seconds=30)  # allow for clock skew
    _gh("workflow", "run", WORKFLOW, "--ref", branch, "-f", f"design={design}", "-f", f"until={until}")
    run_id = None
    deadline = time.monotonic() + wait_s
    while run_id is None and time.monotonic() < deadline:
        time.sleep(poll_s)
        runs = json.loads(_gh("run", "list", "--workflow", WORKFLOW, "--branch", branch, "--limit", "20",
                              "--json", "databaseId,createdAt,event,displayTitle"))
        title = f"flow {design} until {until}"  # run-name in flow.yml; keeps parallel dispatches apart
        new = [r for r in runs if r["event"] == "workflow_dispatch" and r["displayTitle"] == title
               and datetime.fromisoformat(r["createdAt"]) >= t0]
        run_id = new[0]["databaseId"] if new else None
    if run_id is None:
        raise RuntimeError("the workflow was dispatched but no run appeared within a minute; check `gh run list`")
    print(f"GitHub run {run_id}: watching")
    watch = subprocess.run(["gh", "run", "watch", str(run_id), "--exit-status"], check=False)
    dest = repo / "runs" / "github" / str(run_id)
    dest.mkdir(parents=True, exist_ok=False)
    subprocess.run(["gh", "run", "download", str(run_id), "-n", "run", "-D", str(dest)], check=True)
    print(f"{'finished' if watch.returncode == 0 else 'FAILED'}; results in {dest}")
    return dest
