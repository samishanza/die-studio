# Die Studio Phase 3 features: runs inside the ORFS image after the flow, before intermediate ODBs are pruned, via
#   make ... run RUN_SCRIPT=/work/backend/flow/tcl/place_def.tcl RUN_LOG_NAME_STEM=die_place_def
# Loads 3_place.odb (after global and detailed placement, before CTS and timing repair) and writes the placement as
# DEF plus OpenROAD's placement-stage feature maps into $REPORTS_DIR/die_place_def/. These are features, not labels.

source $::env(SCRIPTS_DIR)/load.tcl
source [file dirname [info script]]/_steps.tcl
load_design 3_place.odb

set out $::env(REPORTS_DIR)/die_place_def
die_open_status $out

step def { write_def $out/3_place.def }
foreach hm {Placement RUDY Pin} {
  step heatmap_$hm { gui::dump_heatmap $hm $out/heatmap_$hm.csv }
}
step macros {
  set f [open $out/macros.tsv w]
  puts $f "instance\tmaster\tx0\ty0\tx1\ty1"
  foreach inst [[ord::get_db_block] getInsts] {
    if { [[$inst getMaster] isBlock] } {
      set b [$inst getBBox]
      puts $f "[$inst getName]\t[[$inst getMaster] getName]\t[$b xMin]\t[$b yMin]\t[$b xMax]\t[$b yMax]"
    }
  }
  close $f
}
close $status
puts "die-place-def done"
