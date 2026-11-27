# cocotb 1.9 + Icarus Verilog. Writes results.xml and mac8.vcd here.
SIM ?= icarus
TOPLEVEL_LANG = verilog
VERILOG_SOURCES = $(abspath ../src/mac8.v) $(abspath dump.v)
TOPLEVEL = mac8
MODULE = test_mac8
COMPILE_ARGS += -s dump
include $(shell cocotb-config --makefiles)/Makefile.sim
