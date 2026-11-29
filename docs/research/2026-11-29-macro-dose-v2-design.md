# Macro dose-response set v2 (for chip-tdl): design note

Status: **proposal, not run.** Every number below that does not cite a tool output is a planning estimate (marked
*est.*). Nothing runs until the user approves the grid and the cost (section 9).

## 0. What v1 showed and why v2 exists
- v1 used 12 runs (`dr_k{0,1,2,4}_p{0,1,2}`, Slurm 2036462). chip-tdl's P2-H3 came out reversed
  (`chip-tdl/docs/research/2026-11-29-trackP2-H3-results.md`).
- The v1 signal was weak:
  - The worst IR drop was 63–205 µV.
  - Holes did not follow macro count: b1 by k was 0,0,0 / 1,0,1 / 4,0,0 / 3,16,9.
  - The three k=0 runs were identical.
  - The estimated CIM macro's current was not attached to the grid.
- v2 makes holes the dose and separates holes from current.

## 1. Facts this design rests on (checked 2026-11-29, pinned image and source)

| fact | source |
|---|---|
| PSM's `analyze_power_grid` defaults to `-source_type BUMPS`, with 140 µm bump pitch, 70 µm bumps and interval 3. Our `extract.tcl` passes no source options, so v1 used these defaults. | OpenROAD `93e80ffb` (the ORFS `8ba54e723175` submodule): `openroad/psm/src/pdnsim.tcl:73`, `psm/README.md` |
| PSM sources are ideal fixed voltages: an MNA auxiliary equation. Despite the code's "1 ohm" comment, there is no series resistance. | `ir_solver.cpp:1812-1835, 2062` |
| `write_pg_spice -net -source_type -vsrc` writes PSM's own network: R per connection, a DC current sink per instance terminal node (sinks below 1e-18 A dropped), and a V source per source node. | `ir_solver.cpp:2950-3030`, `help write_pg_spice` |
| `-voltage_file` writes per-instance-terminal voltages (Instance, Terminal, Layer, X, Y, Voltage), not per-node. `-enable_em -em_outfile` writes per-connection currents. | `ir_solver.cpp:2844-2945`, `help analyze_power_grid` |
| `read_vcd [-scope]` exists. ORFS reads `VCD_FILE` in `report_metrics.tcl:266`. The image has no full sky130 cell functional models, so the VCD comes from RTL simulation (ports and registers annotated, then propagated). | `help read_vcd`; `platforms/sky130hd/*.v` holds only adders, clkgate and latch |
| sky130hd PDN: met1 followpins 0.48 µm; met4 1.6 µm at 27.14 µm pitch; met5 1.6 µm at 27.2 µm pitch. The macro grid connects met4-met5 only. | `platforms/sky130hd/pdn.tcl` |
| Minimum width and spacing: met4 0.30 / 0.30 µm (0.40 at width ≥ 3 µm); met5 1.60 / 1.60 µm. | `sky130_fd_sc_hd.tlef` |
| OpenRAM SRAMs in the image: 1rw1r 44x64 (445.24 x 237.415 µm), 80x64, 64x256, 128x256, each with GDS, LEF, Liberty and LVS netlist. Power pins `vdd`/`gnd` are on **met3 only**; OBS is met1-met3. Not connected by the default macro grid. | `platforms/sky130ram/*/*.lef` |
| chip-tdl's b1 is the filled-complex b1. A face is a hole only if its centroid lies in a hard-macro footprint and the macro's LEF OBS blocks one of its boundary layers. Its synthetic cutouts block met1-met3. | `chip-tdl/chiptdl/pdn_complex.py` docstring (read only) |
| ws8x8 (INT8 WS, existing testbench): synth to extract about 24 min on a 2-vCPU runner, DRC 6.5 min, LVS 31 min. Die 652,428 µm² at 40% utilisation. Power 21.8 mW and WNS +3.45 ns at a 10 ns clock. | `runs/github/45939800362/...ws8x8`, manifest |

## 2. Base design and fixed settings (identical across arms)
- **Logic.** `designs/ws8x8` with a registered wrapper, the `dr_top` pattern from v1. Every arm has the same top-level
  ports. Macro outputs are registered and folded, and tied off when absent.
- **Die.** Fixed DIE_AREA of about 1,100 x 1,100 µm *est.*, sized so four 44x64 SRAMs (with 10 µm halos) fit at every
  placement. The logic then sits near 35-40% density *est.*
- **PDN.** One custom `PDN_TCL` for all runs.
  - Standard-cell grid: met1 followpins, plus met4 and met5 straps at the width and pitch chosen in step C1.
  - Macro grid: adds `add_pdn_connect -layers {met3 met4}`, so the SRAM's met3 pins draw current from the grid.
  - Global connect: `vdd`/`gnd` to `VDD`/`VSS`.
- **Clock.** One period for every run, set in step C2.
- **Activity.** `VCD_FILE` from the GEMM testbench, applied to every run. Annotation coverage reported per run.
- **PSM.** Called with explicit `-source_type BUMPS`, with the bump settings written to the record. The same
  sources go to `write_pg_spice`, so chip-tdl solves PSM's network exactly.

## 3. Calibration first (not part of the set)
- **C1. PDN dose-finding**, on the k=0 base. Vary:
  - met4 width (0.3 / 0.8 / 1.6 µm);
  - met4 pitch (27 to 400 µm);
  - met5 pitch (27 to 400 µm).

  Pick the densest legal PDN whose worst IR drop is ≥ 18 mV (1% of 1.8 V). A rough hand estimate (*est.*, using
  setRC values and the BUMPS default) puts 0.3 µm met4 at about 200 µm pitch and met5 at about 400 µm pitch near
  15 mV before the clock and VCD changes.

  If no legal PDN in this range reaches 18 mV, I report the highest value and stop, as instructed.

  "Legal" means DRC-clean on the sampled runs. PSM's EM report is recorded, not gated. Sparse 0.3 µm straps may
  exceed EM limits; the note will say so.
- **C2. Clock.**
  - Find the smallest period at which the slowest arm (k=4 SRAM) keeps setup WNS ≥ 0 with margin ≤ 10% of the period.
  - Use that period for every run.
  - Record the base design's slack at it.
- **C3. VCD.**
  - Run the cocotb GEMM test on RTL, here (iverilog), once per wrapper variant.
  - Record the annotated-pin fraction from OpenSTA.

  About 9 calibration runs.

## 4. Dose: b1 at generation time
- **Candidates.** Each candidate layout runs synth, floorplan, macro placement and pdngen only, about 2 min *est.*
  Then b1 is computed from `2_floorplan` with chip-tdl's face rule, re-implemented in Die Studio.
  - Placement and seeds do not change the PDN, and cell taps add an edge for each node they add, so b1 is fixed
    at this point.
  - The re-implementation is validated first against chip-tdl's published v1 values (0,0,0 / 1,0,1 / 4,0,0 /
    3,16,9).
- **Bins.** b1 = 0, then 4 equal-width bins up to the largest b1 found among the candidates. At least 3 layouts per
  bin per arm.
- **Selection.** Layouts are drawn from about 150 candidates *est.* to fill the bins, with seeded random choice
  inside each bin. b1, the hole rectangles and the layers they block go into `index.json`.

## 5. Arms

| arm | what changes | holes | extra current |
|---|---|---|---|
| **0 base** | none (k=0) | b1 = 0 | none |
| **a SRAM** | k = 1-4 sky130ram 44x64, at placements chosen for their b1 | yes | yes (attached at met3 pins) |
| **b blockage** | no macro; a PDN cut over plain logic: met1-met3 rails and straps removed inside rectangles, with a matching placement blockage so no cell is left unpowered | yes | none: same logic, same activity |
| **c SRAM, uncut** | k = 1, 2, 4 SRAMs placed on the strap lattice so that b1 = 0 by the rule above | b1 = 0 (verified) | yes |
| **d CIM estimate** (labelled, separate) | v1's cim16x4 macro, k = 1, 2, 4 | yes | none attached (no power pins: kept so v1 can be compared) |

- **Arm (b) and chip-tdl's rule.** Arm (b)'s holes count only if blockage rectangles are treated like chip-tdl's
  synthetic cutouts (they block met1-met3). That is a definition for chip-tdl to pre-register (decision D3).
- **Arm (c) is a risk.** b1 = 0 needs every face over the footprint to have only met4 and met5 boundaries. If no
  candidate gets there, I'll report that instead of relaxing the rule.

## 6. Placement variation at every dose
Every layout, including k=0, gets its own `GPL_RANDOM_SEED` and `PLACE_DENSITY` (0.40-0.70, seeded draw). With a fixed
die, `CORE_UTILIZATION` has no effect, so placement density is the utilisation knob. Both values are recorded. No two
layouts in a bin share a seed and density pair.

## 7. Exports per run (format documented in `docs/formats/pdn-export.md`)
- `pg_VDD.sp.gz`: PSM's `write_pg_spice` output, with nodes, resistors, sinks and sources in PSM's own model.
- `pdn.npz`: the same network parsed into arrays:
  - nodes (id, x, y, layer);
  - branches (u, v, R, kind wire/via, layer);
  - sources (node, V);
  - sinks (node, I, instance, terminal).
- `inst_voltage.csv`: PSM's `-voltage_file` output.
- `branch_current.csv`: PSM's `-em_outfile` output.
- `node_voltage.npy`: per-node voltages from an exact solve of `pg_VDD.sp`. OpenROAD has no per-node writer, so this
  is checked against PSM at every sink terminal and against PSM's worst drop. It is tagged with the agreement.
- `heatmap_IRDrop.csv`, `instance_power.txt`, and `6_final.def.gz`.
- `b1`, plus `holes`: rectangles, blocked layers, and the face ids under chip-tdl's rule.
- **Conservation checks.** Σ sinks = Σ source currents from the solve (KCL), and Σ sinks ≈ total power / VDD from
  `report_power`, with the gap set against the dropped sub-1e-18 A sinks. Both are written to `index.json`; a run that
  fails either is flagged.

## 8. Solver mismatch (chip-tdl exact solve vs PSM: -3.5% to +13% on v1)
To be found by measurement, on the 12 v1 runs (their ODBs are here) before any v2 run.
1. `write_pg_spice` with v1's exact settings. Solve it exactly. It should match PSM's worst drop and the
   per-terminal voltages. If it does not, the difference is in PSM's solver.
2. Swap chip-tdl's components into PSM's network one at a time, and record how much of the gap each explains:
   - sources (BUMPS sites vs every DEF pin node; the leading suspect, since BUMPS is the verified default);
   - current placement (the terminal-node split vs the nearest-rail tap);
   - via resistance (setRC per cut ÷ cuts vs PSM's);
   - wire resistance and extraction (which shapes become nodes).

   chip-tdl's model is read from its saved `data/pdn/*.npz` (a shared data format; its code is not changed).
3. Record the result in `docs/solutions/`.

## 9. Partial-run status
- A new outcome kind, `label_only`, for runs that skip DRC/LVS on purpose (the item's `skip` list). The gate reports
  it separately from `admitted`, `refused` and `infra`. v1's 12 records reclassify on reading.
- **Signoff sample.** 10% of the non-CIM set (4 runs), drawn with a fixed seed before submission, runs full DRC and
  LVS. The SRAM has GDS and an LVS netlist. Arm d cannot be signed off: there is no GDS.

## 10. Size and cost (all *est.*)

| part | runs | task-minutes each | total task-min |
|---|---|---|---|
| calibration C1-C2 | 9 | 45 | 405 |
| candidates (floorplan + PDN only) | ~150 | 2 | 300 |
| set: base 3 + a 12 + b 12 + c 6 + d 6 | **39** | 45 | 1,755 |
| signoff sample, DRC + LVS on top | 4 | +90 | 360 |
| v1 mismatch re-extract (write_pg_spice on 12 ODBs) | 12 | 5 | 60 |
| **total** | | | **about 2,900 task-min (about 97 CPU-hours at 2 CPUs)** |

- **Wall time.** About 1 h for calibration, then 3-5 h for the set at the 12 or so concurrent tasks seen this week,
  plus queue waits. Probably two or three FarmShare logins.
- **Disk on FarmShare.** About 300 MB per run with full results, so about 15 GB on `/scratch` (currently 9.7 GB used,
  23 TB free on the filesystem).
- **Disk here.** Only the exports come back, about 40 MB per run gzipped, so about 2 GB in total. This Mac has
  about 10 GB free (95% used), so full results stay on FarmShare.
- **Cost.** No GitHub Actions minutes; FarmShare only.

## Decisions needed before running
- **D1. SRAM licence.** The `sky130ram` folder has no licence file. The only statement is the Apache-2.0 Makefile
  header (UC Regents), and the macro files have no header (recorded in `licences.md`). Accept that as the licence, or
  do not use the macros?
- **D2. Grid and cost.** Approve the 39-run set, the calibration and the cost above.
- **D3. Hole definition for arm b.** chip-tdl must decide whether PDN-blockage rectangles count as obstructions in its
  b1 rule. Ideally it pre-registers that before seeing v2 data.

## Amendment 1 (2026-11-29, after calibration; user decisions)
Calibration results: `docs/research/2026-11-29-macro-dose-v2-calibration.md`.
- **Grid.** met4 and met5 1.6 um at 400 um pitch (C1 pick q4), the only legal grid tried where both k0 and k4 reach
  18 mV.
- **Source model.** 280 um VDD bumps through PSM `-vsrc`. chip-tdl currently holds every top-layer node at VDD; both
  projects switch together for the macro-dose data, or the labels will not match.
- **Clock: 9.5 ns. This departs from section 3, C2** ("WNS ≥ 0 with margin ≤ 10% of the period"): k4's slack at 9.5 ns
  is 1.35 ns (14%). 9.0 ns fails (k4 −0.78 ns), and run-to-run slack noise is about 0.3 ns (k4 had 1.05 ns at
  10.0 ns), so the tighter target cannot be resolved by one more step.
- **Arm b.** Kept. It returns to the section 5 version: met1-met3 rails and straps removed inside rectangles over
  plain logic, with a matching placement blockage. Met4 strap removal gave b1 = 0 in every connected candidate
  (calibration note), because a removed strap leaves a larger face that the rule counts as filled. **No arm b layout
  is generated until chip-tdl confirms D3** (that blockage rectangles count as holes).
- **Arm c.** k = 1 and 2 only. b1 = 0 was not reachable with 3 or 4 SRAMs, so "current without holes" is tested only
  at low SRAM counts. The write-up states this limit.
- **SRAM DRC waiver.**
  - KLayout markers inside the VLSIDA macro's own GDS cells are waived only if:
    - the top level has none;
    - and the in-macro count equals the pinned reference (131,838; `macros/vlsida/drc_waivers.json`).
  - Each waived run records the metric `drc_waived`, labelled "macro-internal DRC waived".
  - Any other count is refused.
- **SRAM LVS.**
  - Try a combined CDL (platform netlist plus the SRAM's `.lvs.sp`) on a branch.
  - If LVS still fails, SRAM runs are recorded LVS-unsigned. That does not affect the IR-drop labels.
  - Full LVS stays limited to the 10% signoff sample (about 105 min per run).
- **Activity.**
  - About 1% of pins are annotated from the VCD, so the labels compare models against each other; they are not
    realistic IR-drop values.
  - All power stays fidelity `estimate`.
  - A fix is proposed (calibration note), not implemented.
