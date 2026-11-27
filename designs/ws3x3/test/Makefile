# cocotb 1.9 + Icarus Verilog. Writes results.xml and ws3x3.vcd here.
SIM ?= icarus
TOPLEVEL_LANG = verilog
VERILOG_SOURCES = $(abspath ../src/ws3x3.v) $(abspath dump.v)
TOPLEVEL = ws3x3
MODULE = test_ws3x3
COMPILE_ARGS += -s dump
include $(shell cocotb-config --makefiles)/Makefile.sim
