# Macro dose v2 PDN (generators/macro_dose_v2.py): the sky130hd platform grid (platforms/sky130hd/pdn.tcl at ORFS
# 8ba54e723175) with the met4/met5 strap width and pitch as parameters, and the SRAM's power pins connected.
add_global_connection -net {VDD} -inst_pattern {.*} -pin_pattern {^vccd1$} -power
add_global_connection -net {VSS} -inst_pattern {.*} -pin_pattern {^vssd1$} -ground
set_voltage_domain -name {CORE} -power {VDD} -ground {VSS}
define_pdn_grid -name {grid} -voltage_domains {CORE} -pins {met5}
add_pdn_stripe -grid {grid} -layer {met1} -width {0.48} -pitch {5.44} -offset {0} -followpins
add_pdn_stripe -grid {grid} -layer {met4} -width $::env(DIE_M4_WIDTH) -pitch $::env(DIE_M4_PITCH) \
  -offset [expr {$::env(DIE_M4_PITCH) / 2.0}]
add_pdn_stripe -grid {grid} -layer {met5} -width $::env(DIE_M5_WIDTH) -pitch $::env(DIE_M5_PITCH) \
  -offset [expr {$::env(DIE_M5_PITCH) / 2.0}]
add_pdn_connect -grid {grid} -layers {met1 met4}
add_pdn_connect -grid {grid} -layers {met4 met5}
define_pdn_grid -name {CORE_macro_grid_1} -voltage_domains {CORE} -macro \
  -orient {R0 R180 MX MY} -halo {2.0 2.0 2.0 2.0} -default -grid_over_boundary
add_pdn_connect -grid {CORE_macro_grid_1} -layers {met4 met5}
define_pdn_grid -name {CORE_macro_grid_2} -voltage_domains {CORE} -macro \
  -orient {R90 R270 MXR90 MYR90} -halo {2.0 2.0 2.0 2.0} -default -grid_over_boundary
add_pdn_connect -grid {CORE_macro_grid_2} -layers {met4 met5}
