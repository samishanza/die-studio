"""A digital compute-in-memory (CIM) macro: functional model, cost estimate, and abstract LEF / Liberty / Verilog.

Architecture (one of the published digital-CIM styles): an R x C array of W-bit unsigned weights held in latches.
Inputs x[r] (X-bit unsigned) arrive one bit per cycle, least significant first. Each cycle, for every column c and
weight bit b, the R one-bit products x_bit[r] AND w[r][c][b] are summed by a popcount adder tree; the W popcounts
are combined by shift-and-add and added, shifted by the input bit's weight, into a per-column accumulator. After X
cycles y[c] = sum_r x[r] * w[r][c] is ready.

Cost model (every number `estimate`): the macro is counted as if built from SKY130 HD standard cells, using their
real Liberty area, delay, internal energy and leakage. Assumptions, stated so they can be challenged:
- storage: one dlxtp_1 latch per weight bit; product: one and2_1 per weight bit;
- popcount of R bits: R - popcount_width(R) full adders, depth ceil(log_1.5(R / 2)) + 1 full-adder levels (Wallace);
- shift-and-add over W bits and the accumulator: ripple adders of the accumulator width;
- registers: one dfxtp_1 per input bit lane and per accumulator bit;
- area = cell area / 0.70 (placement utilisation, an assumption; a custom layout would be denser);
- energy per cycle = internal energy of every cell at a 0.1 toggle rate (clock pins every cycle) plus switching of
  an estimated 3 fF per toggling net; leakage from the Liberty files.
No PDK facts are invented: cell numbers come from the vendored Liberty; the structure counts are ours.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from backend.engines.liberty import Library


@dataclass(frozen=True)
class CimConfig:
    rows: int = 64  # R: inputs per column (dot-product length)
    cols: int = 16  # C: output channels
    w_bits: int = 4  # W
    x_bits: int = 4  # X

    @property
    def pop_width(self) -> int:
        return self.rows.bit_length()

    @property
    def acc_width(self) -> int:
        return self.pop_width + self.w_bits + self.x_bits

    @property
    def name(self) -> str:
        return f"cim_{self.rows}x{self.cols}_w{self.w_bits}x{self.x_bits}"


# --- functional model ------------------------------------------------------------------------------------------------


def reference(x: np.ndarray, w: np.ndarray) -> np.ndarray:
    return x.astype(np.int64) @ w.astype(np.int64)


def bit_serial(cfg: CimConfig, x: np.ndarray, w: np.ndarray) -> tuple[np.ndarray, list[np.ndarray]]:
    """Cycle by cycle, exactly as the hardware does it. Returns y and the accumulator after every cycle."""
    acc = np.zeros(cfg.cols, dtype=np.int64)
    trace = []
    for t in range(cfg.x_bits):
        xb = (x >> t) & 1
        partial = np.zeros(cfg.cols, dtype=np.int64)
        for b in range(cfg.w_bits):
            wb = (w >> b) & 1
            pop = (xb[:, None] & wb).sum(axis=0)  # the adder tree
            partial += pop << b
        acc = (acc + (partial << t)) & ((1 << cfg.acc_width) - 1)
        trace.append(acc.copy())
    return acc, trace


# --- cost estimate ---------------------------------------------------------------------------------------------------

UTILISATION = 0.70
NET_CAP_PF = 0.003
ACTIVITY = 0.1


def _cell(lib: Library, short: str):
    return lib.cells[f"sky130_fd_sc_hd__{short}"]


def _delay(lib: Library, short: str, related: str, to: str, slew=0.1, load=0.005) -> float:
    cell = _cell(lib, short)
    best = 0.0
    for a in cell.arcs:
        if a.related == related and a.to == to:
            for t in ("cell_rise", "cell_fall"):
                if t in a.tables:
                    best = max(best, a.tables[t].at(input_net_transition=slew, total_output_net_capacitance=load))
    return best


def _energy(lib: Library, short: str, slew=0.1, load=0.005) -> float:
    """Average internal energy per output transition of a cell (pJ), over its arcs."""
    cell = _cell(lib, short)
    vals = []
    for p in cell.pins.values():
        for arc in p.power:
            for tbl in (arc.rise, arc.fall):
                if tbl is None:
                    continue
                if tbl.var_2:
                    vals.append(tbl.at(input_transition_time=slew, total_output_net_capacitance=load))
                else:
                    vals.append(tbl.at(input_transition_time=slew))
    return float(np.mean(vals)) if vals else 0.0


def counts(cfg: CimConfig) -> dict[str, int]:
    R, C, W, _X = cfg.rows, cfg.cols, cfg.w_bits, cfg.x_bits
    fa_pop = (R - cfg.pop_width) * C * W
    fa_shift = (W - 1) * (cfg.pop_width + W) * C
    fa_acc = cfg.acc_width * C
    return {"dlxtp_1": R * C * W, "and2_1": R * C * W, "fa_1": fa_pop + fa_shift + fa_acc,
            "dfxtp_1": R + cfg.acc_width * C + 4}


def estimate(cfg: CimConfig, lib: Library) -> dict:
    n = counts(cfg)
    cell_area = sum(_cell(lib, k).area * v for k, v in n.items())
    area = cell_area / UTILISATION
    fa = _delay(lib, "fa_1", "A", "SUM")
    fa_c = _delay(lib, "fa_1", "CIN", "COUT")
    depth = math.ceil(math.log(max(cfg.rows / 2, 1.0), 1.5)) + 1
    t_clkq = _delay(lib, "dfxtp_1", "CLK", "Q")
    t_and = _delay(lib, "and2_1", "A", "X")
    setup = 0.12  # dfxtp_1 setup at typical slews, read from its constraint table below when available
    ff = _cell(lib, "dfxtp_1")
    for a in ff.arcs:
        if a.kind == "setup_rising" and "rise_constraint" in a.tables:
            setup = a.tables["rise_constraint"].at(related_pin_transition=0.1, constrained_pin_transition=0.1)
    period = t_clkq + t_and + depth * fa + cfg.acc_width * fa_c + setup
    clk_energy = sum(_energy(lib, "dfxtp_1") for _ in range(1)) * 2 * n["dfxtp_1"]
    toggling = sum(_energy(lib, k) * v for k, v in n.items() if k != "dfxtp_1") * ACTIVITY * 2
    sw = (sum(n.values()) * ACTIVITY) * 0.5 * NET_CAP_PF * lib.voltage ** 2
    e_cycle_pj = clk_energy + toggling + sw
    leak_w = sum(_cell(lib, k).leakage * v for k, v in n.items()) * lib.leakage_unit_w
    f = 1e9 / period
    macs = cfg.rows * cfg.cols
    ops_per_s = 2 * macs * f / cfg.x_bits
    power = e_cycle_pj * 1e-12 * f + leak_w
    side = math.sqrt(area)
    return {
        "config": cfg.__dict__ | {"name": cfg.name, "acc_width": cfg.acc_width},
        "cells": n, "cell_area_um2": cell_area, "area_um2": area, "side_um": side,
        "critical_path": {"clk_to_q": t_clkq, "and": t_and, "adder_tree_levels": depth, "fa_sum": fa,
                          "accumulator_carry": cfg.acc_width * fa_c, "setup": setup},
        "min_period_ns": period, "fmax_mhz": 1e3 / period, "energy_per_cycle_pj": e_cycle_pj,
        "leakage_w": leak_w, "power_w_at_fmax": power,
        "throughput_gops": ops_per_s / 1e9, "tops_per_w": ops_per_s / power / 1e12,
        "fidelity": "estimate",
        "assumptions": [
            ("Counted as if built from SKY130 HD standard cells (latch storage, and2 products, full-adder trees); "
            "a custom bit-cell layout would be smaller and lower power."),
            f"Area = cell area / {UTILISATION} placement utilisation.",
            f"Activity {ACTIVITY} for data nets, clock every cycle; {NET_CAP_PF * 1e3:.0f} fF per toggling net.",
            "Critical path: clock-to-Q, AND, Wallace popcount tree, ripple accumulator carry, setup.",
            "Ops counted as 2 per MAC of an X-bit by W-bit product, completed every X cycles.",
        ],
    }


# --- abstract views --------------------------------------------------------------------------------------------------

SITE_W, ROW_H = 0.46, 2.72
GRID = 0.005  # MANUFACTURINGGRID in the sky130 tech LEF: every LEF coordinate must sit on it


def snap(v: float) -> float:
    return round(round(v / GRID) * GRID, 3)


def pin_list(cfg: CimConfig) -> list[tuple[str, str, int]]:
    """(name, direction, width) of the macro's signal pins."""
    addr = max(1, (cfg.rows - 1).bit_length())
    return [("clk", "input", 1), ("rst", "input", 1), ("start", "input", 1), ("x_bits", "input", cfg.rows),
            ("w_en", "input", 1), ("w_addr", "input", addr), ("w_data", "input", cfg.cols * cfg.w_bits),
            ("y", "output", cfg.cols * cfg.acc_width), ("valid", "output", 1)]


def write_lef(cfg: CimConfig, est: dict) -> str:
    side = est["side_um"]
    w = math.ceil(side / SITE_W) * SITE_W
    h = math.ceil(side / ROW_H) * ROW_H
    bits = [(f"{n}[{i}]" if wd > 1 else n, d) for n, d, wd in pin_list(cfg) for i in range(wd)]
    ins = [b for b in bits if b[1] == "input"]
    outs = [b for b in bits if b[1] == "output"]
    lines = ["VERSION 5.8 ;", "BUSBITCHARS \"[]\" ;", "DIVIDERCHAR \"/\" ;", "",
             f"# Abstract view of {cfg.name}: size and pin positions from Die Studio's CIM estimate (not a layout).",
             f"MACRO {cfg.name}", "  CLASS BLOCK ;", "  ORIGIN 0 0 ;", f"  SIZE {w:.2f} BY {h:.2f} ;",
             "  SYMMETRY X Y ;"]

    def pins_on(edge_bits, y_edge):
        # vertical met2 pins along the bottom (inputs) or top (outputs) edge, on the 0.46 um met2 track pitch
        out = []
        pitch = max(0.92, math.floor((w - 2) / max(len(edge_bits), 1) / 0.46) * 0.46)  # whole met2 tracks
        for k, (name, d) in enumerate(edge_bits):
            x = snap(0.92 + k * pitch)
            if x + 0.14 > w:
                raise ValueError("too many pins for the macro edge; widen the macro")
            y0, y1 = (0.0, 0.48) if y_edge == "bottom" else (h - 0.48, h)
            out += [f"  PIN {name}", f"    DIRECTION {d.upper()} ;", "    USE SIGNAL ;", "    PORT",
                    "      LAYER met2 ;", f"        RECT {x - 0.07:.3f} {y0:.3f} {x + 0.07:.3f} {y1:.3f} ;",
                    "    END", f"  END {name}"]
        return out

    lines += pins_on(ins, "bottom")
    lines += pins_on(outs, "top")
    for pwr, use, xoff in (("VPWR", "POWER", 0.2), ("VGND", "GROUND", 0.6)):
        lines += [f"  PIN {pwr}", "    DIRECTION INOUT ;", f"    USE {use} ;", "    PORT", "      LAYER met4 ;"]
        x = snap(xoff * w)
        lines += [f"        RECT {x:.3f} 1.000 {x + 1.6:.3f} {snap(h - 1.0):.3f} ;", "    END", f"  END {pwr}"]
    lines += ["  OBS", "    LAYER li1 ;", f"      RECT 0 0 {w:.2f} {h:.2f} ;", "    LAYER met1 ;",
              f"      RECT 0 0 {w:.2f} {h:.2f} ;", "    LAYER met2 ;", f"      RECT 0.5 0.6 {w - 0.5:.2f} {h - 0.6:.2f} ;",
              "    LAYER met3 ;", f"      RECT 0 0 {w:.2f} {h:.2f} ;", "  END", f"END {cfg.name}", "", "END LIBRARY", ""]
    return "\n".join(lines)


def write_liberty(cfg: CimConfig, est: dict, lib: Library) -> str:
    """A Liberty cell for the macro: area, pin caps, setup/hold and clock-to-output timing, leakage, clock energy.
    Timing values are flat (scalar) estimates derived from the critical-path model."""
    ff = _cell(lib, "dfxtp_1")
    cap = ff.pins["D"].cap * 2  # each input drives a buffer and a register (assumption)
    period = est["min_period_ns"]
    clk_q = est["critical_path"]["clk_to_q"] + 0.1
    # inputs are registered at the macro edge, so setup is a register's setup plus input buffering
    setup_in = est["critical_path"]["setup"] + 0.15
    hold_in = 0.05
    lines = [f"/* Die Studio CIM estimate for {cfg.name}. Fidelity: estimate. Not characterised from a layout. */",
             f"library ({cfg.name}_lib) {{",
             "  delay_model : table_lookup ;", "  time_unit : \"1ns\" ;", "  voltage_unit : \"1V\" ;",
             "  current_unit : \"1mA\" ;", "  leakage_power_unit : \"1nW\" ;", "  capacitive_load_unit (1, pf) ;",
             "  pulling_resistance_unit : \"1kohm\" ;", f"  nom_voltage : {lib.voltage} ;", "  nom_temperature : 25 ;",
             "  nom_process : 1 ;", "  slew_lower_threshold_pct_rise : 20 ;", "  slew_upper_threshold_pct_rise : 80 ;",
             "  slew_lower_threshold_pct_fall : 20 ;", "  slew_upper_threshold_pct_fall : 80 ;",
             "  input_threshold_pct_rise : 50 ;", "  input_threshold_pct_fall : 50 ;",
             "  output_threshold_pct_rise : 50 ;", "  output_threshold_pct_fall : 50 ;",
             "  default_max_transition : 1.5 ;",
             f"  cell ({cfg.name}) {{", f"    area : {est['area_um2']:.3f} ;", "    is_macro_cell : true ;",
             "    dont_use : true ;", f"    cell_leakage_power : {est['leakage_w'] * 1e9:.4f} ;",
             "    pg_pin (VPWR) { voltage_name : VPWR ; pg_type : primary_power ; }",
             "    pg_pin (VGND) { voltage_name : VGND ; pg_type : primary_ground ; }"]
    for name, d, wd in pin_list(cfg):
        if wd > 1:
            lines += [f"    bus ({name}) {{", f"      bus_type : {name}_t ;", f"      direction : {d} ;"]
        else:
            lines += [f"    pin ({name}) {{", f"      direction : {d} ;"]
        if name == "clk":
            e = est["energy_per_cycle_pj"] / 2
            lines += ["      clock : true ;", f"      capacitance : {cap * 4:.5f} ;",
                      "      internal_power () {", f"        rise_power (scalar) {{ values (\"{e:.4f}\") ; }}",
                      f"        fall_power (scalar) {{ values (\"{e:.4f}\") ; }}", "      }"]
        elif d == "input":
            lines += [f"      capacitance : {cap:.5f} ;", "      related_power_pin : VPWR ;",
                      "      related_ground_pin : VGND ;"]
            if name != "rst":
                for kind, val in (("setup_rising", setup_in), ("hold_rising", hold_in)):
                    lines += ["      timing () {", "        related_pin : \"clk\" ;", f"        timing_type : {kind} ;",
                              f"        rise_constraint (scalar) {{ values (\"{val:.4f}\") ; }}",
                              f"        fall_constraint (scalar) {{ values (\"{val:.4f}\") ; }}", "      }"]
        else:
            lines += ["      related_power_pin : VPWR ;", "      related_ground_pin : VGND ;", "      timing () {",
                      "        related_pin : \"clk\" ;", "        timing_type : rising_edge ;",
                      f"        cell_rise (scalar) {{ values (\"{clk_q:.4f}\") ; }}",
                      f"        cell_fall (scalar) {{ values (\"{clk_q:.4f}\") ; }}",
                      "        rise_transition (scalar) { values (\"0.15\") ; }",
                      "        fall_transition (scalar) { values (\"0.15\") ; }", "      }"]
        lines.append("    }")
    types = "".join(f"  type ({n}_t) {{ base_type : array ; data_type : bit ; bit_width : {wd} ; "
                    f"bit_from : {wd - 1} ; bit_to : 0 ; downto : true ; }}\n"
                    for n, _, wd in pin_list(cfg) if wd > 1)
    lines.insert(lines.index(f"  cell ({cfg.name}) {{"), types.rstrip("\n"))
    lines += ["  }", "}", ""]
    del period
    return "\n".join(lines)


def write_verilog(cfg: CimConfig) -> tuple[str, str]:
    """(black-box stub for synthesis, behavioural model for simulation)."""
    ports = pin_list(cfg)

    def decl(d, n, wd):
        return f"  {d} wire {'[' + str(wd - 1) + ':0] ' if wd > 1 else ''}{n}"

    head = f"module {cfg.name} (\n" + ",\n".join(decl(d, n, wd) for n, d, wd in ports) + "\n);\n"
    stub = f"// Black box: the macro comes from its LEF and Liberty (Die Studio CIM estimate).\n(* blackbox *)\n{head}endmodule\n"
    R, C, W, X, A = cfg.rows, cfg.cols, cfg.w_bits, cfg.x_bits, cfg.acc_width
    beh = f"""// Behavioural model of {cfg.name} for simulation; matches backend/cim/model.py bit_serial().
// Weights: write w_data (C x W bits) into row w_addr when w_en. Compute: pulse start, then present input bit t of
// every x on x_bits for {X} cycles (LSB first); valid rises with y ready.
{head}  reg [{W - 1}:0] wmem [0:{R - 1}][0:{C - 1}];
  reg [{A - 1}:0] acc [0:{C - 1}];
  reg [{max(1, (X).bit_length()) - 1}:0] t;
  reg busy, done;
  integer r, c, b;
  reg [{A - 1}:0] partial;
  always @(posedge clk) begin
    if (rst) begin busy <= 0; done <= 0; t <= 0; for (c = 0; c < {C}; c = c + 1) acc[c] <= 0; end
    else begin
      if (w_en) for (c = 0; c < {C}; c = c + 1) wmem[w_addr][c] <= w_data[c*{W} +: {W}];
      if (start) begin busy <= 1; done <= 0; t <= 0; for (c = 0; c < {C}; c = c + 1) acc[c] <= 0; end
      else if (busy) begin
        for (c = 0; c < {C}; c = c + 1) begin
          partial = 0;
          for (b = 0; b < {W}; b = b + 1)
            for (r = 0; r < {R}; r = r + 1)
              partial = partial + ((x_bits[r] & wmem[r][c][b]) << b);
          acc[c] <= acc[c] + (partial << t);
        end
        t <= t + 1;
        if (t == {X - 1}) begin busy <= 0; done <= 1; end
      end
    end
  end
  genvar g;
  generate for (g = 0; g < {C}; g = g + 1) begin : out
    assign y[g*{A} +: {A}] = acc[g];
  end endgenerate
  assign valid = done;
endmodule
"""
    return stub, beh
