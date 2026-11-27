# cocotb 1.9 + Icarus Verilog. Writes results.xml and ws4x4.vcd here.
SIM ?= icarus
TOPLEVEL_LANG = verilog
VERILOG_SOURCES = $(abspath ../src/ws4x4.v) $(abspath dump.v)
TOPLEVEL = ws4x4
MODULE = test_ws4x4
COMPILE_ARGS += -s dump
include $(shell cocotb-config --makefiles)/Makefile.sim
