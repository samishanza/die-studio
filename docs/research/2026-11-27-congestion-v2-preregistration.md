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
### Amendment 1 (2026-11-27, before any data)

**Why.** (1) A code read at the pinned OpenROAD commit (`2026-11-27-congestion-label-code-read.md`) shows the "Routing"
heatmap is global-routing congestion written by the global router; dumped after detailed routing it is still a
global-route label. (2) Runs within a design family are strongly correlated and there are only five or six families,
so resampling runs as if independent understates uncertainty, and "20% of training runs" as validation leaks family
structure. (3) Both strict splits depended on gcd and ibex, whose licences are unread. This amendment replaces the
Data (label lines), Splits, Metrics and Primary-claim sections; Models and Not-allowed stand.

**Labels (computed by our own code, versioned, from tool outputs).**
- **GR (primary):** per GCell, global-route demand over capacity read from the database right after `5_1_grt`
  (stored per run before pruning), separate horizontal and vertical channels, combined by max; overflow H and V kept
  as extra channels for comparison with the literature's overflow labels.
- **DR (secondary):** per GCell, routed wire and via usage from the final DEF divided by the GR capacity of that GCell,
  named "post-detailed-route usage" (never "congestion"), with KLayout DRC-marker density per GCell as a companion map.
- GCells under macros are masked (excluded from every metric); GCells with zero capacity are excluded.
- **Hotspots:** per design, the GCells at or above the 90th percentile of the true label (ties included); a design
  whose label is all zero has no hotspots and is excluded from hotspot metrics (counted and reported); sensitivity at
  the 5th, 10th and 20th percentile cut-offs.

**Splits (whole families; fallbacks written now).**
- Families: accelerator (all generated arrays, mac8, array4x4), aes, jpeg, riscv32i, and gcd and ibex only if their
  licences are read and allow use.
- **S1:** train accelerator + aes (+ gcd); test jpeg + ibex. **If ibex is unavailable:** test jpeg + riscv32i.
- **S2 (reverse):** train jpeg + riscv32i (+ ibex); test accelerator + aes (+ gcd).
- **Leave-one-family-out** over all available families, reported per held-out family.
- **L (lenient):** train accelerator 2x2-4x4 plus all example designs; test accelerator 6x6 and larger.
- **Model selection:** inner leave-one-family-out validation inside each training set; nothing is tuned on runs of a
  family that appears in the test set.

**Metrics.** Per test run, then averaged per family, then **macro-averaged across families** (every per-family value
and the worst family are always shown): top-10% hotspot recall (headline), PR-AUC at the 90th-percentile hotspot
threshold, per-design Spearman (also the validation selection criterion, so a near-constant predictor cannot win),
NRMSE, SSIM. SKY130 numbers are never compared numerically with CircuitNet or other nodes.

**Uncertainty.** **Cluster bootstrap:** resample families, then runs within each family (10,000 resamples);
95% intervals on the **paired difference** between two models (an interval excluding zero), replacing
"non-overlapping intervals".

**Claims.**
- **Primary (non-inferiority):** on the GR label at the `3_place` stage, the best graph model is no worse than both
  scaled RUDY and GBDT on macro-averaged top-10% recall in S1 and S2: the lower bound of the cluster-bootstrap 95%
  interval of (graph - baseline) is above -0.02.
- **Secondary:** superiority of the best graph model over the best of {U-Net, GBDT, MLP} on the same metric (interval
  above zero), in S1 and S2; and the same comparison on the DR label.
- With five or six families, these are estimates with family-level uncertainty, not established wins; results are
  framed that way.

**Additional pre-registered analyses (no claims).**
- **Stability:** move 1% and 5% of cells within their GCells (random and adversarial-by-gradient where the model allows)
  and report the change in each metric.
- **Skip-routing decision curve:** for thresholds on each model's predicted hotspot fraction, and for a scaled-RUDY
  threshold rule, the fraction of runs whose routing would be skipped, the false-skip rate (runs skipped that the gate
  would have admitted), and the minutes saved (measured `3_place`-to-route times).

**CircuitNet.** Code BSD-3-Clause; the dataset has no stated licence and its labels come from another tool (Innovus
global routing) at other nodes, so it is not used for pre-training. Used only, if its licence allows, as a
reproduction check that our U-Net and FCN implementations approach its published FCN baseline on its own data.

### Amendment 2 (2026-11-27, before any Phase 3 data; found while validating the label export on one mac8 run)

**Why.** The label stage (`backend/flow/tcl/gr_label.tcl`) dumps the grt "Routing" heatmap per direction and type.
Reading the pinned source (`grt/src/heatMap.cpp`, `RoutingCongestionDataSource::correctMapScale`) shows that for
Type Usage and Type Capacity the dumped values are rescaled to 100 x value / (that map's maximum), and the maximum is
not written out; only Type Congestion is an exact ratio (usage / capacity x 100). So absolute usage, capacity and
track overflow cannot be read from the dumps.

**Change.** The overflow channels in Amendment 1 are defined as **relative overflow** per direction,
max(0, congestion - 100) / 100, computed from the exact H and V congestion maps. The Usage and Capacity dumps are kept
only as relative maps (each scaled to its own maximum), never as track counts. The primary GR label (max of H and V
congestion) is unchanged; on the validation run it equals the old `6_final.odb` Routing map bit for bit, and equals
max(H, V) of the per-direction dumps exactly.
