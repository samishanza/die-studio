# cocotb 1.9 + Icarus Verilog. Writes results.xml and ws16x16.vcd here.
SIM ?= icarus
TOPLEVEL_LANG = verilog
VERILOG_SOURCES = $(abspath ../src/ws16x16.v) $(abspath dump.v)
TOPLEVEL = ws16x16
MODULE = test_ws16x16
COMPILE_ARGS += -s dump
include $(shell cocotb-config --makefiles)/Makefile.sim
