"""Strap-removal set for chip-tdl (user-approved 2026-11-29): remove s whole VDD met4 strap segments (between two
met5 crossings) from a finished run, with placement and routing fixed, and re-run power analysis, the power-grid
export, GDS and DRC.

  python -m backend.flow.strap_cut plan     # writes runs/farmshare/strap-cut/plan.json (seeded segment choices)
  python -m backend.flow.strap_cut submit   # one Slurm array task per planned run (FarmShare)
  python -m backend.flow.strap_cut one --plan <plan.json> --index N --executor apptainer   # inside a task

Every run is a new run folder with its own manifest. The base run's `orfs/` is copied in, then the stages below run
on the copy; the base is never touched. Outcomes are `label_only` (DRC is run; LVS is not, because placement and
routing are unchanged).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[2]
OUT = REPO / "runs" / "farmshare" / "strap-cut"
BASES = {  # chip-tdl's request: (i) v1 macro-dose dr_k0_p0, (ii) ws4x4 GitHub run 46005759850
    "dr_k0_p0": "runs/farmshare/macro-dose/20261129T051417Z-dr_k0_p0-sky130",
    "ws4x4": "runs/github/46005759850/20261127T132719Z-ws4x4-sky130",
}
DOSES = (0, 1, 2, 4)
REPS = 3
REFLOW = [("dr_k0_p0", 4, 0), ("ws4x4", 4, 0), ("ws4x4", 2, 0)]  # re-flow check: same cuts as POST_PDN_TCL


def seed_of(s: int, r: int) -> int:
    return 100 * s + r


def def_path(base: str) -> Path:
    return REPO / BASES[base] / f"orfs/results/sky130hd/{base}/base/6_final.def"


def vdd_straps(def_file: Path) -> tuple[list[tuple[int, int, int]], list[int]]:
    """VDD met4 stripes (x, y0, y1) and VDD met5 stripe y's, in DEF units."""
    text = def_file.read_text()
    block = text[text.index("SPECIALNETS"):text.index("END SPECIALNETS")]
    vdd = block[block.index("- VDD"):]
    vdd = vdd[:vdd.index(";")]
    m4, m5 = [], []
    for lay, x0, y0, x1, y1 in re.findall(r"(met[45]) \d+ \+ SHAPE STRIPE \( (\d+) (\d+) \) \( (\d+|\*) (\d+|\*) \)", vdd):
        x0, y0 = int(x0), int(y0)
        x1 = x0 if x1 == "*" else int(x1)
        y1 = y0 if y1 == "*" else int(y1)
        if lay == "met4" and x0 == x1:
            m4.append((x0, min(y0, y1), max(y0, y1)))
        elif lay == "met5" and y0 == y1:
            m5.append(y0)
    return sorted(set(m4)), sorted(set(m5))


def segments(def_file: Path) -> list[tuple[int, int, int]]:
    """Every whole met4 segment strictly inside its strap: (x, y_lo, y_hi) between consecutive met5 crossings."""
    m4, m5 = vdd_straps(def_file)
    out = []
    for x, a, b in m4:
        ys = [y for y in m5 if a < y < b]
        out += [(x, ys[i], ys[i + 1]) for i in range(len(ys) - 1)]
    return out


def plan() -> dict:
    runs = []
    for base, base_run in BASES.items():
        segs = segments(def_path(base))
        for s in DOSES:
            for r in range(REPS):
                seed = seed_of(s, r)
                pick = np.random.default_rng(seed).choice(len(segs), size=s, replace=False) if s else []
                runs.append({"key": f"{base}_s{s}_r{r}", "base": base, "base_run": base_run, "dose": s, "rep": r,
                             "seed": seed, "segments": [list(map(int, segs[i])) for i in sorted(pick)],
                             "candidates": len(segs)})
    reflow = [{"key": f"{b}_s{s}_r{r}_reflow", "of": f"{b}_s{s}_r{r}"} for b, s, r in REFLOW]
    return {"rule": "uniform seeded choice (numpy default_rng(100*s + r)) of whole interior VDD met4 segments",
            "runs": runs, "reflow": reflow}


def one(plan_file: Path, index: int, executor_name: str) -> int:
    """Run one planned item inside a Slurm task."""
    from backend.flow.collect import parser_for
    from backend.flow.executor import ApptainerExecutor
    from backend.flow.stages import Stage, orfs_command, run_stage
    from backend.store.run import Run

    it = json.loads(plan_file.read_text())["runs"][index]
    base = REPO / it["base_run"]
    if not base.is_dir():  # on FarmShare the base runs sit directly under runs/
        base = REPO / "runs" / Path(it["base_run"]).name
    bm = json.loads((base / "manifest.json").read_text())
    ex = ApptainerExecutor(REPO, Path(os.environ["DIE_SIF"])) if executor_name == "apptainer" else None
    # The run keeps the base design's name: ORFS writes under that nickname and the parsers look for it. The cut
    # is recorded in parameters.strap_cut and in the batch record.
    run = Run.create(REPO / "runs", it["base"], "sky130", library=bm.get("library"),
                     design_hash=bm.get("design_hash"), executor=executor_name, image=getattr(ex, "image", None),
                     parameters={"clock_period_ns": bm["parameters"].get("clock_period_ns"),
                                 "skipped_stages": "lvs (placement and routing unchanged)",
                                 "settings": bm["parameters"].get("settings"),
                                 "strap_cut": {"key": it["key"], "base_run": bm["run_id"], "dose": it["dose"],
                                               "seed": it["seed"], "segments_dbu": it["segments"],
                                               "layer": "met4", "net": "VDD"}})
    shutil.copytree(base / "orfs", run.folder / "orfs", symlinks=True)
    res = run.folder / f"orfs/reports/sky130hd/{it['base']}/base"
    for stale in ("die_extract", "die_pg", "6_drc.lyrdb", "6_drc_count.rpt"):
        p = res / stale
        if p.is_dir():
            shutil.rmtree(p)
        elif p.exists():
            p.unlink()
    for stale in (f"orfs/results/sky130hd/{it['base']}/base/6_final.gds",
                  f"orfs/results/sky130hd/{it['base']}/base/6_1_merged.gds"):
        (run.folder / stale).unlink(missing_ok=True)
    cuts = run.folder / "cuts.txt"
    cuts.write_text("".join(f"{x} {a} {b}\n" for x, a, b in it["segments"]))
    cfg = f"/work/designs/{it['base']}/config.mk"
    work = f"/work/{(run.folder / 'orfs').relative_to(REPO).as_posix()}"
    over = {"DIE_STRAP_CUTS_FILE": f"/work/{cuts.relative_to(REPO).as_posix()}"}
    stages = [Stage("strap_cut", "run", needs_gb=2.0, timeout_s=1800, script="strap_cut.tcl"),
              Stage("extract", "run", needs_gb=2.0, timeout_s=1800, script="extract.tcl"),
              Stage("pg_export", "run", needs_gb=2.0, timeout_s=1800, script="pg_export.tcl"),
              Stage("gds", "do-gds", needs_gb=2.0, timeout_s=1800),
              Stage("drc", "drc", needs_gb=2.0, timeout_s=3600)]
    for st in stages:
        rec = run_stage(run, st, orfs_command(st, cfg, work, overrides=over), ex, REPO, parser_for(st.name))
        print(f"{st.name:10} {rec.status:8} {rec.wall_s or 0:8.1f} s  {rec.log or rec.note}", flush=True)
        if rec.status != "ok":
            break
    run.finish(None)
    ok = all(s.status == "ok" for s in run.manifest.stages) and len(run.manifest.stages) == len(stages)
    result = {"key": it["key"], "run_id": run.manifest.run_id,
              "outcome": {"kind": "label_only" if ok else "refused", "code": None if ok else "stage_failed",
                          "detail": "" if ok else run.manifest.stages[-1].name}}
    (OUT / "batch").mkdir(parents=True, exist_ok=True)
    (OUT / "batch" / f"{it['key']}.json").write_text(json.dumps(result))
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m backend.flow.strap_cut")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("plan")
    o = sub.add_parser("one")
    o.add_argument("--plan", type=Path, required=True)
    o.add_argument("--index", type=int, required=True)
    o.add_argument("--executor", default="apptainer")
    a = p.parse_args(argv)
    if a.cmd == "plan":
        OUT.mkdir(parents=True, exist_ok=True)
        pl = plan()
        (OUT / "plan.json").write_text(json.dumps(pl, indent=1))
        for r in pl["runs"]:
            print(r["key"], r["seed"], r["segments"], f"of {r['candidates']}")
        return 0
    return one(a.plan, a.index, a.executor)


if __name__ == "__main__":
    sys.exit(main())
