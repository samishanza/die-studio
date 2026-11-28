"""Phase 1 pilot report (pre-registration sections 2 and 4): refusal table, the 20-50% check, the reference point
rule and the run-time numbers the cost model needs. Every number is read from the study file (tool outputs).

  python -m backend.explore.pilot_report explore/studies/accv2-pilot-s0.json
"""

from __future__ import annotations

import json
import math
import sys
from collections import Counter
from pathlib import Path

import numpy as np

from backend.explore.spaces import SPACES
from backend.explore.study import Study


def round_up_2sf(x: float) -> float:
    """Round up to two significant figures (section 4)."""
    if x <= 0:
        raise ValueError("objective values are positive")
    e = math.floor(math.log10(x)) - 1
    return math.ceil(round(x / 10 ** e, 9)) * 10 ** e


def report(st: Study) -> dict:
    sp = SPACES[st.space]
    ev = st.counted
    refused = [e for e in ev if not e.admitted]
    adm = [e for e in ev if e.admitted and e.objectives]
    frac = len(refused) / len(ev) if ev else float("nan")
    worst = {k: max(e.objectives[k] for e in adm) for k in sp.objectives} if adm else {}
    ref = {k: float(f"{round_up_2sf(1.1 * v):.6g}") for k, v in worst.items()}
    by_size: dict[int, list[float]] = {}
    for e in ev:
        if e.flow_seconds:
            by_size.setdefault(int(e.settings["ARRAY"]), []).append(e.flow_seconds / 60)
    return {
        "evaluated": len(ev), "admitted": len(adm), "refused": len(refused),
        "refused_fraction": round(frac, 3), "pass_20_50": bool(0.2 <= frac <= 0.5),
        "refusals_by_code": dict(Counter(e.refusal for e in refused).most_common()),
        "infrastructure_failures": [e.key for e in st.evaluations if not e.counts],
        "worst_admitted": worst, "reference_point": ref,
        "flow_minutes_by_array": {n: {"n": len(v), "median": round(float(np.median(v)), 1),
                                      "max": round(max(v), 1)} for n, v in sorted(by_size.items())},
        "cpu_minutes_rounds": [r.get("cpu_minutes") for r in st.rounds],
    }


if __name__ == "__main__":
    print(json.dumps(report(Study.load(Path(sys.argv[1]))), indent=1))
