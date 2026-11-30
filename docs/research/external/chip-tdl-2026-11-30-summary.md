# chip-tdl: summary at freeze

Status: **frozen 2026-11-30.** No new claims after this page. Every number below is Tested in the note named next to
it, which gives the command.

## The question

Does topological deep learning on cell complexes of a chip layout predict what an OpenROAD flow measures better than
plain graph models given the same information? The data are Die Studio's SKY130 runs.

## Main finding

**Rough physics plus a learned correction works.** On the power grid, a cheap strap-level solve plus a learned
residual cuts held-out branch-current error about 3× (ws16x16: 0.72% vs 2.31% for the solve alone).

**Faces help modestly, but not because of holes.** A cell complex beats a matched node model by about 0.2–0.6 points
of error. On grids with no holes it helps the most. With real or synthetic holes the gain shrinks, and a
scrambled complex keeps 20–36% of it.

**Topology alone does not win.** On per-net parasitics every topological hypothesis was killed. No learned model beats
the exact solver on time.

## Every hypothesis

| round | hypothesis | status | key number |
|---|---|---|---|
| 1 (exploratory) | Learning beats calibrated physics on per-net parasitics | supported | total C error 33–36% → 22–23% on unseen arrays |
| 1 (exploratory) | Tile and 3D voxel ranks add to a hypergraph | killed | within seed noise on every label and set |
| 2 (audit) | Higher-order levels help only where the complex has cycles | not tested as a hypothesis | it led to round 3 |
| 3, Track A | A-H1: higher-order cells beat the best matched baseline by 20% | killed | in-family −17%, −15%; tie or loss on unseen designs |
| 3, Track A | A-H2: tile and voxel levels carry information a hypergraph cannot be given | killed | a matched baseline ties or beats it on every target but one |
| 3, Track A | A-H3: coupling capacitance is the exception | killed | ties the hypergraph on all 4 sets |
| 3, Track A | A-H4: any remaining gain sits where routing interaction is strong | not tested | no gain left to localise |
| 3, Track B | B-H1 to B-H5 (macros as holes, pair coupling, congestion, scale, cross-domain) | not tested (deferred) | replaced by Track P |
| 3, Track P | P-H1: faces carry information a node model cannot be given | killed | the scrambled complex keeps the gain on ws8x8 and ws16x16 |
| 3, Track P | P-H2: the gain grows with synthetic holes | killed | Spearman +0.2, −0.6, +0.7, +0.9; needed ≤ −0.8 |
| 3, Track P | P-H3: learning beats the solver at matched time | killed | 3–4 s inference vs 0.24 s exact solve |
| P2 | P2-H1: a learned residual on a strap-level solve helps at scale | supported | ws16x16 0.72% vs 2.31% (solve), 2.65% (zero) |
| P2 | P2-H2: faces help the residual on every held-out design | supported | 33–47% of the gain survives the scramble |
| P2-H3 | Faces help more with real macro holes | killed, reversed | ρ = +0.8; 4 vs 0 macros +0.47 [+0.20, +0.74] |
| v2 | C1: residual beats the solve, in-family | supported | −1.92 points (bound −1.83) |
| v2 | C2: faces beat a matched node model, in-family | supported | MAE −0.237, F1 +0.033 |
| v2 | C3: the true complex beats its scramble | supported | MAE −0.187, F1 +0.025 (narrowest pass) |
| v2 | C4: residual beats the solve on ws8x8 and ws16x16 | supported | −2.36, −1.91 (same layouts as P2) |
| v2 | C5: faces beat the node model on 3 held-out designs | supported | MAE −0.63, −0.41, −0.37 (same layouts as P2) |
| strap removal | Segment removal (holes) and whole-strap removal (no holes), plus training with holes against a matched control | pending | Amendments 7–10; awaiting Die Studio's 48 runs |
| sensitivity | C5 on cim16x4 with the macro current included | pending | awaiting the cim16x4 export |

Amendment 4 was exploratory and has no verdict. It found that the face gain falls with irregular face sizes, and
also far from macros, which suggests distribution shift.

## Labels

- The labels are our own exact solve of the DEF power grid: 110 runs, worst drop median 1.013 × OpenROAD's PSM, tile
  correlation median 0.989.
- After OpenROAD's snapping is undone, all 12 macro-dose runs agree with PSM within 1% (0.994–1.000).

## Known limitations

- **OpenROAD's via and pin snapping.** PSM attaches vias and cell pins to nearby existing nodes, up to 2.7 µm away,
  so its raw worst drop differs from ours by −3.5% to +13%. Our check undoes the snapping. About 3,000–3,900 pin
  links per run cannot be moved back (about 0.8% of the current on the run checked). The 549 GitHub runs are
  validated only through a 30-run sample, which has not arrived.
- **Macro current previously omitted.** Labels built before Amendment 9 left out hard-macro current: 31% on cim16x4
  and 6–19% on the macro-dose runs. The measured effect is small (error ≤ 0.07% of max current, worst drop
  unchanged). The effect on cim16x4 is not measured yet.
- **Small IR drops.** Worst drops are 24–338 µV on a 1.8 V supply. Every metric is relative, but these grids are
  far from stressed.
- **Estimated activity.** Currents come from OpenROAD's power report with the flow's default switching activity,
  not simulation. The CIM macro's power is itself an estimate.
- **Held-out designs: 3 layouts.** cim16x4, ws8x8 and ws16x16 are one layout each. v2 re-tested the same three.
- **Platform.** A model retrained on FarmShare reached 13% higher validation loss than on the laptop, so v2 and P2
  numbers are compared only within each round.

## Pending after freeze

Each item runs only when its data arrives, under rules already committed. No new decisions.

1. **FarmShare path from Die Studio:** create `runs.json`, run `python -m chiptdl.runs check`; stop and report if
   anything is missing.
2. **30-run GitHub export:** validate under Amendment 10. Apply Amendment 11: pass if ≥ 28/30 and none of the four
   one-layout designs fails, otherwise export all 549. Failing runs are listed and excluded.
3. **cim16x4 sensitivity** (after step 2): write and run the pre-registered scoring. Report it beside C5, whose
   verdict stands.
4. **Strap-removal runs and bump re-runs:** labels, β₁ from the DEF, dose analysis, and training with holes against
   its matched control, following Amendments 7–10.
5. **Bump-node mapping**, when the first bump-run DEF arrives (Amendment 8).
