# Die Studio power-grid export: runs inside the ORFS image on a finished run, via
#   make ... run RUN_SCRIPT=/work/backend/flow/tcl/pg_export.tcl RUN_LOG_NAME_STEM=die_pg_export
# For each source model in PG_SOURCE_TYPES (default "BUMPS FULL"; PSM's own default is BUMPS), writes into
# $REPORTS_DIR/die_pg/<type>/:
#   pg_VDD.sp          PSM's network (write_pg_spice): resistors, current sinks per instance terminal, V sources
#   inst_voltage.csv   PSM's per-instance-terminal voltages (analyze_power_grid -voltage_file)
#   branch_current.csv PSM's per-connection currents (analyze_power_grid -enable_em -em_outfile)
# and into $REPORTS_DIR/die_pg/: vias_VDD.csv (DEF via positions) and macros.csv (via_export_lib.tcl).
# PSM's IR summary for each type is in the log, after "die-pg <type> begin".
# Every command was checked with `help` in the pinned build (OpenROAD 93e80ffb); a failure is recorded in status.txt.

source $::env(SCRIPTS_DIR)/load.tcl
load_design 6_final.odb
set_propagated_clock [all_clocks]
puts "die-pg parasitics: [orfs_load_parasitics 6_final]"
if { [info exists ::env(DIE_VCD_FILE)] && $::env(DIE_VCD_FILE) ne "" } {
  set scope_args {}
  if { [info exists ::env(DIE_VCD_SCOPE)] } { set scope_args [list -scope $::env(DIE_VCD_SCOPE)] }
  read_vcd {*}$scope_args $::env(DIE_VCD_FILE)
  puts "die-pg activity: VCD $::env(DIE_VCD_FILE)"
  catch { report_activity_annotation }
}

set vsrc_args {}
if { [info exists ::env(DIE_VSRC_FILE)] && $::env(DIE_VSRC_FILE) ne "" } {
  set vsrc_args [list -vsrc $::env(DIE_VSRC_FILE)] ;# explicit bump sites (macro dose v2 calibration)
  puts "die-pg sources: vsrc $::env(DIE_VSRC_FILE)"
}
set types "BUMPS FULL"
if { [info exists ::env(PG_SOURCE_TYPES)] } { set types $::env(PG_SOURCE_TYPES) }
set root $::env(REPORTS_DIR)/die_pg
file mkdir $root
set status [open $root/status.txt w]

foreach t $types {
  set out $root/$t
  file mkdir $out
  puts "die-pg $t begin"
  if { [catch {
    analyze_power_grid -net VDD -source_type $t {*}$vsrc_args -voltage_file $out/inst_voltage.csv -enable_em \
      -em_outfile $out/branch_current.csv
    write_pg_spice -net VDD -source_type $t {*}$vsrc_args $out/pg_VDD.sp
  } err] } {
    puts $status "$t\tFAIL\t[string map {"\n" " "} $err]"
    puts "die-pg $t FAIL: $err"
  } else {
    puts $status "$t\tOK"
  }
  puts "die-pg $t end"
  flush $status
}
report_power -digits 8 > $root/power.txt
# True via positions and the hard macros, so labels can be built at real via positions with macro currents
source /work/backend/flow/tcl/via_export_lib.tcl
if { [catch { die_export_vias VDD $root/vias_VDD.csv; die_export_macros $root/macros.csv } err] } {
  puts "die-pg via/macro export FAIL: $err"
}
close $status
puts "die-pg done"
