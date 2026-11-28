# Shared by Die Studio's Tcl steps: run a block, record OK or FAIL (with the error) in status.txt, never stop.
proc die_open_status { dir } {
  global status
  file mkdir $dir
  set status [open $dir/status.txt w]
}
proc step { name body } {
  global status
  if { [catch { uplevel 1 $body } err] } {
    puts $status "$name\tFAIL\t[string map {"\n" " "} $err]"
    puts "die-step $name FAIL: $err"
  } else {
    puts $status "$name\tOK"
    puts "die-step $name OK"
  }
  flush $status
}
