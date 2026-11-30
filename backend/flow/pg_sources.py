"""Which power sources PSM uses for a design, recorded in each new run's manifest (`parameters.pg_sources`).

- With `DIE_VSRC_FILE` (macro dose v2): explicit bump sites passed as `analyze_power_grid -vsrc` (CSV x,y,edge,volts
  in um). Recorded: the file, the number of sites, their pitch and the bump edge.
- Without it: PSM's default `-source_type BUMPS` (140 um pitch, 70 um bumps, interval 3; openroad/psm/src/pdnsim.tcl
  in OpenROAD 93e80ffb). Measured on designs with met5 VDD pins (v1 macro dose, ws4x4): PSM then holds every met5 VDD
  node at VDD (e.g. 1,026 V sources in dr_k0_p0's pg_VDD.sp), so no 140 um bump grid is in effect. The number of
  source nodes actually used is read from each run's exported pg_VDD.sp (`V` lines) by the collectors.
"""

from __future__ import annotations

import csv
import itertools
from pathlib import Path

PSM_DEFAULT = {"model": "psm_default_bumps", "pitch_um": 140.0, "bump_um": 70.0, "interval": 3,
               "note": "PSM default -source_type BUMPS; with met5 VDD pins PSM holds every met5 VDD node at VDD "
                       "instead (count of V sources in pg_VDD.sp)"}


def pg_sources_file(vsrc: Path) -> dict:
    """The same record for an explicit -vsrc CSV given on the command line."""
    rows = [tuple(map(float, r[:4])) for r in csv.reader(vsrc.read_text().splitlines()) if r]
    xs = sorted({r[0] for r in rows})
    pitch = min(b - a for a, b in itertools.pairwise(xs)) if len(xs) > 1 else None
    return {"model": "vsrc_bumps", "file": vsrc.name, "sites": len(rows), "pitch_um": pitch,
            "rule_pitch_um": 280.0, "bump_edge_um": rows[0][2] if rows else None, "volts": rows[0][3] if rows else None}


def pg_sources(config_mk: Path) -> dict:
    if not config_mk.exists():
        return {"model": "unknown", "note": f"{config_mk} not found"}
    for line in config_mk.read_text().splitlines():
        line = line.replace("export", "", 1).strip()
        if line.startswith("DIE_VSRC_FILE") and "=" in line:
            rel = line.split("=", 1)[1].strip().replace("$(DESIGN_DIR)", str(config_mk.parent))
            rows = [tuple(map(float, r[:4])) for r in csv.reader(Path(rel).read_text().splitlines()) if r]
            xs = sorted({r[0] for r in rows})
            pitch = min(b - a for a, b in itertools.pairwise(xs)) if len(xs) > 1 else None
            return {"model": "vsrc_bumps", "file": Path(rel).name, "sites": len(rows), "pitch_um": pitch,
                    "bump_edge_um": rows[0][2] if rows else None, "volts": rows[0][3] if rows else None}
    return dict(PSM_DEFAULT)
