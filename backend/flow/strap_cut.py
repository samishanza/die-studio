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

from backend.flow.pg_sources import pg_sources, pg_sources_file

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


OUT2 = REPO / "runs" / "farmshare" / "strap-cut-v2"
VARIANTS = ("segment", "whole")


def plan2(first: dict) -> dict:
    """The 2026-11-29 request: the same 24 jobs (bases, chosen segments, placement and routing) in two variants:
    (i) `segment`, one met4 segment between two met5 crossings removed (a re-run of the first set), and (ii) `whole`,
    the entire met4 strap that holds each chosen segment removed die-wide (once per strap)."""
    runs = []
    for v in VARIANTS:
        for it in first["runs"]:
            segs = it["segments"]
            if v == "whole":
                xs = sorted({x for x, _, _ in segs})
                segs = [next(sg for sg in it["segments"] if sg[0] == x) for x in xs]
            runs.append({**it, "key": f"{it['key']}_{v}", "of": it["key"], "variant": v, "segments": segs,
                         "straps_removed": len({x for x, _, _ in segs}) if v == "whole" else None})
    return {"rule": first["rule"] + "; variant segment = that segment only, variant whole = the whole strap holding "
            "it (die-wide), once per strap", "runs": runs}


OUT3 = REPO / "runs" / "farmshare" / "strap-cut-v2-bumps"
BUMPS = {b: f"backend/flow/bumps/{b}_vdd_280.csv" for b in BASES}
MIN_BUMPS = 4  # user rule 2026-11-29: fewer bump sites than this -> limited_sources (the pitch is never changed)


def plan_ir(v2_batch: Path) -> dict:
    """2026-11-29 request: re-run only PSM's IR analysis on each finished strap-cut v2 run, with VDD bumps on the v2
    macro-dose rule (280 um pitch from 140 um, 20 um edge, kept inside each die). The layout is the parent run's, as
    is; only pg_export runs. The parent keeps its own export (met5 pins as sources)."""
    first = json.loads((OUT2 / "plan.json").read_text())
    runs = []
    for it in first["runs"]:
        rec = v2_batch / f"{it['key']}.json"
        if not rec.exists():
            continue
        b = json.loads(rec.read_text())
        if b["outcome"]["kind"] != "label_only":
            continue
        runs.append({**it, "key": f"{it['key']}_bump", "of_run": b["run_id"], "vsrc": BUMPS[it["base"]]})
    return {"rule": first["rule"] + "; IR only, with bumps " + json.dumps(BUMPS), "runs": runs}


def one_ir(plan_file: Path, index: int, executor_name: str) -> int:
    """Copy the parent strap-cut run's results into a new run and run pg_export with -vsrc. Never edits the parent."""
    from backend.flow.collect import parser_for
    from backend.flow.executor import ApptainerExecutor
    from backend.flow.stages import Stage, orfs_command, run_stage
    from backend.store.run import Run

    it = json.loads(plan_file.read_text())["runs"][index]
    out = plan_file.resolve().parent
    parent = REPO / "runs" / it["of_run"]
    pm = json.loads((parent / "manifest.json").read_text())
    ex = ApptainerExecutor(REPO, Path(os.environ["DIE_SIF"])) if executor_name == "apptainer" else None
    src = pg_sources_file(REPO / it["vsrc"])
    src["limited_sources"] = src["sites"] < MIN_BUMPS
    run = Run.create(REPO / "runs", it["base"], "sky130", library=pm.get("library"), design_hash=pm.get("design_hash"),
                     executor=executor_name, image=getattr(ex, "image", None),
                     parameters={**pm["parameters"], "ir_only_of": pm["run_id"],
                                 "skipped_stages": "everything but pg_export (layout is the parent run's)",
                                 "pg_sources": src,
                                 "limited_sources": src["sites"] < MIN_BUMPS})
    shutil.copytree(parent / "orfs", run.folder / "orfs", symlinks=True)
    rep = run.folder / f"orfs/reports/sky130hd/{it['base']}/base/die_pg"
    if rep.exists():
        shutil.rmtree(rep)  # the parent's export stays in the parent run
    cfg = f"/work/designs/{it['base']}/config.mk"
    work = f"/work/{(run.folder / 'orfs').relative_to(REPO).as_posix()}"
    over = {"DIE_VSRC_FILE": f"/work/{it['vsrc']}", "PG_SOURCE_TYPES": "BUMPS"}
    st = Stage("pg_export", "run", needs_gb=2.0, timeout_s=1800, script="pg_export.tcl")
    rec = run_stage(run, st, orfs_command(st, cfg, work, overrides=over), ex, REPO, parser_for(st.name))
    print(f"{st.name:10} {rec.status:8} {rec.wall_s or 0:8.1f} s  {rec.log or rec.note}", flush=True)
    run.finish(None)
    ok = rec.status == "ok"
    result = {"key": it["key"], "run_id": run.manifest.run_id, "of_run": it["of_run"],
              "outcome": {"kind": "label_only" if ok else "refused", "code": None if ok else "stage_failed",
                          "detail": "" if ok else "pg_export"}}
    (out / "batch").mkdir(parents=True, exist_ok=True)
    (out / "batch" / f"{it['key']}.json").write_text(json.dumps(result))
    return 0 if ok else 1


def verify_cut(folder: Path, design: str, segs: list, whole: bool = False) -> dict:
    """After every stage: the final DEF still lacks each removed segment, and the GDS and the DRC report are newer
    than that DEF (so DRC checked the cut layout)."""
    res = folder / f"orfs/results/sky130hd/{design}/base"
    rep = folder / f"orfs/reports/sky130hd/{design}/base"
    d = res / "6_final.def"
    if not d.exists():
        return {"ok": False, "why": "no 6_final.def"}
    m4, _ = vdd_straps(d)
    if whole:  # no met4 VDD stripe may remain at that x
        still = [s for s in segs if any(x == s[0] for x, _, _ in m4)]
    else:
        still = [s for s in segs if any(x == s[0] and a < s[1] and b > s[2] for x, a, b in m4)]
    t = {p: (res / p).stat().st_mtime for p in ("6_final.def", "6_final.gds") if (res / p).exists()}
    lyr = rep / "6_drc.lyrdb"
    order = "6_final.gds" in t and t["6_final.gds"] >= t["6_final.def"] and lyr.exists() \
        and lyr.stat().st_mtime >= t["6_final.gds"]
    return {"ok": not still and order, "segments_still_present": still, "gds_and_drc_after_def": order}


def one(plan_file: Path, index: int, executor_name: str) -> int:
    """Run one planned item inside a Slurm task."""
    from backend.flow.collect import parser_for
    from backend.flow.executor import ApptainerExecutor
    from backend.flow.stages import Stage, orfs_command, run_stage
    from backend.store.run import Run

    it = json.loads(plan_file.read_text())["runs"][index]
    out = plan_file.resolve().parent
    whole = it.get("variant") == "whole"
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
                                               "variant": it.get("variant", "segment"),
                                               "layer": "met4", "net": "VDD"},
                                 "pg_sources": pg_sources(REPO / "designs" / it["base"] / "config.mk")})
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
    cuts.write_text("".join(f"{x} {a} {b}{' whole' if whole else ''}\n" for x, a, b in it["segments"]))
    cfg = f"/work/designs/{it['base']}/config.mk"
    work = f"/work/{(run.folder / 'orfs').relative_to(REPO).as_posix()}"
    over = {"DIE_STRAP_CUTS_FILE": f"/work/{cuts.relative_to(REPO).as_posix()}"}
    stages = [Stage("strap_cut", "run", needs_gb=2.0, timeout_s=1800, script="strap_cut.tcl"),
              Stage("extract", "run", needs_gb=2.0, timeout_s=1800, script="extract.tcl"),
              Stage("pg_export", "run", needs_gb=2.0, timeout_s=1800, script="pg_export.tcl"),
              Stage("gds", "do-gds", needs_gb=2.0, timeout_s=1800),
              Stage("drc", "drc", needs_gb=2.0, timeout_s=3600)]
    # make must never rebuild the finished layout: without this, `make drc` once re-ran ORFS's final report and
    # rewrote 6_final.odb/def from the uncut 6_1_fill.odb after the cut (probe run 20261129T121256Z, invalid).
    base_dir = f"{work}/{{}}/sky130hd/{it['base']}/base"
    hold = ["-o", base_dir.format("logs") + "/6_report.log"]
    hold_drc = hold + ["-o", base_dir.format("results") + "/6_final.def",
                       "-o", base_dir.format("results") + "/6_1_merged.gds",
                       "-o", base_dir.format("results") + "/6_final.gds"]
    for st in stages:
        cmd = orfs_command(st, cfg, work, overrides=over)
        if st.name in ("gds", "drc"):
            cmd = cmd[:1] + (hold if st.name == "gds" else hold_drc) + cmd[1:]
        rec = run_stage(run, st, cmd, ex, REPO, parser_for(st.name))
        print(f"{st.name:10} {rec.status:8} {rec.wall_s or 0:8.1f} s  {rec.log or rec.note}", flush=True)
        if rec.status != "ok":
            break
    check = verify_cut(run.folder, it["base"], it["segments"], whole)
    print("verify", check, flush=True)
    run.finish(None)
    ok = all(s.status == "ok" for s in run.manifest.stages) and len(run.manifest.stages) == len(stages)
    ok = ok and check["ok"]
    result = {"key": it["key"], "run_id": run.manifest.run_id, "verify": check,
              "outcome": {"kind": "label_only" if ok else "refused", "code": None if ok else "stage_failed",
                          "detail": "" if ok else (run.manifest.stages[-1].name if check["ok"] else "verify")}}
    (out / "batch").mkdir(parents=True, exist_ok=True)
    (out / "batch" / f"{it['key']}.json").write_text(json.dumps(result))
    return 0 if ok else 1


FETCH = ["manifest.json", "cuts.txt", "logs", "orfs/results/*/*/base/6_final.def",
         "orfs/results/*/*/base/6_final.spef", "orfs/reports/*/*/base/die_extract",
         "orfs/reports/*/*/base/die_pg", "orfs/reports/*/*/base/6_drc*", "orfs/logs/*/*/base/die_*.log",
         "orfs/logs/*/*/base/6_drc.log"]
CHIP_TDL = Path.home() / "chip-tdl"


def _fetch(v, run_id: str, out: Path = OUT) -> Path:
    """Copy only the files chip-tdl needs (tar over ssh; this Mac's openrsync lacks rsync's filter rules)."""
    import subprocess

    dest = out / run_id
    dest.mkdir(parents=True, exist_ok=True)
    remote = f"cd {v.remote_root()}/repo/runs/{run_id} && tar czf - $(ls -d {' '.join(FETCH)} 2>/dev/null)"
    ssh = subprocess.Popen(["ssh", "-o", "BatchMode=yes", v.host, remote], stdout=subprocess.PIPE)
    subprocess.run(["tar", "xzf", "-", "-C", str(dest)], stdin=ssh.stdout, check=True)
    if ssh.wait():
        raise RuntimeError(f"fetch {run_id} failed")
    return dest


def collect(out: Path = OUT) -> int:
    """Fetch every finished strap-cut run (and re-flow) and write index.json. Numbers come from tool outputs and
    exact solves of PSM's own exported network; b1 from chip-tdl's rule, called read-only."""
    import gzip
    import subprocess

    from backend.flow.slurm import FETCH_MIN_FREE_GB, Venue
    from backend.parsers import pg_spice as P
    from backend.store.diskguard import require_free

    require_free("copy strap-cut records back from FarmShare", needed_gb=FETCH_MIN_FREE_GB, path=REPO)
    v = Venue()
    pl = json.loads((out / "plan.json").read_text())
    v.rsync([f"{v.host}:{v.remote_root()}/repo/{out.relative_to(REPO).as_posix()}/batch/"], str(out / "batch") + "/")
    rows = []
    for it in pl["runs"] + pl.get("reflow_done", []):
        rec = out / "batch" / f"{it['key']}.json"
        if not rec.exists():
            rows.append({"key": it["key"], "status": "missing"})
            continue
        b = json.loads(rec.read_text())
        d = _fetch(v, b["run_id"], out)
        design = it.get("base") or it["key"].split("_s")[0]
        res = d / f"orfs/results/sky130hd/{design}/base"
        rep = d / f"orfs/reports/sky130hd/{design}/base"
        log = (d / "logs").glob("*strap_cut*.log")
        cutlog = next(iter(sorted(log)), None)
        cuttext = cutlog.read_text() if cutlog else ""
        row = {**{k: it[k] for k in ("key", "of", "variant", "straps_removed", "base", "base_run", "dose", "rep",
                                     "seed") if k in it},
               "run_id": b["run_id"], "outcome": b["outcome"],
               "segments_removed": [{"layer": "met4", "net": "VDD", "x_um": x / 1000, "y0_um": a / 1000,
                                     "y1_um": c / 1000} for x, a, c in it.get("segments", [])],
               "removed_boxes": re.findall(r"die-cut remove (\S+) (\d+) (\d+) (\d+) (\d+)", cuttext),
               "check_power_grid": "connected" if "die-cut connected OK" in cuttext else
               ("not run" if not cuttext else "FAIL")}
        drc = rep / "6_drc_count.rpt"
        row["drc_violations"] = int(drc.read_text().split()[0]) if drc.exists() else None
        row["drc_legal"] = row["drc_violations"] == 0 if drc.exists() else None
        if (res / "6_final.def").exists():
            proc = subprocess.run([str(CHIP_TDL / ".venv/bin/python"), "-m", "chiptdl.beta1", "--def",
                                  str(res / "6_final.def"), "--holes"], cwd=CHIP_TDL, capture_output=True, text=True,
                                 check=False)
            try:
                bb = json.loads(proc.stdout)
                row["b1"] = {k: bb[k] for k in ("rule", "b1", "b0", "b1_skel", "filled", "planar_gap", "lift_failed")}
                row["holes"] = bb.get("holes")
            except (json.JSONDecodeError, KeyError):
                row["b1"] = {"error": proc.stderr[-400:]}
        sp = rep / "die_pg/BUMPS/pg_VDD.sp"
        if sp.exists():
            n = P.read(sp)
            volts, cur = P.solve(n)
            k = P.kcl(n, volts, cur)
            import scipy.sparse as ssp
            from scipy.sparse.csgraph import connected_components
            m = len(n.names)
            g = ssp.coo_matrix((np.ones(len(n.r_u)), (n.r_u, n.r_v)), shape=(m, m))
            ncomp, lab = connected_components(g, directed=False)
            src_comp = set(lab[n.src_node])
            pgl = (d / f"orfs/logs/sky130hd/{design}/base/die_pg_export.log")
            psm = re.search(r"die-pg BUMPS begin.*?Worstcase IR drop:\s*([\d.e+-]+)", pgl.read_text(), re.DOTALL) \
                if pgl.exists() else None
            exact = float(n.src_volts.max() - volts.min())
            row["grid"] = {"nodes": m, "components": ncomp,
                           "nodes_not_reaching_a_source": int(np.sum(~np.isin(lab, list(src_comp)))),
                           "sources": len(n.src_node)}
            row["ir"] = {"psm_worst_drop_v": float(psm.group(1)) if psm else None, "exact_worst_drop_v": exact,
                         "exact_over_psm": exact / float(psm.group(1)) if psm else None, **k}
            with open(sp, "rb") as f, gzip.open(d / "pg_VDD.sp.gz", "wb") as g2:
                shutil.copyfileobj(f, g2)
        row["files"] = {"dir": str(d.relative_to(REPO)), "def": str((res / "6_final.def").relative_to(REPO)),
                        "pg_spice": str((rep / "die_pg/BUMPS/pg_VDD.sp").relative_to(REPO)),
                        "inst_voltage": str((rep / "die_pg/BUMPS/inst_voltage.csv").relative_to(REPO)),
                        "branch_current": str((rep / "die_pg/BUMPS/branch_current.csv").relative_to(REPO)),
                        "instance_power": str((rep / "die_extract/instance_power.txt").relative_to(REPO)),
                        "ir_heatmap": str((rep / "die_extract/heatmap_IRDrop.csv").relative_to(REPO))}
        rows.append(row)
        print(row["key"], row.get("outcome", {}).get("kind"), "drc", row.get("drc_violations"),
              row.get("check_power_grid"), "b1", row.get("b1", {}).get("b1"),
              "worst", row.get("ir", {}).get("psm_worst_drop_v"), flush=True)
    (out / "index.json").write_text(json.dumps({"plan_rule": pl["rule"], "runs": rows}, indent=1))
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m backend.flow.strap_cut")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("plan")
    o = sub.add_parser("one")
    o.add_argument("--plan", type=Path, required=True)
    o.add_argument("--index", type=int, required=True)
    o.add_argument("--executor", default="apptainer")
    o.add_argument("--ir-only", action="store_true", help="plan from plan-ir: pg_export with bumps on a copy")
    sub.add_parser("plan-ir")
    c = sub.add_parser("collect")
    c.add_argument("--set", choices=["v1", "v2", "v2-bumps"], default="v1")
    sub.add_parser("plan2")
    a = p.parse_args(argv)
    if a.cmd == "collect":
        return collect({"v1": OUT, "v2": OUT2, "v2-bumps": OUT3}[a.set])
    if a.cmd == "plan-ir":
        OUT3.mkdir(parents=True, exist_ok=True)
        pl = plan_ir(OUT2 / "batch")
        (OUT3 / "plan.json").write_text(json.dumps(pl, indent=1))
        print(len(pl["runs"]), "IR-only runs")
        return 0
    if a.cmd == "plan2":
        OUT2.mkdir(parents=True, exist_ok=True)
        pl = plan2(json.loads((OUT / "plan.json").read_text()))
        (OUT2 / "plan.json").write_text(json.dumps(pl, indent=1))
        for r in pl["runs"]:
            print(r["key"], r["segments"], r.get("straps_removed"))
        return 0
    if a.cmd == "plan":
        OUT.mkdir(parents=True, exist_ok=True)
        pl = plan()
        (OUT / "plan.json").write_text(json.dumps(pl, indent=1))
        for r in pl["runs"]:
            print(r["key"], r["seed"], r["segments"], f"of {r['candidates']}")
        return 0
    if a.ir_only:
        return one_ir(a.plan, a.index, a.executor)
    return one(a.plan, a.index, a.executor)


if __name__ == "__main__":
    sys.exit(main())
