"""Run a batch of flow evaluations one after another on one runner (one image pull for the whole batch).

Input (env BATCH): JSON list of {"key": str, "design": "designs/<name>", "set": {KNOB: value}}. Every item is checked
against the knob allowlist and the designs folder before anything runs. Output: runs/batch-<tag>.json mapping each
key to its run folder (or the reason it did not run). A failed evaluation never stops the batch.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

from backend.flow.knobs import validate

REPO = Path(__file__).resolve().parents[2]


def check_items(items: list) -> list[dict]:
    out = []
    for it in items:
        key = str(it["key"])
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", key):
            raise ValueError(f"bad key {key!r}")
        design = (REPO / it["design"]).resolve()
        if design.parent != REPO / "designs" or not (design / "design.json").is_file():
            raise ValueError(f"not a design folder: {it['design']}")
        out.append({"key": key, "design": design.relative_to(REPO).as_posix(), "set": validate(it.get("set", {}))})
    return out


def main() -> int:
    items = check_items(json.loads(os.environ["BATCH"]))
    tag = os.environ.get("TAG", "batch")
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", tag):
        sys.exit("bad tag")
    until = os.environ.get("UNTIL", "extract")
    results = {}
    for it in items:
        cmd = ["die", "run", it["design"], "--executor", "docker", "--until", until, "--skip", "sim"]
        for k, v in it["set"].items():
            cmd += ["--set", f"{k}={v}"]
        print(f"== {it['key']}: {' '.join(cmd)}", flush=True)
        p = subprocess.run(cmd, cwd=REPO, text=True, capture_output=True, check=False)  # a failure is recorded
        print(p.stdout[-3000:], p.stderr[-2000:], flush=True)
        m = re.search(r"run folder: (\S+)", p.stdout)
        folder = Path(m.group(1)).name if m else None
        if folder is None:  # a failed stage still leaves a folder; find the newest one for this design
            cands = sorted((REPO / "runs").glob(f"*-{Path(it['design']).name}-*"))
            folder = cands[-1].name if cands else None
        results[it["key"]] = {"run_id": folder, "exit": p.returncode, "set": it["set"], "design": it["design"]}
        (REPO / "runs" / f"batch-{tag}.json").write_text(json.dumps(results, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
