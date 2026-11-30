# Die Studio, next phase: harder exploration, stronger congestion ML, macros, navigation (plan, revision 2)

Supersedes the Phase 1-7 plan (`2026-11-26-die-studio-plan.md`, kept for its Handoffs). Phase 0 audit:
`docs/research/2026-11-27-next-phase-audit.md`. Pre-registrations, each with Amendment 1:
`docs/research/2026-11-27-accelerator-v2-preregistration.md` (Phase 1) and
`docs/research/2026-11-27-congestion-v2-preregistration.md` (Phase 3). Label code read:
`docs/research/2026-11-27-congestion-label-code-read.md`.

Revision 2 (2026-11-27) follows a methods and cost review. It moves flow runs off GitHub-hosted runners, sizes the
studies at 10 seeds with paired tests, fixes the congestion label, and puts infrastructure and amendments before any
pilot. Facts below marked *(review)* come from that review and were not re-checked here; everything else was checked
against the pinned image, the source code or official docs in this session.

Rules on top of CLAUDE.md: pre-register before running, changes by dated amendment; at least 10 seeds for exploration
claims, exact or permutation tests, a fixed claim order or Holm within a study, effect sizes with intervals; ML splits
hold out whole design families, with family-level (cluster) uncertainty; every study reports CPU or runner minutes,
run counts and refusals; no external services or paid APIs without consent (the LLM proposer stays behind a flag,
default off); licences read before use; ask before pushing, making anything public, or spending money.

## Compute venue

The work needs about 23,000 two-core-minute equivalents (table below). The question is where, not whether.

| option | cost for this plan | status |
|---|---|---|
| **Stanford FarmShare** (Slurm array jobs running the pinned image under Apptainer) | $0 | **chosen**; checks passed 2026-11-27 (below) |
| AWS spot VM as a self-hosted Actions runner (8 vCPU, four 2-thread jobs) | about $12 plus disk *(review)* | fallback; needs your spend approval |
| GitHub-hosted runners, paid | about $132 at $0.006/min *(review)* | fallback |
| Public repository, hosted runners | $0 compute; storage still billed | your call only; not planned |
| Spread over Pro's included minutes | $0, about 8 months | too slow |

**FarmShare, checked in its public docs:** intended for "coursework and unsponsored research" (this project is
unsponsored; sponsored research is excluded); Apptainer is a module and `apptainer pull` from Docker Hub is supported;
home quota 50 GB; scratch at `/scratch/users/$USER`, files untouched for 90 days are purged, quota not stated.
**Checked on a login node (2026-11-27, `rice-02`):**
- QoS `normal`: 128 running jobs, 512 CPUs (and 1 GPU) per user, 1,024 submitted jobs; partition `normal` wall limit
  2 days (20+ nodes, 64+ cores, ~190 GB each). QoS `long`: 7 days, 128 CPUs. `dev`: 8 hours, 8 CPUs.
- Apptainer 1.4.4 (`module load apptainer` in a login shell).
- Compute nodes have outbound internet: from a `normal` job on `wheat-08`, GitHub answered HTTP 200 and the Docker Hub
  registry 401 (the normal unauthenticated reply).
- Scratch `/scratch/users`: 111 TB shared, 24 TB free; home 195 TB shared, per-user 50 GB per the docs.
- Consequence: an 8x8 INT16 run fits the 2-day wall limit easily, and one study round (6 points) or a whole seed
  batch can run at once; the binding limit is our own scheduling, not FarmShare's.
- Test pull of the pinned image into a SIF: passed (Handoffs, revision 3).

**Pattern:** a Slurm array job per study round, one task per point, each running `die run` inside the SIF with
`NUM_CORES=2`, writing the same run folders and manifests as the Actions batch runner; a small sync step copies slim
records back. No long-lived service on a login node. The laptop orchestrates and analyses only (the image is x86 and
the disk has 12 GB free). GitHub-hosted runners stay for CI and small validation batches, capped around 1,500 minutes a
month.

**Storage.** Pro includes 1 GB of Actions artifact storage *(review; the plan earlier assumed 2 GB)*. Full-run
artifacts on Actions are kept 1-3 days; slim records (manifest, reports, `features.npz`, gzipped final DEF/V/SPEF) are
kept indefinitely in the repo or a dataset store; on FarmShare, full run folders live in scratch under the disk guard.

## Decisions needed

1. ~~FarmShare checks~~ done 2026-11-27 (Compute venue). Access is through an SSH session the user opens (SUNet and
   Duo); the agent reuses it via SSH connection sharing and never handles credentials.
2. **New dependencies** (main session only, licences recorded first): BoTorch v0.18.1 (MIT, checked) with PyTorch;
   scikit-learn; Playwright (dev, using the installed Chrome); TanStack Router, Table and Virtual, cmdk, Zod (frontend).
3. **Space size.** Section 1 of the Phase 1 pre-registration is still the reduced space C (sizes to 6x6, INT4/INT8).
   With free compute, 8x8 and INT16 become affordable, but an 8x8 INT16 run may exceed FarmShare's normal wall time;
   recommendation: run C as pre-registered, then the larger sizes as a separate, smaller study.

## Cost (two-core-minute equivalents)

Per-run times are measured where available (audit section 3) and modelled otherwise; ranges about -40% / +60%.

| phase | runs | minutes |
|---|---|---|
| 5 infrastructure and knob pilot | about 60 small runs | 500 |
| 1 pilot (48 random points) and noise floor (10 configurations x 3) | 78 | 400 |
| 1 studies: 10 seeds x (12 shared + 5 arms x 36) | 1,920 | 11,500 |
| 2 multi-fidelity: 2 arms x 10 seeds x 36 (Phase 1's shared batches reused) | 720 | 3,000 |
| 3 congestion data: example designs x 12 settings, to route (Phase 1 runs reused) | about 60 | 1,000 |
| 4 macros: integration, then 3 placers x 5 seeds x 16 (RL stretch extra 1,200) | about 250 | 5,000 |
| 6 frontend | 0 | 0 |
| **total** | | **about 21,400 (22,600 with RL)** |

## Runtime knobs: guilty until a pilot clears them

All exist in the pinned flow's `variables.yaml`. `NUM_CORES=2` whenever jobs share a node (OpenROAD does not limit
itself across jobs). Candidates to cut time: `DETAILED_ROUTE_END_ITERATION`, `SKIP_REPORT_METRICS`, and
`SYNTH_NETLIST_FILES` with `CACHED_REPORTS` (synthesis reuse; mainly pays off in Phase 3's fixed-design sweeps, since
ABC is timing-driven and Phase 1's clock is continuous). A knob is admitted only if, on a small set of configurations
run with and without it, the gate verdict and objectives are identical and the label maps match within the measured
noise floor; `SKIP_REPORT_METRICS` also needs a check that the gate does not read its output. Knobs that change the
layout (`TNS_END_PERCENT`, `SKIP_LAST_GASP`, `ROUTING_LAYER_ADJUSTMENT`, non-routability-driven placement) are either
part of one fixed recipe for the whole dataset or not used. `WRITE_ODB_AND_SDC_EACH_STAGE` stays at its default:
Phase 3 needs `3_place.odb`.

DRC/LVS deferral (only for points that would enter the final front) is the largest single saving (KLayout LVS was half
the 8x8 run) but changes what "admitted" means during a study; it is not in the pre-registration and is not used for
Phase 1 unless added by amendment before the pilot.

## Order

1. **Phase 5a** (infrastructure first): `die run --json` structured stage lines; a Slurm/Apptainer executor beside the
   Actions batch runner, producing identical manifests; slim records with features computed where the run happens;
   `3_place.def` export and the GR label grid saved right after `5_1_grt`; failure taxonomy (infrastructure failures
   re-run, never counted); resumable studies with provenance; the knob pilot; tests listed in Phase 5 below.
2. **Amendments are done** (this revision). Then the **Phase 1 pilot** and **Phase 6a** (URLs, palette) in parallel
   lanes.
3. Phase 1 studies, then Phase 3, then Phase 2, then Phase 4; Phase 6b alongside.

Lanes (git worktrees): exploration (1-2), ML (3), macros (4), infrastructure (5), frontend (6). Only the main session
changes `backend/model/` (new: Study, Point and refusal-code types for deep links) or adds dependencies.

## Phase 1: accelerator v2

Space, objectives, pilot and reference-point rule as in the pre-registration; arms, seeds, shared initial batch, tests
and claim order as in its Amendment 1 (10 seeds, 12 shared evaluations, paired exact sign-flip tests on log
hypervolume regret, fixed sequence H1 qLogNEHVI > random, H2 cost-aware BO faster to 90% of HV* than qLogNEHVI, H3
qLogNEHVI > AutoTuner). Generator work: output-stationary dataflow, INT4/INT8/INT16, 0-2 PE pipeline stages, 6x6 and
8x8, each bit-exact against its cycle model; designs generated where the run happens, with generator version and design
hash in the manifest. Knobs added: `MAX_ROUTING_LAYER`, `ABC_AREA`.

## Phase 2: multi-fidelity exploration

Fidelities: synthesis; placement plus global-route estimate; full flow. Their runtime and correlation with final
metrics come from Phase 1 runs at no extra cost. Two live arms, 10 seeds, same shared initial batches: multi-fidelity
BO (successive-halving screen first) and BO with the congestion filter; the filter threshold is chosen on Phase 1 seeds
1-3 by replay and frozen. Acceptance: at least 30% fewer CPU-minutes to reach 90% of HV*, false skips at most 5%. Its
own pre-registration is written before its runs.

## Phase 3: congestion prediction

As in the pre-registration and its Amendment 1: GR label primary (global-route demand/capacity after `5_1_grt`, H/V,
max), DR usage label secondary; features at `3_place` and final placement; families aes, jpeg, riscv32i, accelerator
(gcd and ibex only once licences are read), fallback splits fixed; cluster bootstrap, macro-averaged per family;
non-inferiority to scaled RUDY and GBDT primary, superiority secondary; stability and skip-routing decision-curve
analyses. CircuitNet only as a reproduction check, not as training data.

## Phase 4: macros

`sky130ram` OpenRAM SRAMs from the pinned image after their licence is read (otherwise a black-box macro tagged
`estimate`); buffers selectable as flop register files or SRAM; one SRAM design through DRC and LVS; macro placement:
RTL-MP, simulated annealing, small RL (stretch), equal budget, reward from post-route wirelength, overflow and WNS, its
own pre-registration first; export routed macro runs in chip-tdl's label format (no changes to chip-tdl).

## Phase 5: infrastructure (remaining after 5a)

Parallel execution measured (wall time vs CPU-minutes); caching of the image (SIF) and synthesis; tests: hypervolume
against an independent implementation (plus the audit's Monte Carlo check), reference-point scaling, the exact tests
and the fixed-sequence procedure, the cluster bootstrap, multi-fidelity decisions, split leakage by family and design
hash, batch and Slurm recovery from a failed or pre-empted run.

## Phase 6: navigation and UX

- **Router:** TanStack Router: every object (project, design, study, point, run, stage, artifact, model) has a typed,
  validated URL (Zod schemas for search params); short links via `stripSearchParams`; filters and selections live in
  the URL.
- **Layout deep links:** the viewer's camera is controlled state (target and zoom in design units), so a link
  reproduces the view; pans update the URL with `replace`, selections with `push`.
- **Runs table:** TanStack Table with TanStack Virtual (fixed row heights), filterable and groupable, with checkbox
  selection feeding Compare.
- **Command palette:** cmdk over designs, studies, runs, cells, nets and docs; past a few thousand items, own filtering
  and virtualisation.
- **Sidebar:** tree pattern (WAI-ARIA) to Project > Design > Study only; runs and points are reached from tables.
- **Study view, run view, models view, generated results notes:** as before.
- **Budgets:** Core Web Vitals on the production build: LCP <= 2.5 s (local goal 2 s), INP <= 200 ms, CLS <= 0.1;
  Layout 3D at 60 fps on ws8x8; tables virtualised above 1,000 rows.
- **Acceptance:** study to a point's routed layout in at most 3 clicks (today 4-5 plus two manual look-ups); every
  view reachable by URL and palette; Playwright tests load each view and compare screenshots
  (`toHaveScreenshot`, `maxDiffPixelRatio`) with WebGL canvases masked and the viewers tested through exposed state;
  a recording of study to point to run to layout.

## Handoffs

### Phase 0 (2026-11-27): audit and plan
- Reproduced mac8-bo and ws-bo-s3 from their run manifests (0 differences) and every five-seed summary and p-value in
  the results doc; hypervolume agrees with a Monte Carlo estimate.
- Probe run 46089881613 (4 runner minutes): AutoTuner present as source only; `sky130ram` has four OpenRAM SRAMs
  with GDS/LEF/Liberty/LVS netlists; `MAX_ROUTING_LAYER` and `ABC_AREA` exist; aes/jpeg BSD-style, riscv32i
  Apache-2.0, gcd and ibex licences unread.
- No existing run kept `3_place`; Phase 5a adds the export before any Phase 1 run.
- Navigation baseline: 4-5 clicks plus two manual look-ups from a study to a layout, no URLs.
- Next: user decisions 1-4 above, then Phase 5a.

### Phase 0, revision 2 (2026-11-27): venue, statistics and label fixed before any run
- Congestion label settled by reading OpenROAD at the pinned commit (`93e80ffb`): the "Routing" heatmap is
  global-routing congestion (max H/V usage/capacity, written by grt) even when dumped after detailed routing. Erratum
  added to the first-results note; label description corrected in code and `congestion.json`; numbers unchanged.
- Power re-simulated: at n = 5 a paired test can never pass Holm's first step; 10 paired seeds give 90% power at a
  moderate effect (A12 ~ 0.76) at alpha 0.05. Phase 1 Amendment 1: 10 seeds, 12 shared initial evaluations, paired
  exact sign-flip tests on log hypervolume regret, fixed claim sequence, A12 and Hodges-Lehmann intervals, minimum
  effect A12 0.71; reference-point scalings become a robustness table.
- AutoTuner at the pinned ORFS commit: HyperOpt TPE, seed 42, `points_to_evaluate` supported; its default score is
  effective clock period only (power and area ignored); the weighted PPA score exists only in `ppa-improv` mode.
- BoTorch v0.18.1 (MIT) has `qLogNoisyExpectedHypervolumeImprovement`, `qLogNParEGO`, `MixedSingleTaskGP` and a
  mixed-space optimiser.
- Phase 3 Amendment 1: GR label primary and DR usage label secondary, both built in our code; family-level cluster
  bootstrap and macro-averaging; non-inferiority primary; fallback splits written; stability and skip-routing
  analyses; CircuitNet only as a reproduction check.
- Compute: FarmShare recommended ($0; Apptainer available; unsponsored research allowed per its docs); Slurm limits,
  wall time and compute-node internet to be checked on a login node. AWS spot runner as fallback.
- Next: user runs the FarmShare checks (or approves the AWS fallback) and approves the dependencies; then Phase 5a.

### Phase 0, revision 3 (2026-11-27): FarmShare confirmed
- Limits measured on a login node: 128 jobs / 512 CPUs per user on `normal`, 2-day wall limit, Apptainer 1.4.4,
  compute nodes reach GitHub and Docker Hub. FarmShare is the compute venue; the AWS fallback is not needed.
- Pinned image pulled by digest into `/scratch/users/$USER/die-studio/sif/orfs-b7be8a1b.sif` (1.5 GB, 13 min in a
  4-core `normal` job). Inside it: the image's Docker PATH carries over; `openroad` and `yosys` are on PATH after
  `source /OpenROAD-flow-scripts/env.sh` (Yosys 0.68+post; `openroad -version` prints "unknown", as in Docker);
  KLayout is the Python package under `/opt/orfs-python`. Slurm batch scripts must be `#!/bin/bash -l` for
  `module load apptainer`. Equivalence with the Actions runner is shown in 5a by one design run on both with
  identical manifests.
- Next: dependency approval, then Phase 5a (Slurm/Apptainer executor first).

### Phase 5a (2026-11-27): FarmShare executor validated on mac8
- Built: `ApptainerExecutor`; `backend/flow/slurm.py` (code sync, venv, one array job per batch, `sacct` accounting,
  slim fetch) and `die fs-run`; `die run --json` events; `batch_runner` per item (Slurm task) or whole batch (Actions);
  failure taxonomy `backend/flow/failures.py` (admitted / refused / infra; infra re-run at the same point up to 3
  times, never counted, never in the budget or the proposer); `place_def` and `gr_label` stages (optional) writing
  the `3_place` DEF and maps and the GR label grids after `5_1_grt`; slim records (`slim/`: gzipped final
  DEF/V/SPEF and `3_place.def`, `features.npz` of tool maps); studies take `--venue farmshare` and resume a
  submitted round from its Slurm job; `backend/flow/compare_runs.py`. 17 new tests.
- **Equivalence:** mac8 at default settings, 2 CPUs, on FarmShare twice (job 2033097, nodes wheat-01 and barley-02)
  against Actions run 45936362054: all 389 shared metrics identical in all three pairs, same gate verdict (admitted),
  `6_final.def` byte-identical apart from its date line, `features.npz` identical across the two FarmShare runs.
  Wall time differs by node (3.9 vs 17.8 min for the same run), so cost is reported in CPU-minutes from `sacct`.
- **Label export:** the post-`5_1_grt` grid equals the `6_final.odb` Routing map exactly (closes the question in the
  code-read note). The first export dumped one cached map seven times; fixed with `gui::set_heatmap Routing rebuild`
  (`docs/solutions/2026-11-27-heatmap-settings-need-rebuild.md`). Usage/Capacity dumps are normalised to their own
  maximum, so overflow is defined from the exact congestion ratios (Phase 3 pre-registration, Amendment 2).
- Scheduling: a 330-minute task limit waited behind other users (backfill estimate +5 h); 60 minutes started at
  once. Studies keep 330 (the pre-registered 300-minute budget); a task killed by its limit is `job_timeout` (infra).
- **Not done in 5a:** the runtime-knob pilot. With free compute the knobs matter less (mac8 route was 148 s of about
  230 s); it moves to the start of the Phase 1 pilot, where it costs one extra small batch.
- Next: Phase 1 pilot (48 random points, seed 0) on FarmShare, and Phase 6a in parallel.

### Phase 1, part 1 (2026-11-28): accelerator v2 generator and space; pilot ready
- Decision 3 taken: the user confirmed space C as pre-registered (sizes to 6x6, INT4/INT8).
- `generators/systolic/v2.py` (Amaranth): weight- and output-stationary arrays, INT4/INT8/INT16, 0-2 PE pipeline
  stages; `model_v2.py` cycle models and schedules. The 48 space-C folders are committed as `designs/v2_*`
  (`python -m generators.systolic --v2-all`); all 48 are bit-exact against model and NumPy in simulation.
- Space `accv2` in `backend/explore/spaces.py` (categorical `levels` added to `Dim`); knobs `MAX_ROUTING_LAYER`
  (met3-met5) and `ABC_AREA` checked in the pinned ORFS and added to the allowlist. The reference point is NaN until
  the pilot fixes it; `die explore` refuses such a space except with `--pilot`.
- `die explore --minutes`: a short first-try Slurm limit; a `job_timeout` is re-run at 330 minutes (infrastructure,
  never counted).
- Pre-registration Amendment 2: generator definitions, pilot mechanics, `GRT_SEED` for the noise floor (the
  `_FR_GR_SEED` Amendment 1 named does not exist), no runtime knobs in Phase 1 (so no knob pilot).
- Next: run the pilot (needs an open FarmShare session), then the refusal-rate check and the reference point
  amendment.

### Side task (2026-11-29): macro-dose v2 for chip-tdl, approved with conditions
- Design note: `docs/research/2026-11-29-macro-dose-v2-design.md`. The user approved the 39-run set with conditions:
  - fix the v1 source-model mismatch before calibration, and agree the source model with chip-tdl;
  - report each arm's b1 range (they must overlap) before the main runs;
  - every arm (b) cut must be DRC-clean and leave the grid connected, recorded per run;
  - activity from RTL simulation is labelled estimate, with annotation coverage recorded;
  - stop after calibration and show the IR drop, the PDN, the clock and the b1 coverage.
- **FarmShare use.** The user decided that FarmShare's published policy (unsponsored research allowed) is
  sufficient; Stanford Research Computing was not asked separately.
- **SRAM.** The image's `sky130ram` macros were generated inside ORFS (2021), not taken from VLSIDA, so they are not
  used. VLSIDA's `sky130_sram_1kbyte_1rw1r_32x256_8` (Apache-2.0) was downloaded and blob-verified to
  `macros/vlsida/`.

### Freeze (2026-11-30): app shipped, jobs left running
- **Shipped (Phase 6 core).** Commit 62311fe.
  - TanStack Router gives stable URLs for designs, studies, points, runs and run tabs, with breadcrumbs.
    Reload, Back and Forward work.
  - Runs table: searchable, sortable, filterable and virtualised, with its state in the URL.
  - Run page: a summary card (PPA with fidelity tags, gate outcome including `label_only` and `lvs_unsigned`),
    then tabs. Layout 2D, Layout 3D, Timing, Power and Logs, plus Floorplan, Waves, Dataflow, Engines and Stacked 3D.
  - ⌘K palette over pages, designs, studies, runs and research notes.
  - Research page, which highlights the via-snapping limitation.
  - Playwright smoke test (`frontend/e2e/smoke.spec.ts`, 28 tests, all passing) with screenshots and a GIF of study
    → point → run → layout (3 clicks), in `docs/handoff/tonight/`.
- **API fixes found by the smoke test.**
  - `/api/explore/studies` returned 500 on NaN objectives; they are now sent as null.
  - `/api/accel/compare` returned 500 on non-array generators.
- **Added after the freeze (user: "continue, make the best app").**
  - Compare runs: tick 2–8 runs in the runs table (selection kept in the URL), then `/compare?runs=…`. It shows
    side-by-side metrics with fidelity tags, the change from the baseline, the best value where better is defined,
    and all metrics behind a toggle.
  - New run page (`/runs/new`, also from each design page): the job launcher restored, with a live log and a link to
    the new run.
  - Study page: an SVG scatter of admitted points on any two objectives. Front and dominated points have their own
    colour and shape (palette checked with the dataviz validator). Hover shows values; a click opens the point.
  - Layout 2D: the camera (centre, scale) and the overlay live in the URL (replace, not push), so a link reproduces
    the view.
  - Smoke test: 33 tests, all passing.
- **Still not built.** The sidebar tree, the models view, Core Web Vitals measurement, pixel-diff screenshot
  comparisons, and a camera link for Layout 3D.

## Pending after freeze
1. **Done (2026-11-30).** `runs/github` → `farmshare:/scratch/users/shasami/die-studio/backup/runs/github`.
   - Verified: 82,482 files, an identical file list, all sha256 matching, the same 621 run names. 11,468 copy
     artifacts (macOS `._*` files and one rsync temp file) were removed from the backup first.
   - The local copy is deleted. The path is in chip-tdl's message file.
2. **Done.** Job 2041901: all 30 GitHub runs exported (array4x4 rerun as job 2043294 after a stuck NFS copy).
3. **Done.** The 48 strap-removal runs: `runs/farmshare/strap-cut-v2/strap_removal_48.csv`.
   - All are DRC-clean and connected.
   - β₁ is 6 per segment in the segment variant and 0 in every whole-strap run.
   - The bump-model set is collected. The exports are listed in chip-tdl's message file, section 6.
4. **chip-tdl's `2026-11-30-summary.md`.** Copy it into `docs/research/external/` once its path arrives. The
   Research page lists it automatically.
5. **Mac disk.** 15 GB free after `runs/github` was moved.
6. **Deploy.** Not deployed. The options are with the user.
7. **Earlier items, unchanged.**
   - arm (b) waits for chip-tdl's D3, then the 39-run main set;
   - activity pilot (not approved);
   - Phase 1 noise floor;
   - Phase 6a remainder (the cut list above);
   - black-box SRAM LVS (backlog);
   - `pdn.npz` / `node_voltage.npz` for the new exports, derived at collection.

## Backlog
- **(low) Black-box SRAM LVS.** Compare the top level and the SRAM's pins with the macro black-boxed on both the
  layout and schematic sides, so SRAM runs get top-level LVS. Today they are recorded LVS-unsigned because the
  sky130hd deck cannot extract the bitcells' special devices (`docs/solutions/2026-11-29-sram-lvs-cdl-and-special-devices.md`).
  Added 2026-11-29 at the user's request.

#### Handoff 2026-11-30 (after freeze)
- chip-tdl's freeze summary is copied to `docs/research/external/chip-tdl-2026-11-30-summary.md` and listed on the Research page.
- Private Vercel preview (front end only, no data): https://die-studio-preview-mxt14iv6r-samishanzas-projects.vercel.app (Vercel login required).
  The first deploy briefly went to a public production alias with code only and no data. The alias is removed; see `docs/solutions/vercel-first-deploy-is-production.md`.
- Preview with data (2026-11-30, approved): https://die-studio-preview-g3b6i2n4a-samishanzas-projects.vercel.app (Vercel login).
  - A read-only snapshot of the local API covers all 468 local runs, the studies and the research notes.
  - Full layouts are included for 5 runs (ws4x4 ×2, dr_k0_p0, dr_k2_p1, dr_k4_p2). Only 15 local runs have a layout at all.
  - About 116 MB gzipped. Rebuild it with `scripts/snapshot_preview.py`, then `VITE_SNAPSHOT=1 vite build`, then `vercel deploy --target=preview`.
- CI was red from 2026-11-29 to 2026-11-30 because scipy was not declared. Now fixed (446718e).
