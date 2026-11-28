# Pre-registration: routing-congestion prediction, strict evaluation (Phase 3)

Written 2026-11-27, before any data for it exists. Changes are added as dated amendments at the end. Plan:
`docs/plans/2026-11-27-next-phase-plan.md`.

## Question
Predicting OpenROAD's post-detailed-route congestion from a placement: does a graph model (HGNN, LHNN-style lattice
hypergraph, HGNN with positional/structural encodings) beat the best simple baseline (U-Net on feature maps,
gradient-boosted trees per GCell, per-cell MLP) on designs from families it has never seen?

## Data
- Label: OpenROAD's Routing congestion heatmap after detailed routing (`gui::dump_heatmap`), per GCell.
- Features at two stages: **`3_place`** (after global and detailed placement, before CTS and timing repair; primary)
  and the final placement (secondary). Both computed on the runner by the same code.
- Families: *accelerator* (weight- and output-stationary arrays of every size and width, mac8, array4x4), *aes*,
  *jpeg*, *riscv32i*, and *gcd* and *ibex* only after their licences are read and recorded. Each example design runs
  at 12 settings (utilisation x density, fixed list chosen before running from the designs' default configs);
  accelerator runs come from Phase 1.
- Runs that fail before detailed routing have no label and are excluded; the count is reported.

## Splits (whole families held out; validation = 20% of training runs, grouped by run)
- **S1 (strict):** train accelerator + aes + gcd; test ibex + jpeg. If ibex is unavailable: test jpeg + riscv32i.
- **S2 (strict, reverse):** train ibex + jpeg + riscv32i (those available); test accelerator + aes + gcd.
- **L (lenient):** train accelerator 2x2-4x4 and all example designs; test accelerator 6x6 and larger.
- A leakage test checks that no run, design hash or family crosses a split boundary.

## Models
Scaled RUDY (no learning); gradient-boosted trees on per-GCell features; a U-Net on stacked maps (RUDY, pin RUDY,
cell density, macro region) in the CircuitNet baseline style; the current MLP and HGNN; an LHNN-style lattice
hypergraph; an HGNN with positional and structural encodings. Each model gets the same tuning budget: 20
configurations by seeded random search, scored on validation only. 5 training seeds each.

## Metrics (per test run, then averaged over runs; seed spread reported)
Pearson and Spearman r over GCells; NRMSE (RMSE / label range); SSIM of the GCell maps; top-5% and top-10% hotspot
recall (the true hottest k% of GCells the model ranks in its own top k%; precision equals recall under equal-size
selection, so precision is also reported at a threshold fixed on validation).

## Primary claim and acceptance
Primary metric: top-10% hotspot recall at the `3_place` stage. A graph model counts as better only if, on **both**
S1 and S2, its mean over test runs beats the best of {U-Net, GBDT, MLP} with non-overlapping 95% bootstrap
confidence intervals (10,000 resamples of test runs, predictions averaged over the 5 seeds). Secondary: paired
permutation tests on per-run differences for the 3 graph models x 2 strict splits, Holm-corrected over the 6.
Everything else (other metrics, the final-placement stage, split L, CircuitNet) is reported without a claim.

## CircuitNet (optional)
Used only after a desk check of its licence, label definition and size against the disk guard. If used: as a
pre-training source and as an external test set, reported separately; it never enters S1 or S2.

## Not allowed
Choosing models, features or thresholds on test runs; changing splits or the primary metric after training starts,
except by an amendment that says why.

## Amendments
(none yet)
