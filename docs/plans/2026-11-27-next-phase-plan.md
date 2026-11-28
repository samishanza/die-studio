# Die Studio, next phase: harder exploration, stronger congestion ML, macros, navigation (plan)

Supersedes the Phase 1-7 plan (`2026-11-26-die-studio-plan.md`, kept for its Handoffs). Phase 0 audit:
`docs/research/2026-11-27-next-phase-audit.md`. Pre-registrations: `docs/research/2026-11-27-accelerator-v2-preregistration.md`
(Phase 1), `docs/research/2026-11-27-congestion-v2-preregistration.md` (Phase 3).

Rules on top of CLAUDE.md: pre-register before running; at least 5 seeds, exact or permutation tests, Holm within a
study, every hypervolume claim re-checked over at least 5 scaled reference points; ML splits hold out whole design
families; every study reports runner minutes, run counts and refusals; no external services or paid APIs without
consent (the LLM proposer stays behind a flag, default off); licences read before use; ask before pushing, making
anything public, or spending more Actions minutes than the current monthly level.

## Decisions needed before Phase 1 runs

1. **Actions budget.** At the requested size the program needs roughly 70,000 runner minutes (table below); GitHub
   Pro includes 3,000 a month, about 1,000 of which remain in November. Options: (a) reduce the Phase 1 space, (b)
   defer DRC/LVS to front candidates, (c) pay for overage (list price about $0.006-0.008 a minute, to be checked on
   the billing page), (d) make the repository public (standard hosted runners are free for public repositories;
   your call, and I will not do it), (e) spread the work over several months of included minutes.
2. **Artifact storage.** Pro includes 2 GB of Actions storage; this month's uploads are well above that and current
   usage is unknown to me (needs the billing page). Proposed: keep full run artifacts 14 days (layouts fetched on
   demand within that window) and keep slim records (manifest, reports, features) in the repo or locally forever.
3. **AutoTuner as a baseline.** It is in the image as source only; its dependencies are not installed, the image's
   Python is 3.14 (Ray support unverified), and it tunes flow parameters of a single design against one scalar
   score. Proposed: use AutoTuner's own search algorithm and score, at the version in the pinned image, as a
   proposer inside our evaluation loop, labelled exactly that; if it cannot be installed, report it as not run.
4. **New dependencies** (main session only, licences recorded first): BoTorch (MIT) with PyTorch (BSD-3) for
   qNEHVI and the U-Net; scikit-learn (BSD-3) for gradient-boosted trees; Playwright (Apache-2.0) as a dev
   dependency using the installed Chrome. About 1 GB in `.venv` and `node_modules`; 12 GB free.

## Cost estimate (runner minutes)

Per-run times are from measured runs (audit section 3); anything not yet run is a model and marked so. Batch overhead
is taken as 10% once jobs are packed by predicted cost (Phase 5). Ranges are about -40% / +60%.

| phase | full spec | reduced spec (C) | basis |
|---|---|---|---|
| 5 infrastructure | 200 | 200 | a few small validation batches |
| 1 pilot (48 random points, to finish, no DRC/LVS) | 800 | 250 | modelled from ws2-8 times x width factor (INT4 0.4, INT16 4, unverified) |
| 1 studies (5 strategies x 5 seeds x 48 runs = 1,200 runs) | 46,000 (A) / 30,000 (B, deferred DRC/LVS) | 8,000 | mean modelled 35 min/run (A), 15.5 + front checks (B), 6 (C) |
| 2 multi-fidelity (2 live arms x 5 seeds; filter also replayed on Phase 1 data at no cost) | 18,000 / 12,000 | 3,200 | one Phase-1 arm each |
| 3 congestion data (example designs, 12 settings each, to route; Phase 1 runs reused) | 1,000 | 1,000 | example-design times unverified |
| 4 macros (integration, then 3 placers x 5 seeds x 16 evaluations; RL stretch extra) | 5,000 (+1,200) | 5,000 (+1,200) | macro-design time unverified |
| 6 frontend | 0 | 0 | Playwright runs locally |
| **total** | **about 71,000 (A) / 49,000 (B)** | **about 17,600** | |

- A = the space as requested (2x2 to 8x8, INT4/8/16, full gate on every run).
- B = same space; every run goes to route, finish and STA (timing, overflow and stage failures are still gated),
  and DRC/LVS runs only on points that would enter the final front, which are dropped if they fail. KLayout LVS was
  half of the 8x8 run time.
- C = sizes 2x2, 3x3, 4x4, 6x6, widths INT4/INT8, full gate; the other variables as requested. Still expected to
  have an infeasible region (2.5 ns lower clock bound); the pilot checks.
- An 8x8 INT16 run may approach GitHub's 6-hour job limit (unverified). Runs that exceed a fixed 300-minute flow
  budget are refused with the gate's existing `budget` code and count as refused (pre-registered).

Recommendation: **C for the main comparison**, with 8x8 and INT16 added later as a separate, smaller study if the
budget allows. It keeps the statistical design intact (5 seeds, 48 runs, all strategies) at a quarter of the cost.

## Statistical power (applies to Phases 1 and 2)

With 5 seeds per arm, the exact one-sided Mann-Whitney test has a smallest p of 0.004. Holm over the four claims
against random needs p < 0.0125 for the first claim: **a method can only "win" if it beats random in at least 24 of
the 25 seed pairs** (Vargha-Delaney A12 >= 0.96), and must repeat that at 4 of 5 scaled reference points. The mac8
BO-vs-random result (A12 0.84, p = 0.048) would be reported as a tie under these rules. Ten seeds (smallest p
0.000005) would detect smaller effects at twice the cost. The plan keeps 5 and reports A12 with every test, so a
moderate effect is visible even when it is not a "win".

## Order

1. **Phase 5a** (first, everything else gets cheaper): `die run` structured JSON lines; packed matrix jobs; slim
   artifacts with features computed on the runner; `3_place.def` export; failure taxonomy; infrastructure failures
   re-run automatically.
2. **Phase 1** pilot and **Phase 6a** (information architecture, deep links, palette), in parallel lanes.
3. Phase 1 studies (after the budget decision), then Phase 3, then Phase 2, then Phase 4; Phase 6b alongside.

Lanes (git worktrees): exploration (1-2), ML (3), macros (4), infrastructure (5), frontend (6). Only the main
session changes `backend/model/` (new: Study, Point and refusal-code types for deep links) or adds dependencies.

## Phase 5a: infrastructure first

- `die run --json`: one JSON line per stage (`run_dir`, `stage`, `status`, `wall_s`, `exit`), the batch runner reads
  that instead of scraping text. Tests for a failed and a refused run.
- Packed matrix: a round is split into jobs of about 45 predicted minutes (cost model fitted on recorded runs),
  run as a GitHub Actions matrix; one artifact per job. Measure wall time and runner minutes against one job per
  round on the same points.
- On the runner, before upload: export `3_place.def` from `3_place.odb` (OpenROAD `write_def`, checked against the
  image's command help) and compute ML features and labels for both stages into a small `features.npz`; upload a
  slim artifact (manifest, reports, logs, features, final DEF/V/SPEF gzipped) and a full artifact (everything,
  short retention). The study fetch downloads only the slim one.
- Failure taxonomy in `backend/model/`: timing, legalisation (`DPL-0038` etc.), CTS, route overflow, DRC, LVS,
  budget, stage crash, infrastructure (runner lost, download failed, disk guard). Infrastructure failures are
  re-run at the same point and never count against a strategy; the study JSON keeps the history.
- Resumable studies with provenance per point (strategy, seed, a hash of the proposer state and inputs).
- Tests: hypervolume against a reference implementation (an independent slicing implementation and the Monte Carlo
  check from the audit); reference-point scaling; exact tests and Holm; multi-fidelity decisions; split leakage;
  batch-runner recovery.
- Acceptance: one packed matrix round of mixed sizes completes with a slim artifact under 10 MB per run, features
  present for both stages, and the minute comparison recorded.

## Phase 1: accelerator v2, a space where exploration can matter (pre-registered)

- Generator: output-stationary dataflow next to weight-stationary, INT4/INT8/INT16, 0-2 pipeline stages per PE,
  6x6 and 8x8 sizes; every configuration bit-exact against its cycle model in tests, and in cocotb on CI for the
  configurations the space can reach. Designs are generated on the runner from the point's settings, with the
  generator version and a design hash in the manifest.
- Knobs added to the allowlist: `MAX_ROUTING_LAYER` (met3, met4, met5) and `ABC_AREA` (0 or 1), both confirmed in the
  pinned image's `variables.yaml`.
- Objectives: energy per operation (power x clock period / operations per cycle), time per operation, die area.
  Power comes from OpenSTA with the flow's default switching activity, which is the same for every width and
  dataflow; the results say so.
- Strategies: random, ParEGO (current), qNEHVI with a feasibility model (BoTorch), AutoTuner's search algorithm
  (decision 3), cost-aware BO (expected improvement per expected runner minute, with a GP on log run time).
- Pilot of 48 random points first; if fewer than 20% or more than 50% are refused, adjust the bounds once, record the
  change as a dated amendment, and pilot again.
- Acceptance and metrics: in the pre-registration.

## Phase 2: multi-fidelity exploration

- Fidelities: synthesis (area, logic depth), placement plus global-route estimate (HPWL, RUDY, congestion
  prediction, pre-route slack), full flow. Their runtime and correlation with final metrics are measured on Phase 1
  runs at no extra cost (every full run records every stage).
- Two live arms, 5 seeds each, same space and minute budget as a Phase 1 study: multi-fidelity BO (successive
  halving screen first, a multi-fidelity GP if time allows), and BO with the congestion filter (skip routing when
  the predictor says it will fail).
- The filter threshold is chosen on Phase 1 seeds 1-2 only and frozen before testing on seeds 3-5 by replay, then
  in the live arm.
- Acceptance: at least 30% fewer runner minutes to reach 90% of the best hypervolume, with false skips at most 5%.
  A separate pre-registration is written before this phase's runs.

## Phase 3: congestion prediction done properly (pre-registered)

- Features from `3_place` and from the final placement, reported side by side.
- Data: example designs aes, jpeg, riscv32i (licences read), gcd and ibex only once their licences are read;
  12 utilisation and density settings each, to route plus extract; Phase 1 runs for the accelerator families.
- Models: scaled RUDY, gradient-boosted trees (per GCell), U-Net on stacked maps, MLP, HGNN, an LHNN-style lattice
  hypergraph, and an HGNN with positional and structural encodings.
- CircuitNet: desk check of licence, label definition and size first; downloaded only if the licence allows our
  use and it fits the disk guard.
- Splits, metrics and acceptance: in the pre-registration.

## Phase 4: macros

- `sky130ram` SRAMs from the pinned image, after reading their licence (the folder's README; upstream source
  unverified). If no licence can be confirmed, fall back to a black-box macro tagged `estimate`, as with the CIM
  macro.
- Accelerator buffers selectable as flop register files or SRAM; one SRAM design through the full flow with DRC and
  LVS against the macro's own GDS and LVS netlist.
- Macro placement: OpenROAD's RTL-MP (as in the pinned image), our simulated annealing, and a small RL placer
  (stretch), same evaluation budget, reward from post-route wirelength, overflow and WNS. A pre-registration is
  written before the runs.
- Export routed macro runs in chip-tdl's shared label format (read its format; no changes to chip-tdl).

## Phase 6: navigation and UX

- 6a: a router with a stable URL for every object (project, design, study, point, run, stage, artifact, model),
  breadcrumbs, a sidebar hierarchy, a Cmd-K palette over designs, studies, runs, cells, nets and docs, a job panel.
  Clicking a point in any plot or table opens its run.
- 6b: study view (Pareto projections with a switchable third objective, hypervolume vs runs and vs runner minutes
  with seed bands, a sortable and filterable point table, refusal codes, side-by-side comparison); run view (summary
  card, stage timeline, tabs for layout, timing, power, congestion with tool and predicted heatmaps and their
  error, logs; each number linked to its report line); models view; results notes generated from study and model
  data and rendered in the app; one token system, empty states, skeletons, `?` shortcuts overlay, filters in the URL.
- Budgets: first meaningful paint under 2 s (production build), Layout 3D at 60 fps on ws8x8, tables virtualised
  above 1,000 rows.
- Acceptance: study to a point's routed layout in at most 3 clicks (today 4-5 plus two manual look-ups), every
  view reachable by URL and palette, Playwright screenshots of every view in the handoff, a recording of study to
  point to run to layout.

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
