"""Fidelity of runs whose design contains an estimated macro.

A design can instantiate a macro whose LEF/Liberty come from our own cost model (design.json: "macro" with
"fidelity": "estimate"), e.g. the CIM macro. The flow's reports then mix real tool analysis with estimated macro
numbers (power, timing through the macro, area), so every metric of such a run is capped at `estimate`, the weakest
input. Applied when a run is written and again whenever one is read (finished manifests are never edited).
"""

from __future__ import annotations

import json
from pathlib import Path

from backend.model.metric import Fidelity
from backend.store.run import Manifest


def estimated_macro(design: str, designs_dir: Path) -> str | None:
    f = designs_dir / design / "design.json"
    if not f.is_file():
        return None
    macro = json.loads(f.read_text()).get("macro")
    return macro["name"] if macro and macro.get("fidelity") == "estimate" else None


def cap_manifest(m: Manifest, designs_dir: Path) -> Manifest:
    name = estimated_macro(m.design, designs_dir)
    if name is None:
        return m
    out = m.model_copy(deep=True)
    for st in out.stages:
        st.metrics = [x if x.fidelity is Fidelity.ESTIMATE else
                      x.derive(x.name, x.value, x.unit, f"{x.source}; includes estimated macro {name}",
                               Fidelity.ESTIMATE)
                      for x in st.metrics]
    return out


def designs_dir_for(run_folder: Path) -> Path:
    for p in run_folder.parents:
        if (p / "designs").is_dir():
            return p / "designs"
    return run_folder / "designs"  # none found: no design can be matched, so nothing is capped
