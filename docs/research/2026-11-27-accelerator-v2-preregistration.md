# Pre-registration: exploration strategies on the accelerator v2 space (Phase 1)

Written 2026-11-27, before any run of this space. Changes after this commit are added as dated amendments at the
end; nothing above them is edited. Plan: `docs/plans/2026-11-27-next-phase-plan.md`.

## Question
On a design space with a real infeasible region, do qNEHVI, ParEGO, AutoTuner's search algorithm or cost-aware BO
find a better Pareto front than random search for the same number of full flow runs, and do any of them get there
for fewer runner minutes?

## 1. Space (pending the budget decision)
Written for the recommended reduced space (C). If the user chooses the full space (A or B in the plan), an amendment
replaces this section before the pilot.

| variable | values |
|---|---|
| array size | 2x2, 3x3, 4x4, 6x6 |
| dataflow | weight-stationary, output-stationary |
| data width | INT4, INT8 |
| PE pipeline stages | 0, 1, 2 |
| clock period | 2.5-12 ns, continuous |
| core utilisation | 20-80%, integer |
| placement density margin | 0.05-0.30 above utilisation |
| maximum routing layer | met3, met4, met5 (`MAX_ROUTING_LAYER`) |
| synthesis script | ABC speed (default) or area (`ABC_AREA=1`) |

Every generated configuration is bit-exact against its cycle model before the study starts.

## 2. Pilot (not part of the comparison)
48 points drawn uniformly at random (seed 0), run through the full gate. Pass: 20-50% of them refused. Otherwise the
bounds are adjusted once (clock bound first), recorded as an amendment with the pilot's refusal table, and the
pilot is repeated with seed 100. The pilot also sets the reference point (section 4) and the cost model.

## 3. Objectives (all minimised)
- energy per operation, pJ/op = total power x clock period / (2 x PEs) (2 operations per MAC);
- time per operation at peak, ns/op = clock period / (2 x PEs);
- die area, um^2.

Power and area from the finish-stage OpenROAD/OpenSTA report (`signoff-tool`); OpenSTA uses the flow's default
switching activity, identical for every configuration, so energy comparisons across widths and dataflows carry
that assumption. The derived objectives keep the lowest fidelity of their inputs. TOPS/W is reported beside its tag,
not optimised.

A point counts only if the gate admits it: timing met, no route overflow, 0 DRC, LVS match, finished within a
300-minute flow budget (otherwise refused with the `budget` code, counted as refused). Infrastructure failures
(runner lost, download failed, disk guard, image pull) are re-run at the same point and never counted.

## 4. Reference point
Fixed after the pilot and before any study run, by this rule: for each objective, 1.1 x the worst value among the
pilot's admitted points, rounded up to two significant figures. Committed as an amendment before the first study
round. Hypervolume is normalised by the reference box.

## 5. Strategies, budget, seeds
- random; ParEGO with the slack feasibility GP (current `bo`); qNEHVI with a feasibility model (BoTorch); AutoTuner's
  search algorithm and score at the version in the pinned image (if it cannot be installed, reported as not run);
  cost-aware BO (expected improvement times probability of feasibility, divided by predicted runner minutes from a
  GP on log run time).
- 48 runs per study, rounds of 6, seeds 1-5 per strategy: 25 studies, 1,200 runs.
- Random, ParEGO, qNEHVI and cost-aware BO share the same seeded random first round. AutoTuner uses that round too if
  its algorithm accepts initial points; otherwise its own, and this is reported.

## 6. Primary claims and tests
Four claims: each of ParEGO, qNEHVI, AutoTuner, cost-aware BO ends with a higher hypervolume than random.
- Test: exact one-sided Mann-Whitney U on final hypervolume (5 vs 5), with Holm's correction over the four claims at
  alpha 0.05, at the reference point of section 4.
- A claim is a **win** only if it is significant there *and* remains Holm-significant at at least 4 of these 5 scaled
  reference points (axis multipliers): (0.8, 0.8, 0.8), (1.25, 1.25, 1.25), (1.5, 1, 1), (1, 1.5, 1), (1, 1, 1.5).
  Otherwise it is reported as a tie.
- Reported with every test: mean +- sd, per-seed values, Vargha-Delaney A12, and the p-values at every reference
  point.
- Power note: with 5 seeds the smallest exact p is 0.004, so a win requires A12 >= 0.96 for the first Holm step.

## 7. Secondary claims (each family Holm-corrected separately)
- Fewer refused runs per study than random (one-sided exact Mann-Whitney), four claims.
- Fewer runner minutes to reach 90% of HV*, where HV* is the highest final hypervolume of any of the 25 studies;
  a study that never reaches it ranks last; four claims.

## 8. Reported without tests
Hypervolume after 12, 24, 36 and 48 runs; hypervolume against cumulative runner minutes (seed bands); refusals by
code; runner minutes and run counts per study; which configurations reach the front; pairwise comparisons other
than against random (exploratory, labelled so).

## 9. Not allowed
Changing the space, objectives, reference point, metric or test after the first study round, except by an
amendment that says why, and never to rescue a claim. A claim that fails is reported as failed.

## Amendments
### Amendment 1 (2026-11-27, before any run of this space)

**Why.** A methods review found that the design above cannot detect anything but an overwhelming effect: with 5
seeds and Holm over four claims, a "win" needs A12 >= 0.96; and simply pairing seeds at n = 5 makes a win impossible
(smallest exact sign-flip p = 1/32 = 0.031 > 0.0125). Re-simulated here (normal outcomes, exact tests): at a moderate
effect (d = 1.0, A12 ~ 0.76) unpaired Mann-Whitney at n = 5 has 13% power at alpha 0.0125 and 40% at 0.05; a paired
sign-flip test at n = 10 with within-seed correlation 0.5 has 67% at 0.0125 and **90% at 0.05**. Moving the flow off
GitHub-hosted runners (plan, "Compute venue") makes 10 seeds affordable. This amendment replaces sections 5-8; sections
1-4 and 9 stand (the space is still subject to the plan's budget decision).

**5'. Strategies, budget, seeds.**
- Arms: random; **qLogNParEGO** and **qLogNEHVI** (BoTorch v0.18.1, `qLogNParEGO` and
  `qLogNoisyExpectedHypervolumeImprovement`, both with outcome constraints), sharing one surrogate setup
  (`MixedSingleTaskGP` for the categorical knobs, the same feasibility model on setup slack, the same mixed-space
  optimiser), so a difference reflects the acquisition function, not constraint handling; **AutoTuner** (pinned
  ORFS `tools/AutoTuner`, version 0.0.1 at ORFS `8ba54e723`): HyperOpt TPE (`HyperOptSearch`), its default
  `calculate_score` (effective clock period x (100 / trial) + DRC penalty; power and area ignored), seed = 42 + study
  seed; **cost-aware BO**: qLogNEHVI x probability of feasibility / predicted CPU-minutes (GP on log run time).
- 48 evaluations per study, rounds of 6, **seeds 1-10** per arm.
- **Shared initial batch:** per seed, the first 12 evaluations (two rounds of 6, a scrambled-Sobol design over the
  encoded space, seeded by the study seed) are run once and reused by every arm, including random and AutoTuner (via
  `points_to_evaluate`). Arms differ only in evaluations 13-48.
- **Noise floor:** 10 configurations from the pilot, each run 3 times with different global-route seeds
  (`_FR_GR_SEED`, if the pinned flow honours it; otherwise reported as not measured), to estimate run-to-run
  variation of objectives and gate verdicts.

**6'. Primary claims, in a fixed sequence** (each tested at one-sided alpha 0.05 only if every earlier one was
rejected; this controls the familywise error rate):
- **H1.** qLogNEHVI ends with lower log hypervolume regret than random.
- **H2.** Cost-aware BO reaches 90% of HV* in fewer CPU-minutes than qLogNEHVI.
- **H3.** qLogNEHVI ends with lower log hypervolume regret than AutoTuner.
- Test for each: **paired one-sided exact sign-flip permutation test** over the 10 seeds (2^10 sign assignments) on the
  per-seed difference. Sensitivity: exact unpaired Mann-Whitney U.
- **Regret:** log10(HV* - HV), with HV computed at the section-4 reference point and HV* the hypervolume of the union
  of every admitted point from every study of this space. A study that admits nothing has HV = 0 (maximal regret)
  and ranks last. A study that never reaches 90% of HV* ranks last for H2.
- **Effect sizes:** A12 and the Hodges-Lehmann shift with a 95% confidence interval for every claim, against a
  pre-registered minimum effect of interest of A12 >= 0.71. A significant result below that is reported as not
  practically meaningful.

**7'. Robustness (no longer gates).** The five scaled reference points of section 6 are reported as a robustness
table for each claim (same normalised space), not as extra significance requirements.

**8'. Reported without tests.** ParEGO comparisons (exploratory); hypervolume after 12, 24, 36, 48 evaluations;
hypervolume against cumulative CPU-minutes with seed bands; time to first admitted point and admitted fraction per arm;
refusals by code; runner or CPU minutes and run counts per study; which configurations reach the front.
**AutoTuner fairness check:** whether qLogNEHVI also beats AutoTuner on AutoTuner's own scalar (its best effective
clock period); AutoTuner optimises one scalar, so judging it by hypervolume is a structural disadvantage, stated with
the results.

**Scope.** 48 evaluations is a small-budget regime (published flow-tuning work uses about 70 to 1,000); conclusions
are limited to it.

### Amendment 2 (2026-11-28, before any run of this space)

**Space.** The user confirmed space C (section 1) on 2026-11-28; section 1 stands as written. The larger sizes (8x8,
INT16) are left for a separate, smaller study.

**Generator, as built** (`generators/systolic/v2.py`, cycle models in `model_v2.py`). The 48 design configurations
(4 sizes x 2 dataflows x 2 widths x 3 pipeline depths) are generated once and committed as `designs/v2_*`; each
`design.json` records the generator version and the SHA-256 of both generator files, and the run manifest records the
design hash. Definitions fixed here so they cannot drift during the study:
- Both dataflows use the same accumulator width (a sum of `rows` worst-case products), so the output-stationary
  array holds GEMMs with K <= rows, like the weight-stationary one holds K <= rows per tile.
- Pipeline stages: 0 = one register stage (acc <= acc + a*b); 1 = product registered; 2 = the multiplier split
  into two half-width multipliers (low half unsigned, high half signed), their sum registered, then the accumulate.
- Bit-exact check (section 1, "before the study starts"): every one of the 48 configurations, run in Amaranth's
  simulator, against its cycle model and NumPy, including the all-minimum worst case and partial tiles
  (`tests/test_v2_generator.py`, 147 tests). The flow's cocotb stage is not run for these designs (batches skip it).

**Pilot mechanics.** The pilot is `die explore accv2-pilot-s0 --space accv2 --strategy random --seed 0 --budget 48
--batch 48 --venue farmshare --pilot`: one batch of `numpy.random.default_rng(0).random((48, 9))` decoded over the
nine variables (each categorical level an equal share of its unit interval). Each task first gets a 90-minute Slurm
limit; a task that hits it is an infrastructure failure (`job_timeout`) and is re-run at the same point with the full
330 minutes, so a short limit never refuses a point. The 300-minute flow budget (section 3) is unchanged.

**Noise floor variable.** Amendment 1 named `_FR_GR_SEED`; the pinned ORFS (`8ba54e723175`, `variables.yaml`) has no
such variable. Its global-route seed is `GRT_SEED` ("a random seed for global routing ... for perturbation
studies"), which the noise floor uses instead; nothing else about the noise floor changes.

**Runtime knobs.** None are used in Phase 1 (plan, "Runtime knobs"): with FarmShare's free compute their saving does
not pay for the pilot that would clear them, and leaving them out cannot change a result.

### Amendment 3 (2026-11-28, during the pilot, before any study round)

**What the pilot found.** Every pilot point with the top routing layer at met3 failed at floorplan with
`[ERROR ODB-0137] In argument -clock_layers, min routing layer is greater than max routing layer.` The sky130hd
platform sets `MIN_CLK_ROUTING_LAYER ?= met3`, and its `fastroute.tcl` passes
`$MIN_CLK_ROUTING_LAYER-$MAX_ROUTING_LAYER` to `set_routing_layers -clock`, so a met3 cap left the clock no valid
range. That is a flow-setup error in how this space applied its variable, not a property of the designs.

**Fix (chosen by the user).** When `MAX_ROUTING_LAYER` is met3, the flow also gets `MIN_CLK_ROUTING_LAYER=met2`, so
the clock routes on met2-met3 like every other net capped at met3. met4 and met5 keep the platform default; their
runs are unaffected. Section 1 stands: the variable still means "highest metal layer used in routing".

**Pilot.** The met3 points of the seed-0 pilot (13 of 48) are re-run at the same unit-cube positions with the fix
(`die explore-rerun`, tags `...-fix1`); their failed first attempts stay in each evaluation's `history`. The pilot's
refusal table (section 2) is computed on the re-run results. The first attempts are reported, labelled as the setup
error, and never counted as refusals.

### Amendment 4 (2026-11-28, during the pilot, before any study round)

**What the pilot found.** Pilot point r1-24 (6x6, weight-stationary, INT8, 2 pipeline stages, met3) was refused
`budget` after 94 minutes of flow: KLayout LVS hit the flow runner's fixed per-stage limit of 60 minutes. Section 3
defines the budget as 300 minutes for the whole flow; a fixed per-stage limit is not part of it, so this refusal was
an implementation error, not the pre-registered rule.

**Fix.** Batch evaluations now run `die run --flow-budget-min 300`: each stage's limit is whatever is left of the 300
minutes (optional label stages keep their own shorter limit and never refuse a point). r1-24 is re-run at the same
position (tag `...-fix2`); its earlier attempts stay in `history`. No other pilot point reached a per-stage limit.

### Amendment 5 (2026-11-28, after the seed-0 pilot, before any study round): clock bound

**Seed-0 pilot result (section 2).** 48 points (space as in section 1, with the fixes of Amendments 3 and 4): 44
admitted, 4 refused (8.3%), no infrastructure failures counted. Below the 20-50% band.

| key | configuration | clock (ns) | util (%) | top layer | refusal | detail |
|---|---|---|---|---|---|---|
| r1-18 | 3x3 OS INT8 p0 | 5.063 | 72 | met4 | timing_violated | setup WNS -0.385 ns |
| r1-21 | 4x4 WS INT8 p1 | 3.345 | 79 | met3 | stage_failed | CTS: `DPL-0038 Utilization greater than 100%` |
| r1-24 | 6x6 WS INT8 p2 | 11.196 | 28 | met3 | budget | LVS stage limit; re-run under Amendment 4 pending |
| r1-40 | 6x6 OS INT4 p0 | 3.19 | 21 | met3 | timing_violated | setup WNS -0.016 ns |

If the r1-24 re-run is admitted the fraction is 6.3%; either way the pilot fails the band. Timing closed at every
other point, down to 2.819 ns (6x6 OS INT4 p2, WNS +0.52 ns).

**Adjustment (the one allowed, clock bound first; chosen by the user).** The clock period range becomes **1.0-12 ns**
(was 2.5-12). The knob allowlist floor drops from 2.0 to 1.0 ns. No other bound changes. Space `accv2` now has this
range; the seed-0 pilot keeps its original space under the name `accv2_s0`, so its stored positions still decode as
they were run.

**Next.** The pilot is repeated with seed 100 (`die explore accv2-pilot-s100 --space accv2 --strategy random --seed
100 --budget 48 --batch 48 --venue farmshare --minutes 90 --pilot`). The reference point (section 4) and the cost
model come from that pilot. Section 2 gives no rule for a second miss; if the seed-100 pilot is also outside the band,
the study goes ahead on this space and the miss is reported, because the bounds may change only once.

### Amendment 6 (2026-11-29, after the seed-100 pilot, before any study round): reference point and cost model

**Seed-0 pilot, final.** The r1-24 re-run under Amendment 4 first hit the 90-minute first-try Slurm limit and was not
re-run, because the try cap counted the point's earlier recorded runs (fixed in `abf58c0`: the cap counts tries in
one run). Re-run at the full 330-minute limit (`die explore-retry`, Slurm 2035924) it was admitted after a 118-minute
flow. Seed 0 ends at 45 admitted, 3 refused (6.2%): outside the band, as Amendment 5 said.

**Seed-100 pilot (section 2, space `accv2`, Slurm 2035511 and 2035857).** 48 points: 36 admitted, **12 refused
(25%)**, no infrastructure failures counted. **Inside the 20-50% band: the pilot passes.** The rule Amendment 5 gave
for a second miss does not apply.

| key | configuration | clock (ns) | util (%) | top layer | refusal | detail |
|---|---|---|---|---|---|---|
| r1-3 | 3x3 WS INT4 p1 | 1.906 | 36 | met3 | timing_violated | setup WNS -1.174 ns |
| r1-6 | 4x4 WS INT8 p0 | 4.574 | 26 | met4 | timing_violated | setup WNS -0.149 ns |
| r1-11 | 6x6 WS INT4 p0 | 1.005 | 40 | met5 | timing_violated | setup WNS -2.341 ns |
| r1-16 | 2x2 WS INT8 p1 | 1.507 | 66 | met5 | stage_failed | CTS: `DPL-0033` detailed placement check failed |
| r1-18 | 3x3 WS INT8 p1 | 1.921 | 72 | met5 | stage_failed | CTS: `DPL-0033` detailed placement check failed |
| r1-20 | 6x6 OS INT8 p1 | 2.52 | 51 | met5 | timing_violated | setup WNS -1.421 ns |
| r1-23 | 3x3 OS INT4 p1 | 1.675 | 31 | met5 | timing_violated | setup WNS -1.354 ns |
| r1-26 | 4x4 WS INT4 p0 | 3.008 | 64 | met5 | timing_violated | setup WNS -0.378 ns |
| r1-31 | 4x4 OS INT4 p0 | 1.747 | 72 | met4 | stage_failed | CTS: `DPL-0038 Utilization greater than 100%` |
| r1-36 | 2x2 OS INT8 p2 | 2.42 | 27 | met5 | timing_violated | setup WNS -0.770 ns |
| r1-44 | 6x6 OS INT4 p1 | 1.625 | 25 | met4 | timing_violated | setup WNS -1.526 ns |
| r1-45 | 2x2 WS INT4 p1 | 2.554 | 27 | met3 | timing_violated | setup WNS -0.526 ns |

Eight points (r1-2, 32, 36, 37, 39, 40, 41, 45) hit the 90-minute first-try limit, six of them on one node (rye-02),
and were re-run at 330 minutes as infrastructure failures; their second flows took 2-54 minutes.

**Reference point (section 4).** Worst admitted values ×1.1, rounded up to two significant figures
(`python -m backend.explore.pilot_report explore/studies/accv2-pilot-s100.json`):

| objective | worst admitted | reference point |
|---|---|---|
| energy, pJ/op | 4.0472 | **4.5** |
| time, ns/op | 1.4395 | **1.6** |
| die area, um^2 | 949,641 | **1,100,000** |

Fixed in `SPACES["accv2"].ref`. The five robustness points of section 7' scale this one.

**Cost model.** Cost-aware BO's GP on log run time is fitted to each study's own runs as they come in (5'), not
to the pilot. The pilot only sets the budget: flow minutes per point, mean 16.2, median 8.4 (by array size, median /
max: 2x2 2.5 / 5.9, 3x3 5.7 / 10.7, 4x4 12.3 / 27.1, 6x6 35.6 / 64.5). The study is 10 x 12 shared + 10 x 5 x 36 =
1,920 evaluations; at the pilot mean that is about 31,000 flow minutes (about 62,000 CPU-minutes at 2 CPUs per task),
before re-runs. The first-try Slurm limit stays at 90 minutes (the largest admitted flow was 64.5 minutes; r1-24 of
seed 0, at 118 minutes, shows a first try can time out, which is re-run, never refused).
