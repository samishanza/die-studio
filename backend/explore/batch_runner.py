"""Run a batch of flow evaluations one after another on one runner (one image pull for the whole batch).

Input (env BATCH): JSON list of {"key": str, "design": "designs/<name>", "set": {KNOB: value}}. Every item is checked
against the knob allowlist and the designs folder before anything runs. Output: runs/batch-<tag>.json mapping each
key to its run folder (or the reason it did not run). A failed evaluation never stops the batch.
"""

from __future__ import annotations

import json
import os
import re
import shutil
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


def prune(folder: str) -> None:
    """Delete a finished run's intermediate files, which the workflow does not upload (same patterns as batch.yml).

    Without this, five ws4x4 runs left the runner just under the flow's free-disk floor and the sixth was refused.
    On a GitHub runner the flow container writes these files as root, so they are removed through the flow image
    (already pulled). Pruning only saves space: a failure is logged and never stops the batch.
    """
    orfs = (REPO / "runs" / folder / "orfs").resolve()
    if orfs.parent.parent != (REPO / "runs").resolve() or not orfs.is_dir():
        return
    try:
        shutil.rmtree(orfs / "objects")
        for f in [*orfs.glob("results/**/[1-5]_*.odb"), *orfs.glob("results/**/6_1_*")]:
            f.unlink(missing_ok=True)
        return
    except FileNotFoundError:
        return
    except PermissionError:
        pass
    image = os.environ.get("IMAGE")
    if not image:
        print(f"prune {folder}: permission denied and no flow image to delete with; left in place", flush=True)
        return
    script = "rm -rf /w/objects; find /w/results \\( -name '[1-5]_*.odb' -o -name '6_1_*' \\) -delete"
    p = subprocess.run(["docker", "run", "--rm", "-v", f"{orfs}:/w", "--entrypoint", "sh", image, "-c", script],
                       text=True, capture_output=True, check=False)
    if p.returncode:
        print(f"prune {folder}: docker delete failed ({p.stderr.strip()[-200:]}); left in place", flush=True)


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
        folder = Path(m.group(1)).name if m else None  # `die run` prints its folder before the first stage
        results[it["key"]] = {"run_id": folder, "exit": p.returncode, "set": it["set"], "design": it["design"]}
        if folder is None:  # refused before starting: keep the reason (e.g. the free-disk guard)
            results[it["key"]]["reason"] = (p.stdout + p.stderr).strip()[-300:]
        else:
            prune(folder)
        (REPO / "runs" / f"batch-{tag}.json").write_text(json.dumps(results, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
