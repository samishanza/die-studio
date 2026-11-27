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
