"""Run flow evaluations on a Slurm cluster (Stanford FarmShare) under Apptainer, and bring slim records back.

Access is through an SSH session the user opened themselves (SUNet and Duo); connection sharing (`ControlMaster`
in ~/.ssh/config, host alias `farmshare`) lets these commands reuse it. Nothing here handles credentials: with no
open session every command fails fast (`BatchMode=yes`) and says so.

Layout on the cluster, under /scratch/users/$USER/die-studio:
  sif/orfs-<digest8>.sif   the pinned image, pulled once by digest (plan, Compute venue)
  repo/                    a copy of this repository's code and designs (rsync; never edited there)
  repo/.venv/              Python for `die run` and the slim step
  repo/runs/               full run folders (pruned) and batch-<tag>/<key>.json results
Each array task runs one item with `batch_runner --index $SLURM_ARRAY_TASK_ID --executor apptainer`.
"""

from __future__ import annotations

import json
import shlex
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from backend.flow.executor import ORFS_IMAGE
from backend.flow.slim import SLIM_EXCLUDES
from backend.store.diskguard import require_free

HOST = "farmshare"
SSH = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15"]
ROOT = "/scratch/users/$USER/die-studio"
SIF = f"{ROOT}/sif/orfs-{ORFS_IMAGE.split(':')[1][:8]}.sif"
# What the cluster copy needs: code, designs, packaging. Never runs/, frontend/, explore/ or local environments.
FETCH_MIN_FREE_GB = 15.0
SYNC = ["backend", "designs", "generators", "macros", "pyproject.toml", "README.md"]
SYNC_EXCLUDES = ["__pycache__", "*.pyc", ".pytest_cache"]
POLL_S = 60
# Default Slurm wall limit per task: the 300-minute flow budget plus room for container start and the slim step.
# A shorter limit starts much sooner on a busy cluster (backfill), so small known designs may pass less; a task that
# hits its limit is classified `job_timeout` (infrastructure), never `budget`, so a short limit cannot refuse a point.
TASK_MINUTES = 330


class NoSession(RuntimeError):
    pass


@dataclass
class Venue:
    host: str = HOST
    root: str = ROOT
    sif: str = SIF
    partition: str = "normal"

    # --- plumbing -----------------------------------------------------------------------------------------------
    def ssh(self, script: str, *, check: bool = True, timeout: float = 600) -> str:
        """Run a bash login-shell script on the login node (login shell: `module` is defined there)."""
        p = subprocess.run([*SSH, self.host, "bash -lc " + shlex.quote(script)], text=True, capture_output=True,
                           timeout=timeout, check=False)
        if p.returncode == 255:
            raise NoSession(f"cannot reach {self.host} (no open SSH session? run `ssh {self.host}` in your own "
                            f"terminal and approve Duo): {p.stderr.strip()[-200:]}")
        if check and p.returncode:
            raise RuntimeError(f"remote command failed ({p.returncode}): {p.stderr.strip()[-500:]}")
        return p.stdout

    def remote_root(self) -> str:
        return self.ssh(f"echo {self.root}").strip()

    def rsync(self, src: list[str], dest: str, extra: list[str] = ()) -> None:
        cmd = ["rsync", "-a", "--delete", "-e", " ".join(SSH), *extra, *src, dest]
        p = subprocess.run(cmd, text=True, capture_output=True, check=False)
        if p.returncode:
            raise RuntimeError(f"rsync failed ({p.returncode}): {p.stderr.strip()[-500:]}")

    # --- setup --------------------------------------------------------------------------------------------------
    def sync_code(self, repo: Path) -> str:
        """Copy code and designs to the cluster; returns the commit they came from (with -dirty if uncommitted)."""
        root = self.remote_root()
        self.ssh(f"mkdir -p {root}/repo/runs")
        excl = [f"--exclude={x}" for x in SYNC_EXCLUDES]
        for item in SYNC:
            if (repo / item).exists():
                src = str(repo / item) + ("/" if (repo / item).is_dir() else "")
                dest = f"{self.host}:{root}/repo/{item}" + ("/" if (repo / item).is_dir() else "")
                self.rsync([src], dest, excl)
        return git_commit(repo)

    def ensure_env(self) -> None:
        """A venv for `die run` (pydantic) and the slim step (numpy), created once; the SIF must already exist."""
        root = self.remote_root()
        self.ssh(f"test -f {self.sif} || {{ echo 'SIF missing: {self.sif}' >&2; exit 3; }}; "
                 f"cd {root}/repo && {{ test -x .venv/bin/die || {{ python3 -m venv .venv && "
                 f".venv/bin/pip install -q -e . numpy; }}; }} && .venv/bin/die --help >/dev/null", timeout=1200)

    # --- jobs ---------------------------------------------------------------------------------------------------
    def submit(self, items: list[dict], tag: str, *, cpus: int = 2, mem_gb: int = 8, until: str = "gr_label",
               minutes: int = TASK_MINUTES) -> str:
        """Submit one array job, one task per item; returns the Slurm job id."""
        root = self.remote_root()
        d = f"{root}/repo/runs/batch-{tag}"
        script = "\n".join([
            "#!/bin/bash -l",
            f"#SBATCH -p {self.partition}", f"#SBATCH -c {cpus}", f"#SBATCH --mem={mem_gb}G",
            f"#SBATCH --time={minutes}", f"#SBATCH -J die-{tag}"[:40], f"#SBATCH -o {d}/slurm-%a.log",
            f"#SBATCH --array=0-{len(items) - 1}",
            "module load apptainer",
            f"export DIE_SIF={self.sif}",
            f"cd {root}/repo",
            (f"exec .venv/bin/python -m backend.explore.batch_runner --items {d}/items.json --tag {tag} "
             f"--until {until} --index $SLURM_ARRAY_TASK_ID --executor apptainer"),
        ])
        payload = json.dumps(items)
        out = self.ssh(f"set -e; mkdir -p {d}; cat > {d}/items.json <<'DIE_EOF'\n{payload}\nDIE_EOF\n"
                       f"cat > {d}/job.sbatch <<'DIE_EOF'\n{script}\nDIE_EOF\n"
                       f"sbatch --parsable {d}/job.sbatch")
        return out.strip().split(";")[0]

    def states(self, job: str) -> dict[int, dict]:
        """Per array task: Slurm state, elapsed and CPU time, node (from sacct)."""
        out = self.ssh(f"sacct -n -P -X -j {job} --format=JobID,State,ElapsedRaw,TotalCPU,AllocCPUS,NodeList,ExitCode",
                       check=False)
        tasks: dict[int, dict] = {}
        for line in out.splitlines():
            f = line.split("|")
            if len(f) < 7 or "_" not in f[0] or "[" in f[0]:
                continue
            tasks[int(f[0].split("_")[1])] = {"state": f[1], "elapsed_s": int(f[2] or 0), "total_cpu": f[3],
                                               "cpus": int(f[4] or 0), "node": f[5], "exit": f[6]}
        return tasks

    def wait(self, job: str, n: int, *, poll_s: float = POLL_S) -> dict[int, dict]:
        print(f"Slurm job {job}: {n} tasks; polling every {poll_s:.0f} s", flush=True)
        while True:
            t = self.states(job)
            done = {k: v for k, v in t.items() if v["state"].split()[0] not in ("PENDING", "RUNNING", "REQUEUED",
                                                                              "CONFIGURING", "COMPLETING")}
            if len(done) >= n:
                return t
            time.sleep(poll_s)

    def fetch(self, repo: Path, tag: str, *, full_results: bool = False) -> Path:
        """Copy the batch results and the slim parts of each run folder into runs/farmshare/<tag>/."""
        # User rule (2026-11-29): large records stay on FarmShare until this Mac has at least 15 GB free.
        require_free("copy run records back from FarmShare", needed_gb=FETCH_MIN_FREE_GB, path=repo)
        root = self.remote_root()
        dest = repo / "runs" / "farmshare" / tag
        dest.mkdir(parents=True, exist_ok=True)
        self.rsync([f"{self.host}:{root}/repo/runs/batch-{tag}/"], str(dest / "batch") + "/")
        folders = sorted({r["run_id"] for r in read_results(dest / "batch").values() if r.get("run_id")})
        excl = [f"--exclude={x}" for x in (("orfs/objects/",) if full_results else SLIM_EXCLUDES)]
        for f in folders:
            self.rsync([f"{self.host}:{root}/repo/runs/{f}/"], str(dest / f) + "/", excl)
        return dest


def read_results(batch_dir: Path) -> dict[str, dict]:
    return {p.stem: json.loads(p.read_text()) for p in sorted(batch_dir.glob("*.json")) if p.name != "items.json"}


def git_commit(repo: Path) -> str:
    sha = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], check=False, text=True,
                         capture_output=True).stdout.strip()
    dirty = subprocess.run(["git", "-C", str(repo), "status", "--porcelain", "--", *SYNC], check=False, text=True,
                           capture_output=True).stdout.strip()
    return sha + ("-dirty" if dirty else "")


def run_batch(repo: Path, items: list[dict], tag: str, *, cpus: int = 2, mem_gb: int = 8, until: str = "gr_label",
              minutes: int = TASK_MINUTES, venue: Venue | None = None, on_submit=None,
              full_results: bool = False) -> tuple[Path, dict]:
    """Sync, submit, wait, fetch. Returns the local folder and provenance (commit, job id, per-task accounting)."""
    v = venue or Venue()
    commit = v.sync_code(repo)
    v.ensure_env()
    job = v.submit(items, tag, cpus=cpus, mem_gb=mem_gb, until=until, minutes=minutes)
    if on_submit:
        on_submit(job, commit)
    tasks = v.wait(job, len(items))
    dest = v.fetch(repo, tag, full_results=full_results)
    prov = {"venue": "farmshare", "slurm_job": job, "commit": commit, "image": ORFS_IMAGE, "cpus": cpus,
            "minutes": minutes,
            "tasks": {items[k]["key"]: t for k, t in tasks.items() if k < len(items)}}
    (dest / "provenance.json").write_text(json.dumps(prov, indent=1))
    return dest, prov
