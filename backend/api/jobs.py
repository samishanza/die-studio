"""A small job pool: each job is a `die` subprocess whose output lines are kept and streamed to WebSocket clients.

Lines are tool output (gh, make, OpenROAD): stored and sent as plain text, never interpreted.
"""

from __future__ import annotations

import asyncio
import itertools
import sys
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path


@dataclass
class Job:
    id: int
    argv: list[str]
    created_at: str
    status: str = "queued"  # queued | running | ok | failed
    exit_code: int | None = None
    lines: list[str] = field(default_factory=list)
    _listeners: set[asyncio.Queue] = field(default_factory=set, repr=False)

    def public(self) -> dict:
        return {"id": self.id, "argv": self.argv, "created_at": self.created_at, "status": self.status,
                "exit_code": self.exit_code, "line_count": len(self.lines)}

    def emit(self, line: str) -> None:
        self.lines.append(line)
        for q in list(self._listeners):
            q.put_nowait(line)


class JobPool:
    def __init__(self, repo: Path, max_concurrent: int = 1, die_argv: list[str] | None = None):
        self.repo = repo
        self.jobs: dict[int, Job] = {}
        self._ids = itertools.count(1)
        self._sem = asyncio.Semaphore(max_concurrent)
        self.die_argv = die_argv or [sys.executable, "-u", "-m", "backend.cli"]

    def submit(self, args: list[str]) -> Job:
        job = Job(next(self._ids), [*self.die_argv, *args], datetime.now(UTC).isoformat())
        self.jobs[job.id] = job
        asyncio.get_running_loop().create_task(self._run(job))
        return job

    async def _run(self, job: Job) -> None:
        async with self._sem:
            job.status = "running"
            job.emit(f"$ die {' '.join(job.argv[len(self.die_argv):])}")
            proc = await asyncio.create_subprocess_exec(*job.argv, cwd=self.repo, stdout=asyncio.subprocess.PIPE,
                                                        stderr=asyncio.subprocess.STDOUT)
            assert proc.stdout is not None
            async for raw in proc.stdout:
                job.emit(raw.decode(errors="replace").rstrip("\n"))
            job.exit_code = await proc.wait()
            job.status = "ok" if job.exit_code == 0 else "failed"
            job.emit(f"[die-studio] job {job.id} {job.status} (exit {job.exit_code})")
            for q in list(job._listeners):
                q.put_nowait(None)

    async def follow(self, job: Job):
        """Yield the backlog, then live lines until the job ends."""
        q: asyncio.Queue = asyncio.Queue()
        job._listeners.add(q)
        try:
            for line in list(job.lines):
                yield line
            if job.status in ("ok", "failed"):
                return
            while (line := await q.get()) is not None:
                yield line
        finally:
            job._listeners.discard(q)
