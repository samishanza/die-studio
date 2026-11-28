"""Compare two finished runs' manifests metric by metric: used to show that two venues (or a runtime knob) give the
same results. Wall times, commands and runtime details are expected to differ and are reported separately.

  python -m backend.flow.compare_runs runs/a/manifest.json runs/b/manifest.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from backend.store.run import Manifest

# Metrics that measure the run, not the design: they may differ between identical layouts.
RUNTIME_METRICS = ("runtime", "elapsed", "cpu_time", "peak_memory", "mem", "wall")


def metric_table(m: Manifest) -> dict[tuple[str, str], float]:
    return {(s.name, x.name): float(x.value) for s in m.stages for x in s.metrics
            if not any(r in x.name.lower() for r in RUNTIME_METRICS)}


def compare(a: Manifest, b: Manifest, rel_tol: float = 0.0) -> dict:
    ta, tb = metric_table(a), metric_table(b)
    shared = sorted(set(ta) & set(tb))
    diff = [{"stage": k[0], "metric": k[1], "a": ta[k], "b": tb[k]} for k in shared
            if abs(ta[k] - tb[k]) > rel_tol * max(abs(ta[k]), abs(tb[k]), 1e-30)]
    return {
        "design_hash_equal": a.design_hash == b.design_hash,
        "image_equal": a.image == b.image,
        "tool_versions": {"a": a.tool_versions, "b": b.tool_versions},
        "refusal": {"a": a.refusal.code if a.refusal else None, "b": b.refusal.code if b.refusal else None},
        "stages": {"a": [s.name for s in a.stages], "b": [s.name for s in b.stages]},
        "shared_metrics": len(shared),
        "only_a": sorted(f"{s}/{n}" for s, n in set(ta) - set(tb)),
        "only_b": sorted(f"{s}/{n}" for s, n in set(tb) - set(ta)),
        "different": diff,
        "wall_s": {"a": {s.name: s.wall_s for s in a.stages}, "b": {s.name: s.wall_s for s in b.stages}},
    }


def load(path: Path) -> Manifest:
    return Manifest.model_validate_json(Path(path).read_text())


if __name__ == "__main__":
    r = compare(load(Path(sys.argv[1])), load(Path(sys.argv[2])))
    print(json.dumps({k: v for k, v in r.items() if k != "wall_s"}, indent=1))
