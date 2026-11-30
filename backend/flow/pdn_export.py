"""Exports for chip-tdl beside PSM's network: DEF via positions, hard macros, and per-macro current.

- New runs: `pg_export.tcl` writes `die_pg/vias_VDD.csv` and `die_pg/macros.csv` itself; `macro_current` joins them
  with PSM's sinks.
- Finished runs are never edited. `python -m backend.flow.pdn_export finished` (on FarmShare) lists every macro dose
  v2 and strap-removal run from the batch records. `backend/flow/tcl/via_export.tcl` reads each one's 6_final.odb
  (read-only), and the files go to `runs/farmshare/exports/<run_id>/`.

`macro_current.csv`: per hard macro, the current PSM attached to its supply terminals. That is the sum of
`I` sinks named `<instance>/<terminal>` in `pg_VDD.sp`, a tool output and fidelity `estimate` (RTL VCD activity).
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

from backend.parsers import pg_spice as P

REPO = Path(__file__).resolve().parents[2]
BATCHES = ["runs/batch-dv2-calib-c1", "runs/batch-dv2-calib-c2", "runs/batch-dv2-calib-c3",
           "runs/batch-dv2-lvs-cdl", "runs/farmshare/strap-cut/batch", "runs/farmshare/strap-cut-v2/batch",
           "runs/farmshare/strap-cut-v2-bumps/batch", "runs/farmshare/strap-cut-v2-bumps/pilot/batch"]
EXPORTS = REPO / "runs" / "farmshare" / "exports"


def finished(repo: Path = REPO) -> list[str]:
    ids: set[str] = set()
    for b in BATCHES:
        for f in sorted((repo / b).glob("*.json")):
            try:
                rid = json.loads(f.read_text()).get("run_id")
            except (json.JSONDecodeError, AttributeError):
                continue
            if rid and (repo / "runs" / rid / "manifest.json").exists():
                ids.add(rid)
    return sorted(ids)


def macro_current(sp_file: Path, macros_csv: Path, out: Path) -> int:
    with open(macros_csv) as f:
        macros = {r["instance"]: r for r in csv.DictReader(f)}
    net = P.read(sp_file)
    amps: dict[str, float] = defaultdict(float)
    terms: dict[str, list[str]] = defaultdict(list)
    for term, a in zip(net.sink_term, net.sink_amps, strict=True):
        inst, _, pin = term.rpartition("/")
        if inst in macros:
            amps[inst] += float(a)
            terms[inst].append(pin)
    with open(out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["instance", "master", "x_um", "y_um", "w_um", "h_um", "psm_terminals", "psm_current_a"])
        for inst, m in sorted(macros.items()):
            w.writerow([inst, m["master"], m["x_um"], m["y_um"], m["w_um"], m["h_um"], " ".join(terms[inst]),
                        f"{amps[inst]:.6e}"])
    return len(macros)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m backend.flow.pdn_export")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("finished")
    m = sub.add_parser("macro-current")
    m.add_argument("run_id")
    a = p.parse_args(argv)
    if a.cmd == "finished":
        print("\n".join(finished()))
        return 0
    run = REPO / "runs" / a.run_id
    out = EXPORTS / a.run_id
    sps = sorted(run.glob("orfs/reports/*/*/base/die_pg/BUMPS/pg_VDD.sp"))
    if not sps or not (out / "macros.csv").exists():
        print(f"{a.run_id}: no pg_VDD.sp or macros.csv; skipped", file=sys.stderr)
        return 1
    n = macro_current(sps[0], out / "macros.csv", out / "macro_current.csv")
    print(f"{a.run_id}: {n} macros")
    return 0


if __name__ == "__main__":
    sys.exit(main())
