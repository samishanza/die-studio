"""Refuse heavy work when the disk is nearly full (this Mac runs near-full)."""

from __future__ import annotations

import shutil
from pathlib import Path

GB = 1024 ** 3
MIN_FREE_GB = 5.0
HOME = Path.home()


class DiskSpaceError(RuntimeError):
    def __init__(self, free_gb: float, needed_gb: float, what: str):
        self.free_gb = free_gb
        self.needed_gb = needed_gb
        super().__init__(
            f"refusing to {what}: {free_gb:.1f} GB free, need at least {needed_gb:.1f} GB "
            f"(free about {needed_gb - free_gb:.1f} GB more)"
        )


def free_gb(path: str | Path = HOME) -> float:
    return shutil.disk_usage(str(path)).free / GB


def require_free(what: str, needed_gb: float = MIN_FREE_GB, path: str | Path = HOME,
                 _free: float | None = None) -> float:
    """Raise DiskSpaceError unless `needed_gb` (never below the 5 GB floor) is free. Returns free GB."""
    need = max(needed_gb, MIN_FREE_GB)
    have = free_gb(path) if _free is None else _free
    if have < need:
        raise DiskSpaceError(have, need, what)
    return have
