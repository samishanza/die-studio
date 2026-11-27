# Die Studio plan

Baseline: the Phase 0 commit. Each phase ends with its acceptance check, an update to Handoffs, and a summary to the
user. Do not start a phase until the previous one is accepted.

## Phase 0: scaffold and plan (this commit)
- CLAUDE.md, context, decisions, data flow, licences, this plan.
- Python package skeleton with the two rules every later phase depends on: the fidelity-tagged `Metric` and the disk
  guard, both tested.
- Frontend skeleton (files only; `npm install` waits for disk, about 300 MB).
- Docker compose file naming the candidate image; **not pulled** (disk and Docker blocker, decision D3).
- Acceptance: `pytest` passes; docs exist; disk check recorded.

## Phase 1: one design through the real flow
Blocked on D3 for stages after synthesis.
1. `designs/mac8/`: hand-written 8-bit MAC (SystemVerilog) + cocotb testbench against Python reference.
2. `backend/store/`: run folder + manifest writer (pydantic schema, never overwrites).
3. `backend/flow/`: one runner per stage, each a function `(run, inputs) -> StageResult`, calling tools through one
   executor interface (Docker or remote), with disk guard first.
4. Parsers needed for Phase 1 only: Yosys stat/JSON, OpenROAD metrics JSON and reports, OpenSTA report, Magic DRC
   count, Netgen LVS result. Each tested against a small real output saved under `tests/fixtures/`.
5. `die run designs/mac8` CLI.
- Acceptance: one run folder with a complete manifest; DRC- and LVS-clean; slack reported; metrics in the data model.

## Phase 2: backend, dashboard, Layout2D
FastAPI routes (projects, runs, artifacts), worker pool, WebSocket logs; dashboard of runs; WebGL2 2D layout of the
routed MAC (DEF/GDS) with layer toggles and click-to-inspect.
- Acceptance: start a run from the browser and watch it finish live.

## Phase 3: Layout3D, heatmaps, flythrough, waves
Instanced meshes, LOD, frustum culling; SKY130 layer stack; heatmaps (density, congestion, slack, power, IR if
available); critical-path flythrough; VCD viewer.
- Acceptance: 60 fps on MAC and a 4x4 array (measured, on this M2); flythrough works; heatmaps match reports.

## Phase 4: accelerator kit
Amaranth systolic-array generator (weight-stationary first); bit-exact GEMM cocotb tests vs NumPy; conv and attention
mapped to GEMM tiles; roofline view; VCD-driven dataflow animation; Compare across sizes.
- Acceptance: 4x4, 8x8, 16x16 close timing at some clock; PPA plotted with fidelity tags.
- Risk: 16x16 on emulated amd64 with 8 GB RAM may not finish locally; D3 option 2 avoids this.

## Phase 5: educational engines
Placer, router, STA, power, then synthesis mini-engine; each with Compare view, animation, agreement test (STA within
5% of OpenSTA WNS). Write `docs/research/<date>-engines-vs-tools.md`.

## Phase 6: explorer and ML
Gate + Pareto explorer (grid, random, Bayesian optimisation first; LLM proposer only as a comparison); hypergraph
congestion predictor with ablation; RL macro placement (stretch) against OpenROAD's macro placer and annealing.
Optionally ASAP7. Write `docs/research/<date>-dse-and-ml-first-results.md`.

## Phase 7 (stretch): emerging devices and 3D integration
CIM macro as abstract LEF + Liberty, tagged `estimate`; two-tier stacked view.

## Open questions for the user
None open. Answered 2026-11-26: D3 delegated (GitHub-hosted runner), Python 3.11 via uv, private repo
`samishanza/die-studio`.

## Handoffs
### Phase 0 (2026-11-26)
- Done: repo at `~/die-studio`, docs, licences, plan, `backend/model/metric.py`, `backend/store/diskguard.py`, tests,
  frontend and docker skeletons.
- Measured: 4.6 GB free on /System/Volumes/Data; Docker absent; M2, 8 GB RAM; image amd64-only.
- Not done: image pull (refused by disk guard: needs about 25 GB, have 4.6 GB); `npm install`; pre-commit install (not
  on this machine).
- Next: user answers the three open questions, then Phase 1.

### Phase 1, part 1 (2026-11-26): everything that needs no tools
- Done: `designs/mac8/` (Verilog MAC with a 20-bit wrapping accumulator, SDC at 50 MHz, ORFS `config.mk`,
  `design.json`, bit-exact Python reference, cocotb testbench with corner, wrap and random vectors);
  `backend/store/run.py` (run folders created exclusively, atomic manifest writes, finished manifests read-only);
  `backend/flow/` (Executor interface with Docker, remote-ssh and local back ends so D3 does not block code; stage
  runner with disk guard first, logs to files, parser failures recorded); `die check` and `die run` CLI with
  `--dry-run` and `--until`. 21 tests pass.
- Measured: `die run designs/mac8` refuses at 3.5 GB free (needs 25 GB) and creates no run folder.
- Not done, needs tools: running the cocotb testbench (no simulator here); parsers (they must be tested against real
  tool output saved in `tests/fixtures/`, none exists yet); verifying ORFS paths, `drc`/`lvs` target names and the
  `config.mk` variables against the pinned image (marked unverified in code).
- Next: once D3 is answered, run `die run designs/mac8 --until synth`, save the real reports as fixtures, write the
  Yosys and OpenROAD parsers against them, then continue stage by stage.

### Phase 1, part 2 (2026-11-26): remote runner
- Done: Python 3.11.18 venv via uv; `ci.yml` (ruff + pytest on push); `flow.yml` (frees runner disk, pulls the pinned
  image, probes its paths/tools/make targets into `runs/image-probe.txt`, runs `die run --executor docker`, uploads
  `runs/` as the `run` artifact); `die gh-run` dispatches it and downloads results to `runs/github/<id>/`.

### Phase 1, part 3 (2026-11-26): the real flow, end to end
- GitHub run 45929082863: image probe (ORFS at `/OpenROAD-flow-scripts/flow`; platforms include sky130hd; make
  targets synth, finish, gds, drc, lvs) and mac8 synthesis.
- GitHub run 45929574438: mac8 synth through lvs, every stage exit 0. 377 cells after synthesis, 1415 instances after
  finish (with fill and tap cells), 4077.66 um^2 cell area, 44.3% utilisation, setup WNS +10.448 ns and hold WNS
  +0.477 ns at 20 ns, TNS 0, 0 detailed-route DRC errors, 0 KLayout DRC markers, LVS match, 184.5 uW total power
  (OpenSTA, default activity). Routing took 75 s of the 96 s total.
- Parsers for synth, finish, DRC and LVS, each tested against these real outputs in `tests/fixtures/`. The gate
  (`backend/gate/gate.py`) admits the real mac8 and refuses on DRC, LVS, route DRC, negative slack, budget, and on
  any missing or non-signoff metric.
- cocotb testbench runs in CI (`sim` job, Icarus).
- Acceptance: met. GitHub run 45931284135 (`runs/github/45931284135/`), synth..lvs, gate admitted, manifest finished
  and read-only.
- Next: Phase 2 (FastAPI backend, run dashboard, WebGL2 Layout2D of the routed mac8), on user approval.

### Phase 2 (2026-11-26): backend, dashboard, Layout2D
- Backend (`backend/api/`): FastAPI on 127.0.0.1:8000. Runs list/detail with the gate verdict recomputed from
  recorded metrics (so a run that predates the gate shows "not admitted:incomplete", never "admitted"), stage logs
  as plain text, layout geometry, and a job pool (one at a time) that runs `die gh-run` / `die run --dry-run` and
  streams output over `/ws/jobs/{id}`. Inputs are validated against the known designs and stages; run ids resolve
  through the run index, so paths are never joined from the request.
- Geometry: own DEF reader (components, routed nets, vias) and GDS -> rectangles (gdstk read, rectilinear slab
  split; all 68,957 mac8 polygons are rectilinear) with the ORFS sky130hd layer map. mac8: 91,100 rectangles over
  31 layers, 1,415 instances sized from the cell outline layer (81/4), 539 nets; built in 0.6 s and cached under
  `runs/.cache/` (never inside a finished run).
- Frontend: Dashboard (start a run, live log, runs table with every metric shown with its fidelity tag, run detail
  with stages, tool versions and logs) and Layout2D (WebGL2, one instanced draw per layer; pan, zoom, layer toggles,
  cell outlines, click a cell or a wire to inspect it and highlight the whole net).
- Acceptance: met. Started GitHub run 45934262722 from the browser, watched it live, run 20261127T032949Z admitted
  with the same metrics as the previous run (the flow is deterministic for the same inputs).
- 41 Python tests (parsers and layout on real fixtures, API incl. path traversal and WebSocket streaming).
- Not done: frame-rate measurement (Phase 3 acceptance, with Layout3D); RTL editor and Floorplan views are listed for
  Phase 2 in `views/index.ts` but the plan's Phase 2 scope did not include them; they move to Phase 3.

### Phase 3 (2026-11-27): Layout3D, heatmaps, flythrough, waves (+ RTL editor, Floorplan)
- New flow stages: `sim` (cocotb + Icarus on the runner, VCD into the run folder; the gate refuses failed or empty
  simulations) and `extract` (`backend/flow/tcl/extract.tcl` in the ORFS image: OpenSTA paths as JSON and text,
  per-instance slack and power, power groups, PDNSim IR drop, and OpenROAD heatmaps Placement, Routing, RUDY, Power,
  IRDrop, Pin). Every step is wrapped in `catch`; all 13 succeed on this image.
- Layer heights: SKY130 metal stack from the PDK's own figure (`backend/pdk/sky130hd/stack.json`, source and
  derivation recorded); vias span the gaps between conductors.
- Views: Layout3D (one instanced draw per layer, custom shader, true-to-scale or exaggerated heights, frame-rate
  benchmark), heatmap and per-cell slack/power overlays in Layout2D (RUDY tagged `estimate`), Timing (10 worst setup
  or hold paths, pin table) with a critical-path flythrough in 3D, Waves (canvas VCD viewer), Power (groups and top
  cells), Floorplan (die, core, rows, IO pins, density), RTL editor (Monaco bundled locally, writes only files the
  design names).
- New design `designs/array4x4`: hand-written output-stationary 4x4 systolic array (stand-in for the Phase 4
  generator) with a cycle-accurate Python model; cocotb GEMM tests pass against the model and against A @ B.
- Acceptance:
  - 60 fps on this M2 (Chrome, 6 s orbit, every frame timed): mac8 62,644 boxes, mean 60.0 fps, 5th percentile
    56.5 fps; array4x4 1,148,001 boxes, mean 60.0 fps, 5th percentile 57.5 fps. The display refresh caps at 60.
  - Flythrough works (path drawn over the stack, camera above it, arrival time per pin).
  - Heatmaps match reports (tests): Power heatmap sums to the reported total (mac8 184.493 vs 184.499 uW; array
    3221.105 vs 3221.133 uW); Placement heatmap area equals stdcell area (4077.67 vs 4077.66; 73425.8 vs 73430.4
    um^2); IR-drop heatmap maximum equals the reported worst drop (76.643 uV); instance power sums to the total.
- array4x4 (GitHub run 45937713085): admitted; 25,027 instances, 73,430 um^2, 43.7% utilisation, setup WNS +9.79 ns,
  hold WNS +0.48 ns at 20 ns, 3.22 mW, 0 DRC, LVS match; route 469 s, whole flow about 11 min.
- Not done / caveats: power uses default switching activity, not the simulation VCD (RTL net names do not match the
  gate-level netlist; needs gate-level simulation); the flythrough tube joins pin positions and is not the routed
  wire; the Schematic view is still unbuilt (not in the Phase 3 plan); no LOD was needed at these sizes, so none
  was added (revisit for 16x16).
- 58 Python tests.

### Phase 4 (2026-11-27): accelerator kit
- Generator: `generators/systolic/` (Amaranth 0.5.10, weight-stationary `WSArray(rows, cols)`, cycle-accurate
  `WSModel`); `python -m generators.systolic --rows N --cols N` writes `designs/wsNxN/` (Verilog without local paths,
  SDC, ORFS config, cocotb GEMM test against NumPy). ws4x4, ws8x8, ws16x16 committed; a test fails if they drift.
- Mapping: `backend/accel/mapping.py` tiles GEMM over the array; conv (im2col) and attention (QK^T, AV) map to GEMMs;
  tiled results are exact against direct NumPy.
- Views: Compare & Roofline (every number tagged; roofline and fmax are `estimate`), Dataflow (per-PE values per
  cycle from the simulation VCD).
- Acceptance: met. All three close timing at 10 ns (100 MHz), OpenSTA after finish:

  | array | GitHub run | instances | cell area | setup / hold WNS | power | route | gate |
  |---|---|---|---|---|---|---|---|
  | 4x4 | 20261127T042851Z | 21,357 | 65,585 um^2 | +3.32 / +0.46 ns | 5.44 mW | - | admitted |
  | 8x8 | 20261127T042737Z | 91,183 | 280,597 um^2 | +3.45 / +0.45 ns | 21.8 mW | 1248 s | admitted |
  | 16x16 | 45949646942 | 388,497 | 1,187,700 um^2 | +3.59 / +0.45 ns | 85.2 mW | 4893 s | not admitted (DRC, LVS skipped) |

  16x16: 0 detailed-route DRC errors; KLayout DRC and LVS were skipped (`--skip drc,lvs`).
- Caveats: KLayout LVS scales badly on these arrays (27 s on 4x4, 1882 s on 8x8, single-threaded); 16x16 signoff
  needs KLayout compare tuning or a Netgen cross-check (future). The first 16x16 attempt hit the 1 h route timeout
  (now 4.5 h). Power uses default activity. fmax is an estimate from slack, not a re-run.
- 81 Python tests.

### Phase 5 (2026-11-27): educational engines
- Library data: sky130hd tt Liberty, merged LEF and tech LEF extracted from the pinned image by
  `.github/workflows/platform.yml`, vendored gzipped in `backend/pdk/sky130hd/` (Apache-2.0, recorded with SHA-256).
- Engines in `backend/engines/`: Liberty/netlist/SPEF/LEF readers; STA, power, placer, global router, synthesis
  (Yosys front end only, then our bit-blasting and cut mapping). `compare.py` runs each on a finished run and tags
  every number; results cached in `runs/.cache/<run>/engines/`. View: Engines vs Tools (one tab per engine, ours in
  orange beside the tool in blue, animations for placement and routing negotiation, synthesis area/slack plot).
- Acceptance: met. STA within 5% of OpenSTA WNS: worst difference 0.25% (setup) and 0.6% (hold) over mac8,
  array4x4, ws4x4, ws8x8, ws16x16. Power within 1.6% per group on four designs. Placer 1.21-1.23x OpenROAD HPWL,
  legal. Router within 1.6% of detailed-route wirelength. Synthesis bit-exact against reference models; ABC remains
  better on ws4x4. Full numbers: `docs/research/2026-11-27-engines-vs-tools.md`.
- Found and fixed: WSModel used the new weight on cycles with both load and en (hardware uses the old one).
- Caveats: placer limited to 20k cells and about 75 s at 5k cells; synthesis supports synchronous logic only
  (no async reset or latches); layer adjustment 0.5 is assumed, unverified against ORFS; 16x16 DRC/LVS still not run.
- 106 Python tests.

### Phase 6 (2026-11-27): explorer and ML
- Flow: per-run settings (`die run --set CLOCK_PERIOD=.. CORE_UTILIZATION=.. PLACE_DENSITY=..`, allowlisted and
  range-checked; clock period via an SDC copy in the run folder); `batch.yml` runs a list of settings on one
  runner; `die explore <study> --strategy grid|random|bo` runs a study round by round and resumes from its file.
- Explorer (`backend/explore/`): grid, random, ParEGO Bayesian optimisation with a slack-based feasibility model,
  exact hypervolume; the gate decides what counts. Congestion predictor (`backend/ml/`): HGNN vs MLP vs RUDY with
  a location ablation, NumPy only. View: Design Space (hypervolume per strategy, Pareto projections with refused
  points, evaluations, predictor table).
- Results (one seed): hypervolume after 24 mac8 runs: BO 0.379, random 0.363, grid 0.352; BO admitted 22/24 and
  found the fastest closing clock (6.49 ns). Congestion on unseen ws4x4/ws8x8: learned models r 0.42/0.32 vs RUDY
  0.32/0.28; HGNN = MLP within noise. Details: `docs/research/2026-11-27-dse-and-ml-first-results.md`.
- Not done: LLM proposer (no API key; needs the user's go-ahead), RL macro placement (no design has macros),
  ASAP7 (one PDK). Single seed per strategy.
- Cost: 13 batch runs, 138 runner minutes. 121 Python tests.

### Phase 6 follow-up (2026-11-27): five seeds per strategy
- Seeds 2-5 for grid (shifted lattice), random and BO: 48 batch jobs, 467 runner minutes. Final hypervolume BO
  0.380 +- 0.005, random 0.369 +- 0.014, grid 0.329 +- 0.031. BO > grid robustly (p = 0.004); BO > random only at
  the pre-set reference point (p = 0.048) and not when it moves; BO refuses fewer runs (p = 0.028). Exact
  Mann-Whitney in `backend/explore/stats.py`; bands and tests in the Design Space view.
- Fixed: transient `gh workflow run` failures now retry (one study stopped at round 2 and was resumed).

### Phase 7 (2026-11-27): CIM macro and two-tier view (stretch)
- `backend/cim/`: digital CIM functional model, standard-cell cost estimate from the SKY130 Liberty, abstract
  LEF/Liberty/Verilog; `python -m backend.cim` writes `designs/cim16x4` (macro + registered I/O). Estimates panel in
  Compare & Roofline.
- Through the real flow (GitHub run 45980869012): macro placed, PDN connected, routed with 0 DRC errors, setup
  +15.1 ns at 20 ns. Not admitted by construction (no macro layout for DRC/LVS); every metric of a run with an
  estimated macro is capped at `estimate` (`backend/store/macros.py`, at write and read time).
- `backend/geometry/fold3d.py` + Stacked 3D view: fold a routed layout into two face-to-face tiers; halves the
  footprint, 2-5% less wirelength, bonds counted per crossing net. Estimate.
- Fixed: CI sim check could never fail (negated grep under bash -e); netlist reader handles buses and
  concatenations; LEF shapes snapped to the 5 nm grid (DRT-0320).
- Notes: `docs/research/2026-11-27-cim-and-3d.md`. 135 Python tests.

### Phase 7 follow-up (2026-11-27): array size as a search variable; congestion retrained
- `wsarray` space (2x2-4x4 weight-stationary arrays x clock x utilisation x density; objectives ns/op at peak,
  power, area). Random vs BO, five seeds, 24 runs each: 240 runs, all admitted, about 1,050 runner minutes.
  BO 0.641 +- 0.008 vs random 0.636 +- 0.008, p = 0.35 (0.16-0.42 over other reference points): no difference.
  With no infeasible region, BO's feasibility model has nothing to do; it did find the fastest point (17% faster).
- Congestion predictor retrained with ws2x2 and ws3x3 runs (training capped at 60 runs per design), tested on all
  61 ws4x4 runs and ws8x8: r 0.48 / 0.44 vs 0.40 / 0.31 for the first training set on the same runs, RUDY
  0.32 / 0.28. HGNN still equals the MLP. The test is now an unseen size of a seen family; the stricter result is
  kept alongside in `explore/ml/congestion.json`.
- Fixed: runner disk filled after five ws4x4 flows (batch runner now prunes unuploaded intermediates, through the
  flow image since they are root-owned, never fatally); artifact downloads retry; Design Space summary compares
  only full-budget studies (the pilot had been counted as a seed) and counts a shared batch's minutes once.
- 141 Python tests.
