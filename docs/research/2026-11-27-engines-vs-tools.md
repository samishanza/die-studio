# Educational engines against the real tools (2026-11-27)

Five small engines in `backend/engines/`, each run on the same inputs the real tool used in a finished flow run,
with the result put beside the tool's. All engine numbers are tagged `educational`. Measured on this M2, Python
3.11, from the GitHub runs listed in the plan's Phase 4 handoff.

## Static timing (`sta.py`) against OpenSTA

Inputs: the final netlist, SPEF and SDC; the SKY130 tt Liberty extracted from the pinned flow image.
Method: NLDM table lookup, Elmore wire delay through the SPEF RC tree, propagated clocks, setup and hold checks.

| design | setup WNS ours / OpenSTA (ns) | diff | hold WNS ours / OpenSTA (ns) | diff | runtime |
|---|---|---|---|---|---|
| mac8 | 10.4246 / 10.4478 | -0.22% | 0.4797 / 0.4768 | +0.6% | 0.2 s |
| array4x4 | 9.7968 / 9.7930 | +0.04% | 0.4816 / 0.4793 | +0.5% | 1.9 s |
| ws4x4 | 3.3149 / 3.3231 | -0.25% | 0.4642 / 0.4636 | +0.1% | 1.7 s |
| ws8x8 | 3.4500 / 3.4539 | -0.11% | 0.4483 / 0.4479 | +0.1% | 6.4 s |
| ws16x16 | 3.5864 / 3.5885 | -0.06% | 0.4548 / 0.4541 | +0.15% | 103 s |

The Phase 5 target (WNS within 5% of OpenSTA) is met on every design, by more than an order of magnitude.
Per-instance worst setup slack against OpenSTA's `slack_max`: mac8 median 14 ps, worst 26 ps; ws4x4 (5,469
instances) median 9 ps, 95th percentile 31 ps, worst 76 ps. Remaining differences come from the stated
simplifications: no effective-capacitance reduction (we load the driver with the whole net), a root-sum-square
wire-slew model, no clock reconvergence pessimism removal. Clock-tree dummy loads (`clkload*`, no outputs) get a
slack from OpenSTA but not from us.

## Power (`power.py`) against OpenSTA `report_power`

Same timing, plus switching activity. Inputs toggle 0.1 times per period, the clock twice.

| design | Sequential | Combinational | Clock | Total ours / OpenSTA |
|---|---|---|---|---|
| mac8 | -0.1% | -1.6% | -1.3% | 0.182 / 0.184 mW (-1.2%) |
| array4x4 | +0.0% | -0.7% | -1.2% | 3.200 / 3.221 mW (-0.7%) |
| ws4x4 | -0.0% | -0.3% | -1.2% | 5.403 / 5.437 mW (-0.6%) |
| ws8x8 | -0.0% | -0.4% | -1.3% | 21.66 / 21.81 mW (-0.7%) |

Two findings on the way:
- The first version used Najm's transition density for gates (the sum over inputs of P(Boolean difference) x input
  density). That counts glitches, because it treats every input change as arriving at its own moment. On mac8's
  multiplier combinational power came out 5x OpenSTA's (total +257%). A zero-delay model, in which all inputs change
  together at the clock edge, matches OpenSTA group by group. Both models stay selectable in the view as a lesson
  about glitch power.
- Clock-tree dummy loads have no output net but OpenSTA still charges their internal power; skipping them made the
  Clock group 18% low on ws4x4.

## Placement (`placer.py`) against OpenROAD

Quadratic placement (Bound2Bound net model, conjugate gradient), SimPL-style look-ahead legalisation for spreading,
Tetris legalisation, greedy same-width swaps. Wirelength is half-perimeter over cell centres, measured the same way on
OpenROAD's final placement (clock-tree cells and clock nets excluded from both).

| design | cells | HPWL ours / OpenROAD (um) | ratio | runtime |
|---|---|---|---|---|
| mac8 | 392 | 7,371 / 6,102 | 1.21 | 3.5 s |
| ws4x4 | 4,903 | 131,593 / 107,231 | 1.23 | 75 s |

All placements are legal (rows, sites, no overlap, no cell on a well tap; tested). The first spreading method,
FastPlace-style cell shifting, gave 2.3x OpenROAD's wirelength: it pushed every bin toward equal density, scattering
the design over the whole core. Look-ahead legalisation (spread only around over-full bins, by recursive bisection
in coordinate order) brought it to 1.24x; swaps to 1.21x. OpenROAD (RePlAce, Nesterov on an electrostatic density)
remains about 20% better; the educational placer is capped at 20,000 cells.

## Global routing (`router.py`) against OpenROAD

2D GCell grid at the DEF's GCell size; edge capacity from the met1-met5 track pitches in the tech LEF, minus a layer
adjustment (0.5 assumed as the ORFS default, unverified). Nets split by a Manhattan minimum spanning tree, pattern
routed (best L), then PathFinder negotiation with A* for overflowed connections.

| design | ours | OpenROAD detailed route | OpenROAD global-route estimate | congestion vs OpenROAD routing heatmap |
|---|---|---|---|---|
| mac8 | 6,872 um | 6,981 um (-1.6%) | 12,357 um | r = 0.77 |
| ws4x4 | 126,470 um | 128,481 um (-1.6%) | 217,494 um | r = 0.73 |

OpenROAD's own global-route wirelength is 1.7-1.8x the wire finally drawn, so the detailed-route length is the fair
comparison. At the flow's capacity these designs do not congest and negotiation never runs. Squeezed to an
adjustment of 0.70, mac8 starts with 24 overflowed edges and negotiation clears them in two rounds (wirelength
+4%); at 0.80 it stalls near 20, i.e. the squeezed grid has too little capacity in places.

## Synthesis (`synth.py`) against Yosys + ABC

Yosys (the bundled amaranth-yosys build, which has only the front end: `read_verilog; proc; opt_expr`) gives
word-level cells. We flatten, bit-blast into an AND-inverter graph (adders as full/half-adder cells, signed
multiplies in Baugh-Wooley form with Wallace compression), and map by 4-input cuts to SKY130 cells. Both netlists
are timed by our STA without wires at the run's clock (20 ns mac8, 10 ns ws4x4).

| design | ours: adders / mapping | cells | area (um^2) | setup slack, no wires (ns) |
|---|---|---|---|---|
| mac8 | ripple / area | 216 | 2,671 | 7.75 |
| mac8 | ripple / delay | 239 | 2,733 | 7.77 |
| mac8 | prefix / area | 392 | 3,458 | 9.46 |
| mac8 | prefix / delay | 401 | 3,616 | 9.69 |
| mac8 | **Yosys + ABC** | 377 | 3,762 | 10.79 |
| ws4x4 | ripple / area | 5,004 | 66,849 | 0.54 |
| ws4x4 | ripple / delay | 5,224 | 67,270 | 0.55 |
| ws4x4 | prefix / area | 7,580 | 77,419 | 1.85 |
| ws4x4 | prefix / delay | 7,628 | 81,628 | 2.09 |
| ws4x4 | **Yosys + ABC** | 5,371 | 60,528 | 3.22 |

Every mapping equals its AND-inverter graph on random vectors, and the graphs match the designs' Python models cycle
by cycle (mac8 over 2,000 cycles; ws4x4 with random load/enable). The adder structure moves delay far more than the
mapping goal does. ABC still wins: on ws4x4 it is both smaller and faster than any of our four variants; on mac8
the prefix/delay variant is 4% smaller but its logic is about 20% slower. ABC restructures logic
(rewriting, balancing, choice nodes) where we only map the graph as built.

### A bug this found outside the engines

Checking the ws4x4 graph against `generators/systolic/model.py` with random `load` and `en` failed whenever both
were set in one cycle: the model computed with the newly loaded weight, while the hardware (every register updates
on the same edge) uses the weight it held before. The GEMM schedule never asserts both, so the cocotb tests could not
see it. The model now uses the old weight, and a test covers mixed cycles.

## What we would do next
- STA: effective capacitance for resistive nets; CRPR; recovery/removal checks.
- Placer: a Nesterov/electrostatic global placer to close the last 20%.
- Router: Steiner trees (FLUTE-like) and layer assignment; real pin positions from LEF.
- Synthesis: AIG rewriting and balancing before mapping; area recovery passes.
