# Design-space exploration and a congestion predictor: first results (2026-11-27)

## Exploration on mac8

**Setup.** Three flow settings: clock period 3-15 ns, core utilisation 20-65%, placement density 0.05-0.30 above
the utilisation (so every proposal is a valid ORFS setting). Three objectives, all minimised: clock period, total
power, die area, from OpenROAD/OpenSTA's finish report. A point counts only if the gate admits it: timing met,
0 DRC, LVS match. Reference point for hypervolume fixed before any run: 16 ns, 2 mW, 30,000 um^2.

Each strategy had 24 full RTL-to-GDS runs on GitHub, in 4 rounds of 6 (one runner per round). Grid: a 4 x 3 x 2
factorial. Random: uniform. Bayesian optimisation: ParEGO (random Chebyshev weights over normalised objectives, a GP
on the scalarised value, expected improvement), times the probability of meeting timing from a GP on setup slack;
batches by the Kriging believer. Its first round is the same seeded random batch as the random study, so the two
start level. Code: `backend/explore/`; studies: `explore/studies/*.json`; view: Design Space.

**Results** (one seed per strategy).

| strategy | admitted | refused | hypervolume after 6 / 12 / 18 / 24 runs | fastest admitted clock |
|---|---|---|---|---|
| grid | 18 | 4 timing, 2 CTS legalisation failure | 0.000 / 0.323 / 0.350 / 0.352 | 7.00 ns |
| random | 19 | 5 timing | 0.353 / 0.354 / 0.360 / 0.363 | 6.96 ns |
| Bayesian opt. | 22 | 2 timing | 0.353 / 0.372 / 0.378 / 0.379 | 6.49 ns (slack +0.07 ns) |

- Bayesian optimisation reached the highest hypervolume and wasted the fewest runs on infeasible settings (2 of 24
  against 5-6). Its slack model steered proposals up to the timing edge: every admitted point at 6.5-7.3 ns is
  within 0.35 ns of failing, and nothing at 5.9 ns or faster closed timing.
- Grid spent its first round entirely at a 3 ns clock (the factorial's first level), where nothing can close, and
  then two points at 65% utilisation failed clock-tree synthesis: timing repair added enough buffers that the core
  went over 100% (`DPL-0038`). The flow refused them; they never entered the front.
- The front shows the expected trade: power falls from 659 uW at 6.5 ns to 265 uW at 14.4 ns (dynamic power
  follows frequency), and area is smallest at high utilisation (6,096 um^2 at 65%), which also costs a little
  timing.
- One seed per strategy was not enough to claim BO is better in general; see the five-seed section below.

**Not done.** The LLM proposer (planned only as a comparison) was not run: no API key is configured here, and using
one would send design data to an external service and cost money, which needs the user's go-ahead. RL macro
placement (stretch) was not attempted: none of our designs has macros, so there is nothing to place; it needs a
design with SRAM macros first. ASAP7 (optional) was not added, to keep one PDK installed.

**Cost.** 13 GitHub batch runs (12 study rounds and one probe), 138 runner minutes wall time.

**Bugs found on the way.** A failed run printed its folder only at the end, so the batch runner's fallback picked
up the wrong file and recorded two real runs as "not run". `die run` now prints the folder first; the two records
were repaired from their manifests.

## Five seeds per strategy (added later on 2026-11-27)

The single-seed result above was not enough to trust, so each strategy was rerun with seeds 2-5 (same budget of 24
runs in rounds of 6). Random and BO draw new points per seed; for grid, seeds 2-5 shift the whole lattice by a
seeded random fraction of a cell, since a fixed grid has no variance. 12 new studies: 288 more flow runs (360 in all),
48 more batch jobs, 467 runner minutes.

| strategy | final hypervolume, mean +- sd (5 seeds) | per seed | refused runs per study | fastest admitted clock |
|---|---|---|---|---|
| Bayesian opt. | 0.3803 +- 0.0046 | 0.383 0.377 0.387 0.376 0.379 | 2.6 (2, 1, 5, 2, 3) | 6.14-6.59 ns |
| random | 0.3687 +- 0.0135 | 0.387 0.371 0.350 0.373 0.363 | 5.6 (5, 7, 9, 3, 4) | 6.14-7.44 ns |
| grid (shifted) | 0.3293 +- 0.0307 | 0.345 0.355 0.287 0.307 0.352 | 6.2 (7, 6, 6, 6, 6) | 6.26-8.83 ns |

Exact one-sided Mann-Whitney U tests on final hypervolume (5 vs 5; the smallest possible p is 1/252 = 0.004):

| claim | p at the pre-set reference point | p over five other reference points (each axis scaled 0.6-1.5x) |
|---|---|---|
| BO ends higher than grid | 0.004 (every BO seed beats every grid seed) | 0.004-0.008 |
| random ends higher than grid | 0.016 | not re-tested |
| BO ends higher than random | 0.048 | 0.048-0.155 |
| BO refuses fewer runs than random | 0.028 | (does not depend on the reference) |

**What can be trusted.**
- BO beats a grid search, under every reference point tried. Random search also beats the grid.
- BO wastes fewer runs on settings that fail timing (2.6 against 5.6 per 24, p = 0.028) and is far more
  consistent from seed to seed (sd 0.005 against 0.014).
- BO's lead over random in hypervolume is small (about 3%) and **not robust**: significant at the reference
  point fixed in advance (p = 0.048, and only just after correcting for three comparisons), not significant when
  the reference point moves. After 12 runs the two are level (0.354 vs 0.356, p = 0.58): BO's advantage appears
  only once its models have data, in rounds 3 and 4.
- On a space this small (three settings, a smooth trade-off), random search is a strong baseline; a larger space
  is where BO would be expected to pull clearly ahead.

## A larger space: array size as a setting (added later on 2026-11-27)

To test BO where it was expected to matter more, a second space adds the design itself as a variable:
weight-stationary systolic arrays of 2x2, 3x3 or 4x4 PEs (generated, each checked against its cycle model), with
clock period 5-15 ns, utilisation 20-60% and placement density margin 0.05-0.30. Objectives: time per operation at
peak throughput (clock period / 2N^2), total power, die area. Reference point fixed before any run: 2 ns/op,
12 mW, 400,000 um^2. A 6-run pilot checked every array size closes the flow; it is not part of the comparison.
Random and BO, five seeds each, 24 runs per study: 240 flow runs.

| strategy | final hypervolume, mean +- sd | per seed | after 12 runs | refused | fastest admitted point |
|---|---|---|---|---|---|
| Bayesian opt. | 0.6405 +- 0.0081 | 0.631 0.637 0.652 0.637 0.645 | 0.6064 | 0 of 120 | 4x4 at 5.08 ns: 0.159 ns/op |
| random | 0.6358 +- 0.0082 | 0.644 0.634 0.622 0.638 0.640 | 0.6084 | 0 of 120 | 4x4 at 6.14 ns: 0.192 ns/op |

- **No significant difference.** BO ends higher than random: p = 0.35 at the pre-set reference point, 0.16-0.42 over
  six other reference points (axes scaled 0.6-1.5x); level at 12 and 18 runs (p = 0.42, 0.58).
- **Why the mac8 advantage disappears here.** On mac8, most of BO's edge came from avoiding settings that fail
  timing. Here every one of the 240 runs was admitted: every array size closed timing within 0.16 ns of the 5 ns
  lower bound (the 4x4 at 5.08 ns with 0.006 ns of slack, right at the edge), so the space has no infeasible
  region for the slack model to steer away from. What remains is a smooth trade-off, where 24 random points cover a
  4-D box about as well as the model does.
- **Where BO did differ.** It pushed one objective further: its fastest point (4x4 at 5.08 ns, close to the 5 ns
  bound) beats random's best by 17%. It spent more runs on 3x3 (54 against 38) and fewer on 4x4 (26 against 36),
  which made its studies cheaper (491 against 529 runner minutes in total).
- So the claim from mac8 holds in its narrow form: BO's lasting benefit in these spaces is fewer wasted runs when
  part of the space is infeasible, not a larger front. A space with a real infeasible region (tighter clocks, or
  larger arrays that fail placement) would be the fair next test.

**Infrastructure found on the way.** Three random-study points were never run: after five ws4x4 flows a runner was
left with exactly 25.0 GB free, and our own disk guard (25 GB floor for a flow) refused the sixth. The batch runner
now deletes each finished run's intermediate files that the workflow does not upload; on GitHub those are owned by
the container's root user, so it deletes them through the flow image, and a failed prune is logged, never fatal
(the first attempt at this crashed a batch, which is how that was found). Artifact downloads now retry: one timed
out mid-stream. The three points were rerun in one batch at their original settings (random proposals do not
depend on earlier results, so the studies are unchanged otherwise) and all three were admitted. The Design Space
summary also counted the 6-run pilot as a random seed; it now compares only full-budget studies, with
"runs to reach" levels set per space.

**Cost.** About 1,050 runner minutes: 1,020 for the 40 study rounds, 20 for the rerun, 8 for the batch that failed.

## Routing-congestion prediction

> **Erratum (added 2026-11-27, after a code read).** The label below is OpenROAD's "Routing" heatmap, which is
> *global-routing* congestion (max of horizontal and vertical demand over capacity per GCell, written by the global
> router) read from the database after detailed routing. It is not a detailed-routing quantity, despite the wording
> "after detailed routing" in this section. The numbers are unchanged. Details:
> `2026-11-27-congestion-label-code-read.md`.

**Task.** From a placement, predict OpenROAD's routing-congestion heatmap (after detailed routing). Nodes are cells,
hyperedges are nets; features per cell: size, pins, mean fanout, GCell cell and pin density, RUDY and smoothed
RUDY, distance to the die centre, core utilisation. Label: the heatmap value in the cell's GCell. Scored per GCell
(cell predictions averaged).

**Data and split.** 74 routed mac8 runs (the exploration above gives many utilisations and densities) and
array4x4 for training (60 runs, 14 held out for early stopping); ws4x4 and ws8x8 as tests, designs the models never
saw. Three seeds; NumPy, hand-written gradients (checked against finite differences in the tests).

| model | ws4x4 Pearson r | ws4x4 MAE | ws8x8 Pearson r | ws8x8 MAE |
|---|---|---|---|---|
| RUDY, scaled (no learning) | 0.323 | 0.062 | 0.280 | 0.072 |
| MLP on cell features | 0.416 +- 0.012 | 0.061 | 0.319 +- 0.014 | 0.073 |
| HGNN (two hypergraph convolutions) | 0.418 +- 0.014 | 0.059 | 0.325 +- 0.020 | 0.069 |
| HGNN without location features | 0.302 +- 0.045 | 0.063 | 0.203 +- 0.033 | 0.074 |

- Learning beats RUDY on both unseen designs.
- **The hypergraph does not earn its keep here**: the HGNN and the per-cell MLP are within seed noise of each
  other. The ablation without location features shows connectivity alone carries some signal, but less than
  placement density does.
- With only two training designs, all correlations are modest. The first attempt, trained on two runs without early
  stopping, did worse than RUDY; more runs and early stopping fixed that.
- Features are taken from the final placement (after CTS and timing repair), so this measures what a placement can
  tell, not yet how early.

### Retrained with more designs (added later on 2026-11-27)

The array studies above produced many routed ws2x2 and ws3x3 layouts, so the predictor was retrained with them:
training on mac8, array4x4, ws2x2 and ws3x3 (at most 60 runs per design, sampled with a fixed seed; 145 training
and 36 validation runs), tested on all 61 routed ws4x4 runs and ws8x8, scored per run and averaged. The first
training set (mac8 and array4x4 only) was retrained on the same test runs, to separate the effect of more designs
from that of a larger test.

| model | ws4x4 r, first training set | ws4x4 r, with ws2x2 and ws3x3 | ws8x8 r, first | ws8x8 r, with ws2x2 and ws3x3 |
|---|---|---|---|---|
| RUDY, scaled | 0.323 | 0.323 | 0.280 | 0.280 |
| MLP on cell features | 0.399 | 0.480 | 0.312 | 0.432 |
| HGNN | 0.402 | 0.484 | 0.314 | 0.440 |
| HGNN without location | 0.291 | 0.344 | 0.210 | 0.265 |

(Seed spread is 0.001-0.013 throughout.) More varied training lifts both learned models by 0.08-0.13 r on both test
designs, and the gap over RUDY grows from 0.03-0.08 to 0.16. **But the test got easier as well as the data
better**: ws2x2 and ws3x3 come from the same generator as the test arrays, so this measures an unseen size of a
seen design family, not an unseen design; the first-training-set column is the stricter claim. The hypergraph
still adds nothing over the per-cell MLP.

## Next
- A space with a real infeasible region, where BO's feasibility model should matter (see above).
- Congestion: a design from a different family for a strict test (arrays of other sizes are done, above), take
  features from the 3_place stage,
  and try the predictor as a cheap filter inside the explorer (skip routing for settings it predicts will congest).
- The LLM proposer, if the user wants it and provides a key.
