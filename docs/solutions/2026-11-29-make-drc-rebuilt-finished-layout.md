# `make drc` on a copied, edited run re-ran ORFS's final report and overwrote the edit

**Symptom.** Strap-cut probe run `20261129T121256Z-dr_k0_p0-sky130` removed 4 VDD met4 segments and wrote
6_final.odb and 6_final.def. PSM, run right after, saw the cut: the worst drop rose from 66 µV to 124 µV. But the
fetched 6_final.def was byte-identical to the uncut base, and chip-tdl's b1 came out unchanged. The drc stage took
612 s, against 124 s once fixed.

**Cause.** The DRC target depends on `6_final.gds`, which depends on `6_1_merged.gds`, then `6_final.def`, then
`$(LOG_DIR)/6_report.log`, then `6_1_fill.odb`, then `5_route.odb`, and so on. In the copied run folder, make judged
`6_report.log` out of date and re-ran `final_report`. That rewrote 6_final.odb, def, sdc, spef and v from the uncut
`6_1_fill.odb` (file times 04:24-04:25, after the cut at 04:13 and the GDS at 04:17). It is unclear which layout
DRC checked, so that run is invalid.

**Fix (`backend/flow/strap_cut.py`).**
- Pass GNU make's `-o FILE` ("do not remake this file, and nothing because of it") for `6_report.log` on `do-gds`.
  On `drc`, also pass it for `6_final.def`, `6_1_merged.gds` and `6_final.gds`.
- After every run, `verify_cut` checks that the final DEF still lacks every removed segment and that the GDS and the
  DRC report are newer than that DEF. A run that fails this check is refused.

**Rule.** Running any ORFS make target on a finished run after editing its results can re-run earlier steps. Hold
the finished files with `-o`, and check file times afterwards.
