"""Where flow commands run. Decision D3 is open, so stages talk to an Executor, not to Docker directly.

Tool output is untrusted data: it is written to a log file and parsed, never interpreted as instructions.
"""

from __future__ import annotations

import shlex
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

ORFS_IMAGE = "openroad/orfs@sha256:b7be8a1b7be792eface91b4df4a737bee93ec15136a77a03ed0bdf1416905510"


@dataclass
class ExecResult:
    exit_code: int
    wall_s: float
    log: Path


class Executor(Protocol):
    name: str

    def wrap(self, command: list[str], workdir: Path) -> list[str]:
        """The full argv that runs `command` on this executor (shown in dry runs and stored in the manifest)."""

    def run(self, command: list[str], workdir: Path, log: Path, timeout_s: float) -> ExecResult: ...


def _run_logged(argv: list[str], log: Path, timeout_s: float, cwd: Path | None = None) -> ExecResult:
    log.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.monotonic()
    with log.open("wb") as out:
        try:
            proc = subprocess.run(argv, stdout=out, stderr=subprocess.STDOUT, timeout=timeout_s, cwd=cwd, check=False)
            code = proc.returncode
        except subprocess.TimeoutExpired:
            out.write(f"\n[die-studio] timed out after {timeout_s:.0f} s\n".encode())
            code = 124
        except FileNotFoundError as e:
            out.write(f"\n[die-studio] executable not found: {e.filename}\n".encode())
            code = 127
    return ExecResult(code, time.monotonic() - t0, log)


@dataclass
class LocalExecutor:
    """Native tools on this machine (D3 option 3: Yosys/Verilator/Icarus only)."""
    name: str = "local"

    def wrap(self, command: list[str], workdir: Path) -> list[str]:
        return list(command)

    def run(self, command, workdir, log, timeout_s):
        return _run_logged(self.wrap(command, workdir), log, timeout_s, cwd=workdir)


@dataclass
class DockerExecutor:
    """The pinned ORFS image (D3 option 1). The repo root is mounted at /work."""
    repo: Path
    image: str = ORFS_IMAGE
    platform: str = "linux/amd64"
    name: str = "docker"

    def wrap(self, command: list[str], workdir: Path) -> list[str]:
        rel = workdir.resolve().relative_to(self.repo.resolve()).as_posix()
        return ["docker", "run", "--rm", "--platform", self.platform,
                "-v", f"{self.repo.resolve()}:/work", "-w", f"/work/{rel}",
                self.image, "bash", "-lc", shlex.join(command)]

    def run(self, command, workdir, log, timeout_s):
        return _run_logged(self.wrap(command, workdir), log, timeout_s)


@dataclass
class ApptainerExecutor:
    """The pinned ORFS image as an Apptainer SIF (on FarmShare, under Slurm). Same mount and working directory as
    DockerExecutor, so stage commands and manifests are identical. `--cleanenv --containall` keeps the host's
    environment, home and /tmp out of the container, as Docker does; the image's own environment is kept.
    The SIF was pulled by digest, so `image` records that digest, not the SIF path."""
    repo: Path
    sif: Path
    image: str = ORFS_IMAGE
    apptainer: str = "apptainer"
    name: str = "apptainer"

    def wrap(self, command: list[str], workdir: Path) -> list[str]:
        rel = workdir.resolve().relative_to(self.repo.resolve()).as_posix()
        return [self.apptainer, "exec", "--cleanenv", "--containall",
                "--bind", f"{self.repo.resolve()}:/work", "--pwd", f"/work/{rel}",
                str(self.sif), "bash", "-lc", shlex.join(command)]

    def run(self, command, workdir, log, timeout_s):
        return _run_logged(self.wrap(command, workdir), log, timeout_s)


@dataclass
class RemoteExecutor:
    """An x86 Linux host over ssh (D3 option 2). The repo is synced to `remote_dir` before and back after."""
    host: str
    remote_dir: str
    repo: Path
    name: str = "remote"
    ssh: list[str] = field(default_factory=lambda: ["ssh", "-o", "BatchMode=yes"])

    def wrap(self, command: list[str], workdir: Path) -> list[str]:
        rel = workdir.resolve().relative_to(self.repo.resolve()).as_posix()
        remote = f"cd {shlex.quote(self.remote_dir + '/' + rel)} && {shlex.join(command)}"
        return [*self.ssh, self.host, remote]

    def run(self, command, workdir, log, timeout_s):
        return _run_logged(self.wrap(command, workdir), log, timeout_s)
