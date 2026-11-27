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

## Routing-congestion prediction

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

## Next
- A larger space (ws4x4, array size as a variable) where BO's advantage should grow.
- Congestion: train on more varied designs (generate arrays of other sizes), take features from the 3_place stage,
  and try the predictor as a cheap filter inside the explorer (skip routing for settings it predicts will congest).
- The LLM proposer, if the user wants it and provides a key.
