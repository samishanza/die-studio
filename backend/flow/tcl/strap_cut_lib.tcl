# Die Studio strap removal (chip-tdl strap-removal set): remove whole met4 strap segments of a power net between
# two met5 crossings. Used post-route (strap_cut.tcl on 6_final.odb) and as POST_PDN_TCL for the re-flow check, so
# both remove exactly the same metal.
#
# The cut file holds one segment per line: "<x_dbu> <y0_dbu> <y1_dbu>", where x is the strap centreline and y0 < y1
# are the centres of the two met4-met5 vias that bound the segment. The stripe box covering it is split in two. Each
# piece keeps half the strap width past its via centre, so both vias stay fully enclosed by met4. Vias inside the
# gap are left in place: their met3-met4 stacks stay connected to met1 below. Every removed and added box is printed
# as "die-cut ..." for the record.
#
# A fourth field "whole" removes the entire stripe box that covers the segment (the strap die-wide) and adds nothing
# back; vias are left in place exactly as in the segment case. Several cuts on one strap remove it once.

proc die_cut_straps { cut_file net_name layer_name } {
  set block [ord::get_db_block]
  set net [$block findNet $net_name]
  set layer [[[ord::get_db] getTech] findLayer $layer_name]
  set f [open $cut_file r]
  set cuts [split [string trim [read $f]] "\n"]
  close $f
  set done 0
  foreach cut $cuts {
    lassign $cut x y0 y1 mode
    set whole [expr { $mode eq "whole" }]
    set hit 0
    foreach sw [$net getSWires] {
      foreach box [$sw getWires] {
        if { [$box isVia] || [$box getTechLayer] != $layer } { continue }
        set bx0 [$box xMin]; set bx1 [$box xMax]; set by0 [$box yMin]; set by1 [$box yMax]
        if { ($bx0 + $bx1) / 2 != $x || $by0 > $y0 || $by1 < $y1 || $by1 - $by0 <= $bx1 - $bx0 } { continue }
        set half [expr { ($bx1 - $bx0) / 2 }]
        set type [$box getWireShapeType]
        set dir [$box getDirection]
        puts "die-cut remove $layer_name $bx0 $by0 $bx1 $by1"
        odb::dbSBox_destroy $box
        if { $whole } {
          set hit 1
          incr done
          break
        }
        if { $y0 + $half > $by0 } {
          odb::dbSBox_create $sw $layer $bx0 $by0 $bx1 [expr { $y0 + $half }] $type $dir
          puts "die-cut add $layer_name $bx0 $by0 $bx1 [expr { $y0 + $half }]"
        }
        if { $y1 - $half < $by1 } {
          odb::dbSBox_create $sw $layer $bx0 [expr { $y1 - $half }] $bx1 $by1 $type $dir
          puts "die-cut add $layer_name $bx0 [expr { $y1 - $half }] $bx1 $by1"
        }
        set hit 1
        incr done
        break
      }
      if { $hit } { break }
    }
    if { !$hit } { error "die-cut: no $layer_name stripe of $net_name covers x=$x y=$y0..$y1" }
  }
  puts "die-cut segments $done"
  return $done
}
