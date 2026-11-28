# What the "Routing" congestion heatmap measures (code read, 2026-11-27)

**Question.** The congestion predictor's label has been described as OpenROAD's Routing heatmap "after detailed
routing". OpenROAD's docs do not say what that heatmap measures. Settled here by reading the source at the exact
commit in our pinned image.

**Versions.** Image `openroad/orfs@sha256:b7be8a1b…` = ORFS commit `8ba54e723175` (2026-11-26), whose
`tools/OpenROAD` submodule is OpenROAD commit `93e80ffb10e3`.

## Finding

The heatmap named "Routing" is `grt::RoutingCongestionDataSource` (`grt/src/heatMap.cpp`, registered as
"Routing Congestion" / short name "Routing"). Its base class is `web::GlobalRoutingDataSource`. For each GCell it
reads `dbGCellGrid` usage and capacity:

- per direction, congestion = usage / capacity (-1, skipped, when capacity is 0);
- with Direction = All (the default, and what our `gui::dump_heatmap Routing` call uses), the value is
  **max(horizontal, vertical) congestion × 100**; Type = Congestion is the default;
- values are area-weighted onto the dump grid (`combineMapData`).

The only code that writes `dbGCellGrid` usage and capacity is the **global router** (`GlobalRouter::updateDbCongestion`
via FastRoute or CUGR, or `updateDbCongestionFromGuides` when a design is loaded with route guides but no stored
grid). The detailed router does not write it.

Our extract step (`backend/flow/tcl/extract.tcl`) loads `6_final.odb`, which is after detailed routing, and dumps
that grid. **So the label is global-routing congestion (max of H/V demand over capacity, in percent), read after
detailed routing, not a detailed-routing quantity.** It reflects the routing state stored by `5_1_grt`.

## Consequences

- Every description of the label as "congestion after detailed routing" or "post-detailed-route congestion" is wrong
  in what it implies. The numbers in `2026-11-27-dse-and-ml-first-results.md` and `explore/ml/congestion.json` are
  unchanged; their label description is corrected there by a dated erratum.
- The Phase 3 pre-registration is amended (Amendment 1) to name two labels explicitly: a global-route label built in
  our own code from the post-`5_1_grt` grid, and a separate post-detailed-route usage label from the routed DEF.
- The global-route ratio matches the literature's usual label family (global-route demand/overflow), so it is the
  primary label. Comparisons with CircuitNet stay qualitative: different tool (Innovus), node and definition.
- Small point to check when the label code is written: whether `5_1_grt.odb` and `6_final.odb` hold identical grids
  (timing repair after global routing could re-run incremental global routing). The amended label reads the grid
  right after `5_1_grt`, which removes the question.

Sources read (BSD-3-Clause, read-only): `grt/src/heatMap.cpp`, `grt/src/GlobalRouter.cpp` (functions
`updateDbCongestion`, `updateDbCongestionFromGuides`, `loadGuidesFromDB`), code search for every caller of
`dbGCellGrid::setUsage`.
