# Post-route strap removal on a copied finished run (chip-tdl strap-removal set), via
#   make ... run RUN_SCRIPT=/work/backend/flow/tcl/strap_cut.tcl RUN_LOG_NAME_STEM=die_strap_cut DIE_STRAP_CUTS_FILE=...
# Placement and routing are unchanged. Only the listed VDD met4 segments are removed (strap_cut_lib.tcl). Then the
# grid is checked for connectivity, and 6_final.odb and 6_final.def are rewritten in this run's own results folder.

source $::env(SCRIPTS_DIR)/load.tcl
load_design 6_final.odb
source [file dirname [info script]]/strap_cut_lib.tcl
if { [file size $::env(DIE_STRAP_CUTS_FILE)] > 0 } {
  die_cut_straps $::env(DIE_STRAP_CUTS_FILE) VDD met4
} else {
  puts "die-cut segments 0"
}
if { [catch { check_power_grid -net VDD } err] } {
  puts "die-cut connected FAIL: $err"
  exit 1
}
puts "die-cut connected OK"
write_db $::env(RESULTS_DIR)/6_final.odb
write_def $::env(RESULTS_DIR)/6_final.def
puts "die-cut done"
