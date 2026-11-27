# cocotb 1.9 + Icarus Verilog. Writes results.xml and ws8x8.vcd here.
SIM ?= icarus
TOPLEVEL_LANG = verilog
VERILOG_SOURCES = $(abspath ../src/ws8x8.v) $(abspath dump.v)
TOPLEVEL = ws8x8
MODULE = test_ws8x8
COMPILE_ARGS += -s dump
include $(shell cocotb-config --makefiles)/Makefile.sim
