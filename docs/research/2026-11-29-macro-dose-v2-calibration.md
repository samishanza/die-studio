# Macro dose v2: calibration results (gate before the 39-run set)

All numbers are from OpenROAD/PSM, KLayout and Netgen logs, the exact solve of PSM's own `pg_VDD.sp`
(`backend/parsers/pg_spice.py`), or chip-tdl's `chiptdl.beta1` CLI (rule `v2-minimal-cell-2026-11-29`, run read-only).
Power and current use an RTL-level VCD and are fidelity `estimate`.

Runs: `runs/farmshare/dv2-calib-c1` (12), `dv2-calib-c2` (10), FarmShare `repo/runs/*dv2c_t9*` (4, C2; the copy-back
was refused by the disk guard), candidates `runs/farmshare/dv2-cand-*` with `dv2-cand-main/b1_index.json`.

## C1: power grid
| grid (met4 / met5, width @ pitch, um) | k0 worst drop, bumps | k4 worst drop, bumps | legal |
|---|---|---|---|
| p0 1.6@27.14 / 1.6@27.2 (platform default) | 0.69 mV | 2.21 mV | yes |
| p1-p5 0.3 um met4, 27-400 pitch | - | - | no: PDN-0110 no met1-met4 via, PSM-0069 VDD disconnected |
| q0-q2 0.8 um met4, 100-400 pitch | 3.3 / 4.9 / 12.1 mV | - | k0 only; with SRAMs PSM-0069 disconnected |
| q3 1.6@200 / 1.6@400 | 8.8 mV | 25.9 mV | yes |
| **q4 1.6@400 / 1.6@400** | **21.8 mV** | **33.5 mV** | yes, no PDN warnings |

- Pick: **q4**, the only legal grid where both k0 and k4 reach 18 mV. At 9.5 ns, k0 reaches 22.3 mV; at 9.0 ns, 23.1 mV.
- Source models at q4, 10 ns, exact solve:
  - 280 um bumps (`-vsrc`): k0 21.78 mV, k4 33.47 mV;
  - every met5 node held at VDD: k0 18.66 mV, k4 27.63 mV.

  With `-vsrc` set, PSM's BUMPS and FULL runs are identical.
- Exact solve against PSM: equal to the stated digits (0.688/0.688, 2.206/2.21, 21.78/21.8, 33.47/33.5 mV). KCL
  residual ≤ 6e-10 relative; supply against sinks ≤ 3e-7.
- SRAM current is attached: about 2.2 mA per macro and 15.7 mW "Macro" power. PSM lumps each macro's current at one
  terminal node.

## C2: clock (q4 grid, full flow)
| period | k0 worst slack | k4 worst slack | k0 DRC / LVS | k4 DRC / LVS |
|---|---|---|---|---|
| 10.0 ns (C1) | 3.30 | 1.05 | not run | not run |
| 9.5 ns | 2.96 | 1.35 | 0 / match | 131,838 / not run (see below) |
| 9.0 ns | 2.52 | **-0.78** | 0 / match | 131,838 / not run |

- 9.0 ns fails setup for k4. 9.5 ns passes with a 14% margin, above the pre-registered ≤ 10%.
- Run-to-run slack noise is about 0.3 ns (k4 has more slack at 9.5 than at 10.0).

## C3: activity
- OpenSTA annotates 833 pins from the VCD and leaves about 87,250 unannotated (**about 1%**), for both k0 and k4.
- RTL net names mostly do not survive synthesis, so nearly all activity is propagated defaults: fidelity `estimate`.

## b1 coverage (q4 grid, 197 candidates at floorplan)
- **Check:** floorplan b1 equals final-layout b1 for 3 replicas (0, 75, 6).
- **Arm a (SRAM):**
  - k1: 0-2 (23 of 74 positions give 0: on the left and right core edges and the bottom row);
  - k2: 2-4 or 86-139;
  - k3: 41-76;
  - k4: 23-155.
  - 3 placements failed PDN-0179 (channel repair) and are illegal.
- **Arm b (met4 strap removal over plain logic):**
  - b1 = 0 in all 22 connected cut sets, including 10 that remove a met4-met5 crossing;
  - the other 18 disconnect the grid (b0 > 1).
  - The merged faces stay "filled" under the rule. **Arm b cannot produce holes on this grid.**
- **Arm c (SRAMs, b1 = 0):**
  - possible for k1 (23 positions) and k2 (6 of 16 edge combinations);
  - **impossible for k3 (all 5 legal combinations give 70) and k4** (the only zero-position layout, four corners,
    gives 75).
- **Overlap:** arms a and b do not overlap except at b1 = 0.

## SRAM signoff
- **DRC.** All 131,838 violations are inside the VLSIDA cells: bitcell arrays and `openram_dp_cell*`, mostly m1.4
  (121k) and li.1 (8.5k). The top level has none. The bitcells use SRAM-specific rules that KLayout's standard deck
  does not waive.
- **LVS.** It fails at `write_cdl` with `ODB-0287 Master sky130_sram_... was not in the masters CDL files`.
  - In ORFS 8ba54e723175, `scripts/cdl.tcl` passes only the platform's `CDL_FILE` as `-masters`.
  - `CDL_FILES` (which we set) is used only for block concatenation.
  - The sky130hd platform sets `CDL_FILE` unconditionally.
- **LVS cost.** About 105 min per run on k0, against the planned 90.

## Proposal: raise activity annotation (not implemented; user asked for a proposal with cost)
Today the RTL VCD annotates about 1% of pins. Net names mostly do not survive synthesis, so OpenSTA spreads its
default input activity outward.

1. **Gate-level simulation of each run's final netlist (recommended).**
   - Simulate `6_final.v` with the sky130_fd_sc_hd cell models in Icarus (GPL, a separate process), using the same
     stimulus (`stim.hex`).
   - The VCD then names every net OpenSTA sees, so coverage should approach 100% (*est.*). The SRAM stays a
     behavioural model.
   - Cost (*est.*, unverified until a pilot): 20-60 task-min per run, so 13-39 task-hours for the 39 runs.
   - Unverified: whether the cell models in the pinned ORFS image simulate in Icarus as they are.
2. **Synthesized-netlist simulation per wrapper variant, with names kept through synthesis.**
   - Simulate `1_synth.v` once per variant (k = 0, 1, 2, 4).
   - Annotate the final netlist by name. Registers and most nets keep their names through placement and routing;
     buffers the resizer inserts do not.
   - Cost: about 5 simulations, under 1 task-hour (*est.*). Coverage is lower than option 1 (unknown).
3. **Pilot first.**
   - Run options 1 and 2 on dv2c_t95_k4 and report the annotated fraction, the simulation time and the change in
     worst IR drop.
   - About 1-2 task-hours. Option 1 is chosen if its coverage gain is large; otherwise option 2.

## Known limitation: OpenROAD's IR numbers snap vias (added 2026-11-29)
- **What PSM does.** OpenROAD's PSM does not create a lower-layer node at each via. It attaches the via to a nearby
  existing node:
  - met1-met2 vias move to the nearest cell-pin tap (median 0.92 um, up to 1.61 um);
  - met4-met5 vias move to the nearest met3-met4 stack (2.72 um).
- **Size of the error.** On the v1 macro-dose grids (27 um straps), worst IR drop with vias at their true DEF
  positions differs from PSM's by −3.5% to +13% (chip-tdl/PSM 0.965-1.131, 12 runs). The two runs checked node by node
  were +6% (dr_k0_p0) and +13% (dr_k4_p1).
- **Confirmation.** Moving PSM's vias back to their true positions brings the ratio to 0.989-1.016.
- **Not the cause.** Sources, wire and via resistances, and current attachment were ruled out
  (`docs/solutions/2026-11-29-psm-via-snapping.md`).
- **Consequence.** PSM's worst drop and node voltages are a discretisation of PSM's own network. Every Die Studio IR
  label is solved from PSM's exported network, so it carries this discretisation.
- **Not yet measured.** The size of the effect on the sparse v2 grid (400 um straps).
- **Mitigation.** Every v2 and strap-removal run also exports the DEF via positions (`vias_VDD.csv`) and per-macro
  current (`macro_current.csv`). chip-tdl can then build labels at real via positions, with macro currents included.
