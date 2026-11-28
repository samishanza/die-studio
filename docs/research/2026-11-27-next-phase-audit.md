# Next phase, Phase 0 audit (2026-11-27)

What was checked before planning Phases 1-6: whether the saved results reproduce, what the pinned image actually
contains, what runs cost, and how hard it is to navigate the app today. Plan: `docs/plans/2026-11-27-next-phase-plan.md`.

## 1. Results reproduce from their saved data

Script: rebuild a study by re-reading every point's objectives and gate verdict from its run's `manifest.json`
(`read_evaluation`), then recompute the hypervolume curve.

| study | points | manifests found | points differing from the study JSON | hypervolume after 6 / 12 / 18 / 24 | results doc |
|---|---|---|---|---|---|
| mac8-bo (seed 1) | 24 | 24 | 0 | 0.353 / 0.372 / 0.378 / 0.379 | 0.353 / 0.372 / 0.378 / 0.379 |
| ws-bo-s3 | 24 | 24 | 0 | 0.573 / 0.584 / 0.625 / 0.652 | 0.652 |

Five-seed summaries recomputed from the study files, against `2026-11-27-dse-and-ml-first-results.md`:

| space, strategy | mean +- sd recomputed | in the doc | refused runs per study |
|---|---|---|---|
| mac8 BO | 0.3803 +- 0.0046 | same | 2.6 (doc 2.6) |
| mac8 random | 0.3687 +- 0.0135 | same | 5.6 (doc 5.6) |
| mac8 grid | 0.3293 +- 0.0307 | same | 6.2 (doc 6.2) |
| wsarray BO | 0.6405 +- 0.0081 | same | 0 |
| wsarray random | 0.6358 +- 0.0082 | same | 0 |

Exact Mann-Whitney p-values recomputed: mac8 BO > grid 0.004, BO > random 0.048, wsarray BO > random 0.345 (doc
0.35). All match.

The hypervolume code itself was checked against an independent Monte Carlo estimate (2 million uniform samples in
the reference box): mac8-bo 0.37921 exact vs 0.37893 +- 0.00067, ws-bo-s3 0.65201 vs 0.65151 +- 0.00066 (95%
intervals; differences 0.8 and 1.5 standard errors). A test against a reference implementation is still planned
(Phase 5).

## 2. What the pinned image contains (probe run 46089881613, read-only)

| item | finding | consequence |
|---|---|---|
| ORFS knobs | `MAX_ROUTING_LAYER`, `ABC_AREA` (default 0 = speed script), `RTLMP_*`, `SYNTH_HIERARCHICAL` exist in `variables.yaml` | routing-layer and synthesis-script settings are available as allowlisted knobs |
| AutoTuner | `tools/AutoTuner` present as source, `pyproject` version 0.0.1, BSD-3-Clause classifier; its requirements (Ray 2.60, Ax, Optuna, HyperOpt, ...) are **not installed**; image Python is 3.14.4 | needs a pip install per job; whether Ray supports Python 3.14 is unverified; it tunes ORFS flow parameters of one design with a single scalar score, so it cannot natively vary the generator (array size, dataflow, width) |
| SRAM macros | `platforms/sky130ram`: four OpenRAM SRAMs (1rw1r 44x64, 80x64, 64x256, 128x256, 8-bit words), each with GDS, LEF, TT Liberty, Verilog, LVS netlist; a `README.md`; no licence file in that folder | a real macro with layout, so DRC/LVS can run; licence not yet read (unverified) |
| example designs | `designs/sky130hd`: gcd, aes, ibex, jpeg, riscv32i, chameleon, microwatt | Phase 3 data sources |
| their licences | aes and jpeg: BSD-style licence from ASICs World Services (OpenCores sources); riscv32i: Apache-2.0; gcd: README states no licence ("derived from opencelerity.org"); ibex: sources are in `src/ibex_sv`, the probe looked in the wrong folder, so not read | gcd and ibex are **unverified** and cannot be used until a licence is read |

## 3. Cost basis

Actions use on this repo, 1-27 November (sum of run durations): 1,975 minutes (batch 1,640, flow 296, CI 35, probes
4). GitHub Pro includes 3,000 Linux minutes a month for private repositories, so about 1,000 remain until 1 December.
The billing API needs a token scope this session does not have; artifact storage use (Pro includes 2 GB) is
**unknown** and should be checked on the billing page.

Measured flow time per run (whole flow including DRC and LVS):

| design | median | notes |
|---|---|---|
| mac8 | 1.0 min | 360 runs |
| ws2x2 | 1.8 min | 88 runs |
| ws3x3 | 3.5 min | 95 runs |
| ws4x4 | 5.7 min | 63 runs (route 2.8, DRC 0.9, LVS 0.4 in one example) |
| ws8x8 | 62 min | one run: route 20.8, DRC 6.5, **KLayout LVS 31.4** |
| ws16x16 | 92 min | one run, DRC/LVS skipped |

Batch overhead (runner setup and image pull) is about 4 minutes per job. A run folder is 85 MB (4x4), 337 MB (8x8),
1 GB (16x16); `runs/` is 14 GB with 12 GB free on this Mac.

**No existing run kept its `3_place` placement**: the workflow does not upload `[1-5]_*.odb` and the batch runner
now deletes them. Placement-stage features (Phase 3) need a new export, and it must be in place before Phase 1's
runs, or those runs cannot serve as training data.

## 4. Navigation baseline

The app has no URLs: the current view and the selected run are React state. Reload returns to the Dashboard with no
run selected, the browser's Back button leaves the app, and no view can be linked to.

Where things are shown today:

| object | where | how it is picked |
|---|---|---|
| runs (601) | Dashboard table; detail panel with stages and logs below it | click a row; no search, filter or paging |
| one run's layout, timing, power, waves, floorplan, dataflow, fold | Layout 2D, Layout 3D, Timing, Power, Waves, Floorplan, Dataflow, Stacked 3D | only the run selected on the Dashboard ("Pick a run on the Dashboard") |
| one run's engine comparisons | Engines vs Tools | its own run dropdown |
| designs (latest run each), roofline, CIM estimates | Compare & Roofline | design dropdown |
| studies | Design Space only: space selector, hypervolume bands, statistics table, two projections | study filter on the evaluations table |
| points | Design Space projections (hover title shows settings, not the run) and evaluations table (run id as plain text) | not clickable |
| predictions | Design Space congestion table (aggregates per test design only); fold and CIM estimates | no per-run predicted heatmap anywhere; Layout 2D shows tool heatmaps only |

From a study to one of its points' routed layout today: open Design Space (1 click), pick the study in "Evaluations
of" (2; one more for the array space's selector), read the point's 29-character run id, open Dashboard (3), find
that id among 601 unsearchable rows (browser find), click 2D (4). **4-5 clicks plus two manual look-ups, and no
way back.** Phase 6 target: 3 clicks, every step a URL.

First paint of the app (Vite dev server, Chrome, this M2): 2.54 s; production build not yet measured.
