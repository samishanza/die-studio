# POST_PDN_TCL for macro dose v2 (generators/macro_dose_v2.py), run right after pdngen in the floorplan step
# (ORFS scripts/pdn.tcl: source_step_tcl POST PDN).
#   DIE_STRAP_CUTS_FILE  optional: remove VDD met4 strap intervals, as strap_cut_post_pdn.tcl does
#   DIE_PDN_DEF          optional, any non-empty value: write $RESULTS_DIR/2_pdn.def (the power grid as built, before
#                        placement). The run prune deletes [1-5]_*.odb, so this DEF is what b1 is computed from.
source /work/backend/flow/tcl/strap_cut_lib.tcl
if { [info exists ::env(DIE_STRAP_CUTS_FILE)] && [file size $::env(DIE_STRAP_CUTS_FILE)] > 0 } {
  die_cut_straps $::env(DIE_STRAP_CUTS_FILE) VDD met4
}
if { [info exists ::env(DIE_PDN_DEF)] && $::env(DIE_PDN_DEF) ne "" } {
  write_def $::env(RESULTS_DIR)/2_pdn.def
  puts "die-pdn-def written $::env(RESULTS_DIR)/2_pdn.def"
}
