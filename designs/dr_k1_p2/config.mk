# Macro dose-response: ws4x4 + 1 x cim_16x4_w4x4, placement 2 (generators/macro_dose.py).
DESIGN_DIR := $(patsubst %/,%,$(dir $(abspath $(DESIGN_CONFIG))))

export DESIGN_NAME     = dr_top
export DESIGN_NICKNAME = dr_k1_p2
export PLATFORM        = sky130hd

export VERILOG_FILES = $(DESIGN_DIR)/src/dr_top.v $(DESIGN_DIR)/src/ws4x4.v $(DESIGN_DIR)/src/cim_16x4_w4x4_stub.v
export SDC_FILE      = $(DESIGN_DIR)/constraint.sdc
export ADDITIONAL_LEFS = $(DESIGN_DIR)/macro/cim_16x4_w4x4.lef
export ADDITIONAL_LIBS = $(DESIGN_DIR)/macro/cim_16x4_w4x4.lib
export GDS_ALLOW_EMPTY = cim_16x4_w4x4
export MACRO_PLACEMENT_TCL = $(DESIGN_DIR)/macros.tcl

export DIE_AREA  = 0 0 560 560
export CORE_AREA = 10 10 550 550
export PLACE_DENSITY = 0.60
