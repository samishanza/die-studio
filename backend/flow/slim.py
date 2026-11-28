"""Slim run records: the part of a finished run that is kept indefinitely and copied back from the compute venue.

Full run folders (every intermediate ODB) stay on the venue's scratch disk and are pruned. A slim record is:
`manifest.json`, `logs/`, the ORFS reports and logs, gzipped final DEF/Verilog/SPEF and `3_place.def`, and
`slim/features.npz` with the Phase 3 maps (tool feature maps at 3_place, global-route label grids after 5_1_grt),
computed where the run happened. Every array in it is a tool output re-gridded without change; nothing is predicted.
"""

from __future__ import annotations

import gzip
import shutil
from pathlib import Path

import numpy as np

from backend.parsers.extract import parse_heatmap

GZIP = ("6_final.def", "6_final.v", "6_final.spef")


def _base(run_folder: Path, kind: str) -> Path | None:
    hits = sorted((run_folder / "orfs" / kind).glob("*/*/base"))
    return hits[0] if len(hits) == 1 else None


def heatmap_grid(csv: Path) -> tuple[np.ndarray, np.ndarray]:
    """A dumped heatmap as a dense (ny, nx) grid (NaN where the dump has no bin) and its bin edges x0, y0, size."""
    hm = parse_heatmap(csv)
    if not hm.bins:
        return np.zeros((0, 0)), np.zeros(3)
    xs = sorted({b[0] for b in hm.bins})
    ys = sorted({b[1] for b in hm.bins})
    size = hm.bins[0][2] - hm.bins[0][0]
    grid = np.full((len(ys), len(xs)), np.nan)
    ix = {x: i for i, x in enumerate(xs)}
    iy = {y: j for j, y in enumerate(ys)}
    for x0, y0, _, _, v in hm.bins:
        grid[iy[y0], ix[x0]] = v
    return grid, np.array([xs[0], ys[0], size], float)


def features(run_folder: Path) -> dict[str, np.ndarray]:
    """Every Phase 3 map the run wrote, keyed `<source>/<map>` with a matching `<source>/<map>.origin` array."""
    rep = _base(run_folder, "reports")
    out: dict[str, np.ndarray] = {}
    if rep is None:
        return out
    for sub, prefix in (("die_place_def", "place"), ("die_gr_label", "grt"), ("die_extract", "final")):
        for csv in sorted((rep / sub).glob("*.csv")):
            grid, origin = heatmap_grid(csv)
            if grid.size:
                key = f"{prefix}/{csv.stem}"
                out[key], out[f"{key}.origin"] = grid, origin
    return out


def make_slim(run_folder: Path) -> list[str]:
    """Write the slim parts of a finished run (gzipped results, features.npz) inside the run folder; returns what
    was written. Missing inputs are skipped, not invented."""
    slim = run_folder / "slim"
    slim.mkdir(exist_ok=True)
    wrote = []
    res = _base(run_folder, "results")
    rep = _base(run_folder, "reports")
    srcs = [res / n for n in GZIP] if res else []
    if rep is not None:
        srcs.append(rep / "die_place_def" / "3_place.def")
    for src in srcs:
        if src.is_file():
            with src.open("rb") as f, gzip.open(slim / f"{src.name}.gz", "wb", compresslevel=6) as g:
                shutil.copyfileobj(f, g)
            wrote.append(f"slim/{src.name}.gz")
    feats = features(run_folder)
    if feats:
        np.savez_compressed(slim / "features.npz", **feats)
        wrote.append("slim/features.npz")
    return wrote


# rsync filter for copying slim records back: everything except bulky tool files, which the gzipped copies replace.
SLIM_EXCLUDES = ("orfs/objects/", "orfs/results/", "die_place_def/3_place.def")
