# Macro dose v2: dv2c_t95_k4_lvs (generators/macro_dose_v2.py). LVS branch test: combined CDL (platform + SRAM .lvs.sp); otherwise dv2c_t95_k4
DESIGN_DIR := $(patsubst %/,%,$(dir $(abspath $(DESIGN_CONFIG))))

export DESIGN_NAME     = dv2_top
export DESIGN_NICKNAME = dv2c_t95_k4_lvs
export PLATFORM        = sky130hd

export VERILOG_FILES = $(DESIGN_DIR)/src/dv2_top.v $(DESIGN_DIR)/src/ws8x8.v $(DESIGN_DIR)/src/sky130_sram_1kbyte_1rw1r_32x256_8_stub.v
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
export ADDITIONAL_LEFS = $(DESIGN_DIR)/../../macros/vlsida/sky130_sram_1kbyte_1rw1r_32x256_8/sky130_sram_1kbyte_1rw1r_32x256_8.lef
export ADDITIONAL_LIBS = $(DESIGN_DIR)/../../macros/vlsida/sky130_sram_1kbyte_1rw1r_32x256_8/sky130_sram_1kbyte_1rw1r_32x256_8_TT_1p8V_25C.lib
export MACRO_PLACEMENT_TCL = $(DESIGN_DIR)/macros.tcl
export ADDITIONAL_GDS = $(DESIGN_DIR)/../../macros/vlsida/sky130_sram_1kbyte_1rw1r_32x256_8/sky130_sram_1kbyte_1rw1r_32x256_8.gds
export CDL_FILES = $(DESIGN_DIR)/../../macros/vlsida/sky130_sram_1kbyte_1rw1r_32x256_8/sky130_sram_1kbyte_1rw1r_32x256_8.lvs.sp
export DIE_VSRC_FILE = $(DESIGN_DIR)/bumps_vdd.csv
export DIE_VCD_FILE = /work/runs/vcd/k4_c0_t9.5/dv2.vcd
export DIE_VCD_SCOPE = tb/dut
export DIE_CDL_MASTERS = /work/macros/vlsida/sky130_sram_1kbyte_1rw1r_32x256_8/sky130_sram_1kbyte_1rw1r_32x256_8.lvs.sp
