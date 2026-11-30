# Read-only export for finished runs: openroad -no_init -exit via_export.tcl, with DIE_ODB (a finished run's
# 6_final.odb, opened and never written) and DIE_OUT (a folder outside the run). Writes vias_VDD.csv and macros.csv.
source /work/backend/flow/tcl/via_export_lib.tcl
read_db $::env(DIE_ODB)
file mkdir $::env(DIE_OUT)
die_export_vias VDD $::env(DIE_OUT)/vias_VDD.csv
die_export_macros $::env(DIE_OUT)/macros.csv
