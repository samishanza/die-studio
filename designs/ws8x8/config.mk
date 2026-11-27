# OpenROAD-flow-scripts design config for ws8x8 on SKY130 HD.
# Variable names follow ORFS docs; unverified against the pinned image until the first pull (decision D2).
# DESIGN_CONFIG is passed on the make command line, so this folder is found from it.
DESIGN_DIR := $(patsubst %/,%,$(dir $(abspath $(DESIGN_CONFIG))))

export DESIGN_NAME     = ws8x8
export DESIGN_NICKNAME = ws8x8
export PLATFORM        = sky130hd

export VERILOG_FILES = $(DESIGN_DIR)/src/ws8x8.v
export SDC_FILE      = $(DESIGN_DIR)/constraint.sdc

export CORE_UTILIZATION = 40
export PLACE_DENSITY    = 0.60
