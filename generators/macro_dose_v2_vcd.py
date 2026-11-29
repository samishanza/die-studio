"""Switching activity for macro dose v2: a plain-Verilog testbench drives `dv2_top` with back-to-back random INT8 GEMMs
(the ws8x8 generator's own schedule, `generators.systolic.model.gemm_schedule`) and, every cycle, one SRAM write or
read on port 0 and a read on port 1, then dumps a VCD. Icarus Verilog (GPL) runs as a separate process on FarmShare.

The VCD is RTL-level: OpenSTA annotates the ports and the nets whose names survive synthesis and propagates from
there, so power and current computed with it are fidelity `estimate`. The annotation coverage is reported per run.

    python -m generators.macro_dose_v2_vcd --out <dir> --cycles 2000 --period 7.0
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np

from generators.systolic.model import gemm_schedule

R = C = 8
FIELDS = [("rst", 1), ("load", 1), ("en", 1), ("a_west", 64), ("w_north", 64), ("csb0", 1), ("web0", 1),
          ("wmask0", 4), ("addr0", 8), ("din0", 32), ("csb1", 1), ("addr1", 8), ("start", 1), ("x_bits", 16),
          ("w_en", 1), ("w_addr", 4), ("w_data", 16)]
WIDTH = sum(w for _, w in FIELDS)


def pack(vals, bits):
    return sum((int(v) & ((1 << bits) - 1)) << (i * bits) for i, v in enumerate(vals))


def stimulus(cycles: int, seed: int = 0) -> list[int]:
    rng = np.random.default_rng(seed)
    rows: list[dict] = [{"rst": 1}] * 4
    while len(rows) < cycles:
        A = rng.integers(-128, 128, (2 * R, R))
        W = rng.integers(-128, 128, (R, C))
        for cyc in gemm_schedule(A, W, R, C):
            t = len(rows)
            rows.append({"load": int(cyc.load), "en": int(cyc.en), "a_west": pack(cyc.a_west, 8),
                         "w_north": pack(cyc.w_north, 8), "csb0": 0, "web0": t % 2, "wmask0": 0xF,
                         "addr0": int(rng.integers(0, 256)), "din0": int(rng.integers(0, 1 << 32)), "csb1": 0,
                         "addr1": int(rng.integers(0, 256)), "start": int(t % 20 == 0),
                         "x_bits": int(rng.integers(0, 1 << 16)), "w_en": int(t % 7 == 0),
                         "w_addr": int(rng.integers(0, 16)), "w_data": int(rng.integers(0, 1 << 16))})
    words = []
    for r in rows[:cycles]:
        v, sh = 0, 0
        for name, w in reversed(FIELDS):
            v |= (int(r.get(name, 0)) & ((1 << w) - 1)) << sh
            sh += w
        words.append(v)
    return words


def testbench(cycles: int, period_ns: float) -> str:
    decl = "\n".join(f"  reg [{w - 1}:0] {n};" if w > 1 else f"  reg {n};" for n, w in FIELDS)
    cat = ", ".join(n for n, _ in FIELDS)
    return f"""`timescale 1ns/1ps
// Macro dose v2 activity testbench (generators/macro_dose_v2_vcd.py): {cycles} cycles at {period_ns} ns.
module tb;
  reg clk = 0;
  always #({period_ns / 2}) clk = ~clk;
  reg [{WIDTH - 1}:0] mem [0:{cycles - 1}];
{decl}
  wire [151:0] psum_south;
  wire [31:0] ys;
  wire [51:0] yc;
  wire vc;
  integer i;
  dv2_top dut (.clk(clk), .rst(rst), .load(load), .en(en), .a_west(a_west), .w_north(w_north),
    .psum_south(psum_south), .csb0(csb0), .web0(web0), .wmask0(wmask0), .addr0(addr0), .din0(din0), .csb1(csb1),
    .addr1(addr1), .ys(ys), .start(start), .x_bits(x_bits), .w_en(w_en), .w_addr(w_addr), .w_data(w_data),
    .yc(yc), .vc(vc));
  initial begin
    $readmemh("stim.hex", mem);
    {{{cat}}} = 0;
    $dumpfile("dv2.vcd");
    $dumpvars(0, tb.dut);
    for (i = 0; i < {cycles}; i = i + 1) begin
      @(negedge clk);
      {{{cat}}} = mem[i];
    end
    @(negedge clk);
    $finish;
  end
endmodule
"""


def write(out: Path, cycles: int, period_ns: float, seed: int = 0) -> None:
    out.mkdir(parents=True, exist_ok=True)
    digits = (WIDTH + 3) // 4
    (out / "stim.hex").write_text("".join(f"{w:0{digits}x}\n" for w in stimulus(cycles, seed)))
    (out / "tb.v").write_text(testbench(cycles, period_ns))


def main() -> None:
    p = argparse.ArgumentParser(prog="python -m generators.macro_dose_v2_vcd")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--cycles", type=int, default=2000)
    p.add_argument("--period", type=float, required=True)
    p.add_argument("--seed", type=int, default=0)
    a = p.parse_args()
    write(a.out, a.cycles, a.period, a.seed)


if __name__ == "__main__":
    main()
