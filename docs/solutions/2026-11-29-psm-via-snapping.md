# chip-tdl's exact solve vs OpenROAD PSM (−3.5% to +13% on v1): PSM snaps vias to existing nodes

**Symptom.** On the 12 v1 macro-dose runs, chip-tdl's exact solve of the DEF power grid gives a worst IR drop
0.965–1.131 × PSM's `analyze_power_grid` report.

**Method** (`scripts/pdn_mismatch/`, `backend/flow/tcl/pg_export.tcl`, `backend/parsers/pg_spice.py`; Slurm 2038094).
For each run, PSM's own network was exported with `write_pg_spice` under BUMPS and FULL, plus terminal voltages and
branch currents. Then one factor was swapped at a time.

| check | result |
|---|---|
| exact solve of PSM's exported network vs PSM's report | worst drop ratio 0.998–1.002 (PSM prints 3 significant figures); every terminal within 0.55 µV (the voltage file rounds to 1 µV); KCL relative residual ≤ 3e-9. **PSM's solver is not the cause.** |
| source model: BUMPS vs FULL | **identical** sources (1,026 met5 nodes on dr_k4_p0) and identical results. These DEFs have VDD pins on the met5 straps (`define_pdn_grid -pins {met5}`); with pins present, `-source_type` made no difference. Both PSM and chip-tdl hold every met5 pin node at 1.8 V. **Not the cause**; the earlier "bumps vs pins" suspicion was wrong. |
| wire and via resistance | identical per layer: met1 0.3516, met4 0.03152, met5 0.01836 Ω/µm; vias 0.9 / 0.8422 / 0.09416 / 0.0058 Ω. **Not the cause.** |
| currents (chip-tdl's vs PSM's sinks, incl. the macro current chip-tdl omits: 0.111 mA per CIM, which PSM attaches at met4) | worst-drop ratio unchanged to 4 decimals. **Not the cause** of the worst-drop gap, though the totals differ by the macro current. |
| met2/met3 via-stack stubs (0.78 µm) in chip-tdl | no effect. |
| li1 terminal bridging in PSM | none (duplicate connections sit at the same point). |
| **via positions** | **the cause.** PSM does not create a lower-layer node at a via. It attaches the via to an existing nearby node on the lower layer: met1-met2 vias go to the nearest met1 cell-pin tap (for example, the via at x = 335.80 is attached at 334.42), and met4-met5 vias go to the nearest met3-met4 stack node, up to 2.72 µm away. chip-tdl puts each via at its DEF position. Moving every snapped via in PSM's own network back to its true position (splitting the wire piece; 957–1,191 vias per run) brings the ratio from 0.965–1.131 to **0.989–1.016**. |

The sign varies because the error depends on which side of a hotspot the snapped node lies. On dr_k0_p0 the worst
node is a clock buffer (22 µA) on a met1 rail between two stacks; PSM's snap moves one stack 1.38 µm closer, which
gives a 6% lower drop.

**Unexplained residual:** ±1.6%. A likely source is current placement (pin position vs cell centre), but it has not
been tested.

**Agreed model for v2 and strap-removal labels.** chip-tdl solves **PSM's exported network** (`pg_VDD.sp`) exactly.
That uses the same sources (the netlist's `V` lines), the same nodes, the same via attachment and the same sinks,
so labels match PSM by construction and the source model is not re-derived on either side. Each export records
which sources PSM used (pins, BUMPS or FULL).

PSM's via snapping is a discretisation of PSM itself, and it is recorded as such. The physically placed model is
chip-tdl's v1 one.

## Node-by-node check on two v1 runs (added 2026-11-29)
The two runs are dr_k4_p1 (chip-tdl/PSM 1.131) and dr_k0_p0 (1.060).
- **Method.** chip-tdl's saved network (`data/pdn/macro-dose__<run>.npz`, read-only) is matched against PSM's
  exported `pg_VDD.sp` by (layer, x, y). Scripts: `scripts/pdn_mismatch/nodewise.py`; output:
  `runs/farmshare/macro-dose/mismatch_nodewise.json`. No labels were changed.

| component | dr_k4_p1 | dr_k0_p0 | verdict |
|---|---|---|---|
| source nodes | chip 419, PSM 1,026, 152 in common; **every met5 node is a source in both** (1.8 V) | chip 399, PSM 1,026, 152 common; same | same physics (met5 held at VDD in both). The set differs only because the models put nodes in different places (see vias). Not the cause |
| wire resistance (matched met1, met4 pieces) | 969 + 1,171 edges, max relative difference 2.6e-7 | 863 + 1,501, 2.6e-7 | identical; not the cause |
| via/contact resistance (matched vias, all 4 layers) | 0.9 / 0.8422 / 0.09416 / 0.0029 Ω, max difference 1e-16 | same | identical; not the cause |
| **via attachment** | met1-met2: 696 of 1,351 chip vias land elsewhere in PSM (lower end moved, median 0.92 µm, max 1.61 µm). met4-met5: 351 of 381 moved 2.72 µm | met1-met2: 755 of 1,881 (0.92 / 1.61 µm). met4-met5: 361 of 361 (2.72 µm) | **the cause** |
| current total | PSM 2.394 mA, chip 1.948 mA: the 0.446 mA difference is the four CIM macros (chip-tdl omits them) | 1.4786 mA in both | worst-drop ratio unchanged (1.1306 → 1.1306 with the macro current added) |
| current attachment | 55% of chip-tdl's current sits on nodes PSM also uses; there the per-node difference is 19% of the total. PSM attaches at the pin position (ITerm node, then 1 mΩ to met1) | 48%; 22% | different per node, but swapping in PSM's sinks moves the worst-drop ratio by ≤ 0.0002. Not the cause |
| worst node | chip-tdl's worst node (met1 at 272.32, 236.64) has no PSM node; PSM's worst is the ITerm at 276.92, 236.64 | chip met1 (327.06, 340.00): chip 70.22 µV, PSM 66.22 µV at the same node | |
| **after moving PSM's vias back to their DEF positions** | chip/PSM 1.131 → **0.994** | 1.060 → **1.002** | confirms via attachment |

**Conclusion.** The v1 mismatch comes from via attachment in PSM, not from bumps, sources, resistances or current
attachment. This matches the factor-swap result above.
- Once the vias are moved back, about ±0.6% remains on these two runs (±1.6% over all 12).
- That remainder is consistent with the per-node current-attachment differences. It has not been isolated further.
