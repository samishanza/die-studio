# A met3 routing cap fails floorplan on sky130hd (ODB-0137)

**Symptom.** `make floorplan` with `MAX_ROUTING_LAYER=met3` stops right after `source .../sky130hd/fastroute.tcl`:
`[ERROR ODB-0137] In argument -clock_layers, min routing layer is greater than max routing layer.`

**Cause.** sky130hd's `config.mk` sets `MIN_CLK_ROUTING_LAYER ?= met3`; `fastroute.tcl` calls
`set_routing_layers -clock $MIN_CLK_ROUTING_LAYER-$MAX_ROUTING_LAYER`, which a met3 cap leaves without a range.
floorplan sources `fastroute.tcl`, so the error shows up there rather than in global routing.

**Fix.** Pass `MIN_CLK_ROUTING_LAYER=met2` whenever the cap is met3 (`backend/flow/knobs.py`, `make_overrides`).
Found in the Phase 1 pilot; recorded as Amendment 3 of the accelerator v2 pre-registration.
