SIM ?= icarus
TOPLEVEL_LANG = verilog
VERILOG_SOURCES = $(abspath ../src/cimtile.v) $(abspath ../sim/cim_16x4_w4x4.v)
TOPLEVEL = cimtile
MODULE = test_cim
WAVES ?= 0
include $(shell cocotb-config --makefiles)/Makefile.sim
