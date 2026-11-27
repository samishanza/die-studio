"""Run folders: `runs/<timestamp>-<design>-<pdk>/manifest.json`. A run folder is created once and never reused."""

from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field

from backend.model.metric import Metric

SCHEMA_VERSION = 1


class StageRecord(BaseModel):
    name: str
    command: list[str]
    status: str = Field(description="ok | failed | skipped | refused")
    exit_code: Optional[int] = None
    wall_s: Optional[float] = None
    log: Optional[str] = Field(None, description="path relative to the run folder")
    metrics: list[Metric] = []
    note: Optional[str] = None


class Refusal(BaseModel):
    code: str  # drc_violations | lvs_mismatch | timing_violated | route_overflow | budget_exceeded
    reason: str


class Manifest(BaseModel):
    schema_version: int = SCHEMA_VERSION
    run_id: str
    design: str
    pdk: str
    library: str
    design_hash: str = Field(description="sha256 over the design's source files, config and constraints")
    parameters: dict[str, object] = {}
    executor: str
    image: Optional[str] = None
    tool_versions: dict[str, str] = {}
    started_at: str
    finished_at: Optional[str] = None
    stages: list[StageRecord] = []
    refusal: Optional[Refusal] = None


def hash_files(paths: list[Path], root: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(paths, key=lambda q: q.relative_to(root).as_posix()):
        h.update(p.relative_to(root).as_posix().encode() + b"\0")
        h.update(p.read_bytes() + b"\0")
    return h.hexdigest()


class Run:
    """An open run. Writes the manifest atomically after each stage; refuses to touch a finished run."""

    def __init__(self, folder: Path, manifest: Manifest):
        self.folder = folder
        self.manifest = manifest

    @property
    def path(self) -> Path:
        return self.folder / "manifest.json"

    @classmethod
    def create(cls, runs_dir: Path, design: str, pdk: str, *, now: Optional[datetime] = None,
               **fields) -> "Run":
        now = now or datetime.now(timezone.utc)
        stamp = now.strftime("%Y%m%dT%H%M%SZ")
        runs_dir.mkdir(parents=True, exist_ok=True)
        for n in range(100):
            run_id = f"{stamp}-{design}-{pdk}" + (f"-{n}" if n else "")
            folder = runs_dir / run_id
            try:
                folder.mkdir()  # exclusive: an existing folder is never reused
                break
            except FileExistsError:
                continue
        else:
            raise RuntimeError(f"could not create a unique run folder for {stamp}")
        run = cls(folder, Manifest(run_id=run_id, design=design, pdk=pdk, started_at=now.isoformat(), **fields))
        (folder / "logs").mkdir()
        run.save()
        return run

    @classmethod
    def load(cls, folder: Path) -> "Run":
        return cls(folder, Manifest.model_validate_json((folder / "manifest.json").read_text()))

    @property
    def finished(self) -> bool:
        return self.manifest.finished_at is not None

    def save(self) -> None:
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(self.manifest.model_dump_json(indent=2))
        os.replace(tmp, self.path)

    def add_stage(self, record: StageRecord) -> None:
        if self.finished:
            raise RuntimeError(f"run {self.manifest.run_id} is finished; never edit a finished run")
        self.manifest.stages.append(record)
        self.save()

    def finish(self, refusal: Optional[Refusal] = None, *, now: Optional[datetime] = None) -> None:
        if self.finished:
            raise RuntimeError(f"run {self.manifest.run_id} is already finished")
        self.manifest.refusal = refusal
        self.manifest.finished_at = (now or datetime.now(timezone.utc)).isoformat()
        self.save()
        os.chmod(self.path, 0o444)  # a finished manifest is read-only


def manifest_json_schema() -> str:
    return json.dumps(Manifest.model_json_schema(), indent=2)
