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
(none yet)
