# POST_PDN_TCL for the strap-removal re-flow check: the same cut as strap_cut.tcl, applied right after pdngen,
# before placement and routing (ORFS scripts/pdn.tcl: source_step_tcl POST PDN).
source /work/backend/flow/tcl/strap_cut_lib.tcl
if { [file size $::env(DIE_STRAP_CUTS_FILE)] > 0 } {
  die_cut_straps $::env(DIE_STRAP_CUTS_FILE) VDD met4
}
