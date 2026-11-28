# Die Studio Phase 3 labels: runs inside the ORFS image after the flow, before intermediate ODBs are pruned, via
#   make ... run RUN_SCRIPT=/work/backend/flow/tcl/gr_label.tcl RUN_LOG_NAME_STEM=die_gr_label
# Loads 5_1_grt.odb, whose dbGCellGrid holds the global router's usage and capacity, and dumps the Routing heatmap
# (grt RoutingCongestionDataSource) per direction and type into $REPORTS_DIR/die_gr_label/. The primary GR label is
# max(H, V) congestion (Direction All, Type Congestion); overflow is computed from Usage and Capacity in our code.

source $::env(SCRIPTS_DIR)/load.tcl
source [file dirname [info script]]/_steps.tcl
load_design 5_1_grt.odb

set out $::env(REPORTS_DIR)/die_gr_label
die_open_status $out

foreach dir {All Horizontal Vertical} {
  foreach type {Congestion Usage Capacity} {
    if { $dir eq "All" && $type ne "Congestion" } { continue }
    step routing_${dir}_${type} {
      gui::set_heatmap Routing Direction $dir
      gui::set_heatmap Routing Type $type
      # The map is built once and cached; settings alone do not repopulate it (web/src/guiDispatch.cpp,
      # Gui::setHeatMapSetting at OpenROAD 93e80ffb). Without this every dump repeats the first map.
      gui::set_heatmap Routing rebuild
      gui::dump_heatmap Routing $out/routing_${dir}_${type}.csv
    }
  }
}
close $status
puts "die-gr-label done"
