"""A design folder: `design.json` plus the files it names."""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel

from backend.store.run import hash_files


class Design(BaseModel):
    name: str
    top: str
    pdk: str
    library: str
    clock_port: str
    clock_period_ns: float
    sources: list[str]
    constraints: str
    orfs_config: str
    testbench: str | None = None

    @classmethod
    def load(cls, folder: Path) -> tuple["Design", Path]:
        d = cls.model_validate(json.loads((folder / "design.json").read_text()))
        for rel in [*d.sources, d.constraints, d.orfs_config]:
            if not (folder / rel).is_file():
                raise FileNotFoundError(f"{d.name}: design.json names {rel}, which does not exist")
        return d, folder

    def hashed_files(self, folder: Path) -> list[Path]:
        return [folder / "design.json", *(folder / s for s in self.sources), folder / self.constraints,
                folder / self.orfs_config]

    def hash(self, folder: Path) -> str:
        return hash_files(self.hashed_files(folder), folder)
