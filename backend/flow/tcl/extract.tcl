# Die Studio extraction step: runs inside the ORFS image after `finish`, via
#   make ... run RUN_SCRIPT=/work/backend/flow/tcl/extract.tcl RUN_LOG_NAME_STEM=die_extract
# Loads 6_final.odb the way ORFS does, then writes tool reports for Phase 3 views into $REPORTS_DIR/die_extract/.
# Every step is wrapped in catch: a command this OpenROAD build lacks is recorded in status.txt, never guessed.

source $::env(SCRIPTS_DIR)/load.tcl
load_design 6_final.odb
set_propagated_clock [all_clocks]
puts "die-extract parasitics: [orfs_load_parasitics 6_final]"

set out $::env(REPORTS_DIR)/die_extract
file mkdir $out
set status [open $out/status.txt w]

# Optional switching activity (macro dose v2): an RTL VCD from generators/macro_dose_v2_vcd.py. Without it the flow's
# default activity is used, as before. Power computed from it is an estimate; coverage goes to activity.txt.
if { [info exists ::env(DIE_VCD_FILE)] && $::env(DIE_VCD_FILE) ne "" } {
  set scope_args {}
  if { [info exists ::env(DIE_VCD_SCOPE)] } { set scope_args [list -scope $::env(DIE_VCD_SCOPE)] }
  read_vcd {*}$scope_args $::env(DIE_VCD_FILE)
  puts "die-extract activity: VCD $::env(DIE_VCD_FILE)"
  if { [catch { report_activity_annotation > $out/activity.txt } err] } {
    puts $status "activity_annotation\tFAIL\t$err"
  }
}

proc step { name body } {
  global status
  if { [catch { uplevel 1 $body } err] } {
    puts $status "$name\tFAIL\t[string map {"\n" " "} $err]"
    puts "die-extract $name FAIL: $err"
  } else {
    puts $status "$name\tOK"
    puts "die-extract $name OK"
  }
  flush $status
}

# Critical paths (setup and hold), JSON if this OpenSTA supports it, text otherwise.
step paths_json {
  report_checks -path_delay max -group_path_count 10 -digits 6 -format json > $out/paths_max.json
  report_checks -path_delay min -group_path_count 10 -digits 6 -format json > $out/paths_min.json
}
step paths_text {
  report_checks -path_delay max -group_path_count 10 -fields {input_pins slew cap fanout} -digits 4 > $out/paths_max.txt
}

# Worst setup/hold slack per instance (over its pins).
step instance_slack {
  set f [open $out/instance_slack.tsv w]
  puts $f "instance\tslack_max_ns\tslack_min_ns"
  foreach inst [get_cells *] {
    set smax ""
    set smin ""
    foreach pin [get_pins -of_objects $inst] {
      set a [get_property $pin slack_max]
      set b [get_property $pin slack_min]
      if { [string is double -strict $a] && ($smax eq "" || $a < $smax) } { set smax $a }
      if { [string is double -strict $b] && ($smin eq "" || $b < $smin) } { set smin $b }
    }
    puts $f "[get_full_name $inst]\t$smax\t$smin"
  }
  close $f
}

# Power per instance, with the flow's default activity.
step instance_power {
  report_power -instances [get_cells *] -digits 8 > $out/instance_power.txt
}
step total_power {
  report_power -digits 8 > $out/power.txt
}

# IR drop needs the power-grid analysis first.
step irdrop_analysis {
  analyze_power_grid -net VDD
}

# OpenROAD heatmaps as CSV grids. The IR-drop heatmap is per layer; met1 carries the standard-cell rails.
step irdrop_layer {
  gui::set_heatmap IRDrop Layer met1
}
foreach hm {Placement Routing RUDY Power IRDrop Pin} {
  step heatmap_$hm {
    gui::dump_heatmap $hm $out/heatmap_$hm.csv
  }
}

close $status
puts "die-extract done"
