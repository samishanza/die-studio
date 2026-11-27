# ORFS config for cimtile: a CIM macro (abstract LEF/Liberty estimate, no GDS) with registered I/O.
DESIGN_DIR := $(patsubst %/,%,$(dir $(abspath $(DESIGN_CONFIG))))

export DESIGN_NAME     = cimtile
export DESIGN_NICKNAME = cim16x4
export PLATFORM        = sky130hd

export VERILOG_FILES = $(DESIGN_DIR)/src/cimtile.v $(DESIGN_DIR)/src/cim_16x4_w4x4_stub.v
export SDC_FILE      = $(DESIGN_DIR)/constraint.sdc

export ADDITIONAL_LEFS = $(DESIGN_DIR)/macro/cim_16x4_w4x4.lef
export ADDITIONAL_LIBS = $(DESIGN_DIR)/macro/cim_16x4_w4x4.lib
export GDS_ALLOW_EMPTY = cim_16x4_w4x4

export DIE_AREA  = 0 0 260 260
export CORE_AREA = 10 10 250 250
export PLACE_DENSITY = 0.60
