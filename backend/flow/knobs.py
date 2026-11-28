"""Per-run flow settings ("knobs") the design-space explorer may change, with their allowed ranges.

Only these are accepted; anything else is refused, so a proposal (from a search strategy or an LLM) can never pass
arbitrary make variables to the flow. ORFS make variables go on the make command line; the clock period is written
into a copy of the design's SDC inside the run folder.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Knob:
    name: str
    lo: float
    hi: float
    integer: bool = False
    make_var: str | None = None  # ORFS make variable; None for the clock period (SDC)
    unit: str = ""
    fmt: str = "{}"  # how the value is written on the make command line


KNOBS = {k.name: k for k in [
    Knob("CLOCK_PERIOD", 1.0, 50.0, unit="ns"),
    Knob("CORE_UTILIZATION", 10, 80, integer=True, make_var="CORE_UTILIZATION", unit="%"),
    Knob("PLACE_DENSITY", 0.2, 0.95, make_var="PLACE_DENSITY"),
    # Phase 1 (accelerator v2). Both checked in the pinned ORFS 8ba54e723175: MAX_ROUTING_LAYER is read by floorplan,
    # place, grt, route and final (sky130hd default met5; IO pins sit on met2/met3, the PDN straps on met4/met5);
    # synth_preamble.tcl tests ABC_AREA as a boolean and logs "Using ABC area script." or "...speed script.".
    Knob("MAX_ROUTING_LAYER", 3, 5, integer=True, make_var="MAX_ROUTING_LAYER", fmt="met{}"),
    Knob("ABC_AREA", 0, 1, integer=True, make_var="ABC_AREA"),
]}


def parse_settings(pairs: list[str]) -> dict[str, float]:
    out: dict[str, float] = {}
    for p in pairs:
        if "=" not in p:
            raise ValueError(f"setting {p!r} is not NAME=VALUE")
        k, v = p.split("=", 1)
        out[k.strip()] = float(v)
    return validate(out)


def validate(settings: dict[str, float]) -> dict[str, float]:
    out = {}
    for k, v in settings.items():
        if k not in KNOBS:
            raise ValueError(f"unknown setting {k}; allowed: {sorted(KNOBS)}")
        knob = KNOBS[k]
        v = float(v)
        if not knob.lo <= v <= knob.hi:
            raise ValueError(f"{k}={v} outside [{knob.lo}, {knob.hi}]")
        out[k] = round(v) if knob.integer else round(v, 4)
    if "CORE_UTILIZATION" in out and "PLACE_DENSITY" in out and out["PLACE_DENSITY"] * 100 <= out["CORE_UTILIZATION"]:
        raise ValueError("PLACE_DENSITY must exceed CORE_UTILIZATION / 100 (cells cannot spread below the average)")
    return out


def sdc_with_period(sdc_text: str, period: float) -> str:
    """The design SDC with its clock period replaced. The SDC must set it in one recognisable place."""
    pat = re.compile(r"^(\s*set\s+clk_period\s+)[\d.]+", re.MULTILINE)
    if len(pat.findall(sdc_text)) != 1:
        raise ValueError("the design SDC has no single `set clk_period <ns>` line to override")
    return pat.sub(lambda m: f"{m.group(1)}{period}", sdc_text)


def make_overrides(settings: dict[str, float], run_sdc: Path | None, run_sdc_in_container: str | None) -> dict[str, str]:
    over = {KNOBS[k].make_var: KNOBS[k].fmt.format(v) for k, v in settings.items() if KNOBS[k].make_var}
    if settings.get("MAX_ROUTING_LAYER") == 3:
        # sky130hd sets MIN_CLK_ROUTING_LAYER = met3, and a met3 cap then leaves global routing no clock layer range
        # (floorplan fails with ODB-0137, Phase 1 pilot 2026-11-28). With routing capped at met3 the clock may also
        # use met2; met4 and met5 keep the platform default. Pre-registration Amendment 3.
        over["MIN_CLK_ROUTING_LAYER"] = "met2"
    if "CLOCK_PERIOD" in settings:
        assert run_sdc is not None and run_sdc_in_container is not None
        over["SDC_FILE"] = run_sdc_in_container
    return over
