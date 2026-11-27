###############################################################################
# Created by write_sdc
###############################################################################
current_design mac8
###############################################################################
# Timing Constraints
###############################################################################
create_clock -name clk -period 20.0000 [get_ports {clk}]
set_propagated_clock [get_clocks {clk}]
set_input_delay 4.0000 -clock [get_clocks {clk}] -add_delay [get_ports {a[0]}]
set_input_delay 4.0000 -clock [get_clocks {clk}] -add_delay [get_ports {a[1]}]
set_input_delay 4.0000 -clock [get_clocks {clk}] -add_delay [get_ports {a[2]}]
set_input_delay 4.0000 -clock [get_clocks {clk}] -add_delay [get_ports {a[3]}]
set_input_delay 4.0000 -clock [get_clocks {clk}] -add_delay [get_ports {a[4]}]
set_input_delay 4.0000 -clock [get_clocks {clk}] -add_delay [get_ports {a[5]}]
set_input_delay 4.0000 -clock [get_clocks {clk}] -add_delay [get_ports {a[6]}]
set_input_delay 4.0000 -clock [get_clocks {clk}] -add_delay [get_ports {a[7]}]
set_input_delay 4.0000 -clock [get_clocks {clk}] -add_delay [get_ports {b[0]}]
set_input_delay 4.0000 -clock [get_clocks {clk}] -add_delay [get_ports {b[1]}]
set_input_delay 4.0000 -clock [get_clocks {clk}] -add_delay [get_ports {b[2]}]
set_input_delay 4.0000 -clock [get_clocks {clk}] -add_delay [get_ports {b[3]}]
set_input_delay 4.0000 -clock [get_clocks {clk}] -add_delay [get_ports {b[4]}]
set_input_delay 4.0000 -clock [get_clocks {clk}] -add_delay [get_ports {b[5]}]
set_input_delay 4.0000 -clock [get_clocks {clk}] -add_delay [get_ports {b[6]}]
set_input_delay 4.0000 -clock [get_clocks {clk}] -add_delay [get_ports {b[7]}]
set_input_delay 4.0000 -clock [get_clocks {clk}] -add_delay [get_ports {clear}]
set_input_delay 4.0000 -clock [get_clocks {clk}] -add_delay [get_ports {en}]
set_input_delay 4.0000 -clock [get_clocks {clk}] -add_delay [get_ports {rst}]
set_output_delay 4.0000 -clock [get_clocks {clk}] -add_delay [get_ports {acc[0]}]
set_output_delay 4.0000 -clock [get_clocks {clk}] -add_delay [get_ports {acc[10]}]
set_output_delay 4.0000 -clock [get_clocks {clk}] -add_delay [get_ports {acc[11]}]
set_output_delay 4.0000 -clock [get_clocks {clk}] -add_delay [get_ports {acc[12]}]
set_output_delay 4.0000 -clock [get_clocks {clk}] -add_delay [get_ports {acc[13]}]
set_output_delay 4.0000 -clock [get_clocks {clk}] -add_delay [get_ports {acc[14]}]
set_output_delay 4.0000 -clock [get_clocks {clk}] -add_delay [get_ports {acc[15]}]
set_output_delay 4.0000 -clock [get_clocks {clk}] -add_delay [get_ports {acc[16]}]
set_output_delay 4.0000 -clock [get_clocks {clk}] -add_delay [get_ports {acc[17]}]
set_output_delay 4.0000 -clock [get_clocks {clk}] -add_delay [get_ports {acc[18]}]
set_output_delay 4.0000 -clock [get_clocks {clk}] -add_delay [get_ports {acc[19]}]
set_output_delay 4.0000 -clock [get_clocks {clk}] -add_delay [get_ports {acc[1]}]
set_output_delay 4.0000 -clock [get_clocks {clk}] -add_delay [get_ports {acc[2]}]
set_output_delay 4.0000 -clock [get_clocks {clk}] -add_delay [get_ports {acc[3]}]
set_output_delay 4.0000 -clock [get_clocks {clk}] -add_delay [get_ports {acc[4]}]
set_output_delay 4.0000 -clock [get_clocks {clk}] -add_delay [get_ports {acc[5]}]
set_output_delay 4.0000 -clock [get_clocks {clk}] -add_delay [get_ports {acc[6]}]
set_output_delay 4.0000 -clock [get_clocks {clk}] -add_delay [get_ports {acc[7]}]
set_output_delay 4.0000 -clock [get_clocks {clk}] -add_delay [get_ports {acc[8]}]
set_output_delay 4.0000 -clock [get_clocks {clk}] -add_delay [get_ports {acc[9]}]
###############################################################################
# Environment
###############################################################################
###############################################################################
# Design Rules
###############################################################################
