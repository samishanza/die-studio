# OpenROAD-flow-scripts design config for v2_ws6x6_i8_p1 on SKY130 HD.
# Variable names follow ORFS docs; unverified against the pinned image until the first pull (decision D2).
# DESIGN_CONFIG is passed on the make command line, so this folder is found from it.
DESIGN_DIR := $(patsubst %/,%,$(dir $(abspath $(DESIGN_CONFIG))))

export DESIGN_NAME     = v2_ws6x6_i8_p1
export DESIGN_NICKNAME = v2_ws6x6_i8_p1
export PLATFORM        = sky130hd

export VERILOG_FILES = $(DESIGN_DIR)/src/v2_ws6x6_i8_p1.v
export SDC_FILE      = $(DESIGN_DIR)/constraint.sdc

export CORE_UTILIZATION = 40
export PLACE_DENSITY    = 0.60
