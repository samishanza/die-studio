# Die Studio: the power grid's vias at their DEF positions, and the hard macros, from the loaded block.
#   vias_<net>.csv: via, bottom_layer, top_layer, x_um, y_um (via origin, as placed), xmin..ymax_um (bounding box)
#   macros.csv:     instance, master, x_um, y_um, w_um, h_um, orient (block masters only)
# PSM attaches some vias to nearby existing nodes (docs/solutions/2026-11-29-psm-via-snapping.md); these files give
# the true positions so labels can be built at them. The odb calls were checked in the pinned OpenROAD (93e80ffb).

proc die_export_vias { net_name out } {
  set block [ord::get_db_block]
  set dbu [$block getDefUnits]
  set net [$block findNet $net_name]
  set f [open $out w]
  puts $f "via,bottom_layer,top_layer,x_um,y_um,xmin_um,ymin_um,xmax_um,ymax_um"
  set n 0
  foreach sw [$net getSWires] {
    foreach b [$sw getWires] {
      if { ![$b isVia] } { continue }
      set v [$b getTechVia]
      if { $v eq "NULL" } { set v [$b getBlockVia] }
      lassign [$b getViaXY] x y
      puts $f [join [list [$v getName] [[$v getBottomLayer] getName] [[$v getTopLayer] getName] \
        [expr {double($x) / $dbu}] [expr {double($y) / $dbu}] [expr {double([$b xMin]) / $dbu}] \
        [expr {double([$b yMin]) / $dbu}] [expr {double([$b xMax]) / $dbu}] [expr {double([$b yMax]) / $dbu}]] ,]
      incr n
    }
  }
  close $f
  puts "die-vias $net_name $n"
  return $n
}

proc die_export_macros { out } {
  set block [ord::get_db_block]
  set dbu [$block getDefUnits]
  set f [open $out w]
  puts $f "instance,master,x_um,y_um,w_um,h_um,orient"
  set n 0
  foreach inst [$block getInsts] {
    set m [$inst getMaster]
    if { ![$m isBlock] } { continue }
    set bb [$inst getBBox]
    puts $f [join [list [$inst getName] [$m getName] [expr {double([$bb xMin]) / $dbu}] \
      [expr {double([$bb yMin]) / $dbu}] [expr {double([$bb getDX]) / $dbu}] [expr {double([$bb getDY]) / $dbu}] \
      [$inst getOrient]] ,]
    incr n
  }
  close $f
  puts "die-macros $n"
  return $n
}
