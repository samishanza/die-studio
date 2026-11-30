# PSM network export for GitHub runs: cim16x4 and a stratified sample (pre-registered)

Committed before any unit is selected. Later changes go in dated amendments below.

**Request (user, 2026-11-29).** Export OpenROAD's power network, the DEF via positions and the per-macro current on
FarmShare, in the format of `docs/formats/pdn-export.md`:
- cim16x4 first;
- then a stratified random sample of about 30 of the 549 GitHub units, with at least 3 per design and a seed that is
  fixed and recorded before selection.

The job is queued after Slurm job 2041877. Records stay on FarmShare until the Mac has 15 GB free.

## Population
- **The 549 units** are chip-tdl's v2 replication list, read without changes from `~/chip-tdl/data/v2/index.json`.
  - sha256 `dac8fd9bb28a16dcc39fc12f89af294c143fbc1a8f43a81c1a84c22d4b66c26c`.
  - It has 549 `units`, one per (design, settings).
- **The run exported** for each unit is the one its `def` path names (`runs/github/<gh run>/<run_id>/`).
- **Per design:** mac8 328, ws3x3 84, ws2x2 77, ws4x4 56; array4x4, ws8x8, ws16x16 and cim16x4 1 each.

## Selection rule
- **Seed:** `20261129`.
- **Strata:** one per design.
- **Single-unit designs** (array4x4, ws8x8, ws16x16, cim16x4): their one unit is taken. "At least 3 per design" can't
  be met for them, because each has only one layout. This limit is reported.
  - cim16x4 is exported first, as task 0.
- **Remaining 26 slots:** shared out across mac8, ws3x3, ws2x2 and ws4x4.
  1. Each design gets at least 3.
  2. A design whose proportional share is below 3 is fixed at 3.
  3. The rest are split in proportion to unit count by largest remainder.
  - Expected result: mac8 15, ws3x3 4, ws2x2 4, ws4x4 3. Total sample: 30.
- **Draw:** units in each stratum are sorted by `run`. Strata are taken in alphabetical order of design.
  `numpy.random.default_rng(20261129).choice(n, k, replace=False)` is called once per stratum, in that order, and the
  indices are sorted.
- **Implementation:** `backend/flow/github_export.py plan`. The plan, with the population's hash, is written to
  `runs/farmshare/github-export/plan.json`.

## Export
- **Method.** Each selected run is never edited.
  1. Its `orfs/` folder is copied, read from the FarmShare backup of `runs/github`, into a new run. That run's manifest
     has `parameters.ir_only_of` and `pg_sources`.
  2. Only `pg_export.tcl` runs, with the image the run was made with (`openroad/orfs@sha256:b7be8a1b`).
  3. The parent's settings are passed on the make command line, as in the original run.
- **Sources.** The GitHub runs had no bump file, so PSM's default applies: every met5 VDD node is held at VDD
  (`psm_default_bumps`). This is the source model of P2's labels.
- **Activity.** Default, as in the original run's die_extract: no VCD. Power is fidelity `estimate`.
- **Outputs.**
  - `die_pg/<BUMPS|FULL>/{pg_VDD.sp,inst_voltage.csv,branch_current.csv}`;
  - `die_pg/vias_VDD.csv` and `die_pg/macros.csv`;
  - `macro_current.csv`, from `pdn_export macro-current`.
  - `pdn.npz` and `node_voltage.npz` are derived at collection, as for the other sets.

## Amendments
(none)
