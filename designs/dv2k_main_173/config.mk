# Macro dose v2: dv2k_main_173 (generators/macro_dose_v2.py). b1 candidate (cut_cross)
DESIGN_DIR := $(patsubst %/,%,$(dir $(abspath $(DESIGN_CONFIG))))

export DESIGN_NAME     = dv2_top
export DESIGN_NICKNAME = dv2k_main_173
export PLATFORM        = sky130hd

export VERILOG_FILES = $(DESIGN_DIR)/src/dv2_top.v $(DESIGN_DIR)/src/ws8x8.v
export SDC_FILE      = $(DESIGN_DIR)/constraint.sdc
export PDN_TCL       = $(DESIGN_DIR)/pdn.tcl
export DIE_M4_WIDTH = 1.6
export DIE_M4_PITCH = 400.0
export DIE_M5_WIDTH = 1.6
export DIE_M5_PITCH = 400.0
export DIE_AREA  = 0 0 1200 1200
export CORE_AREA = 10 10 1190 1190
export PLACE_DENSITY = 0.6
export GPL_RANDOM_SEED = 0
export DIE_VSRC_FILE = $(DESIGN_DIR)/bumps_vdd.csv
export DIE_STRAP_CUTS_FILE = $(DESIGN_DIR)/cuts.txt
export POST_PDN_TCL = /work/backend/flow/tcl/post_pdn.tcl
export DIE_PDN_DEF = 1
