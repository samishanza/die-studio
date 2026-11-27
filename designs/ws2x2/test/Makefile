# cocotb 1.9 + Icarus Verilog. Writes results.xml and ws2x2.vcd here.
SIM ?= icarus
TOPLEVEL_LANG = verilog
VERILOG_SOURCES = $(abspath ../src/ws2x2.v) $(abspath dump.v)
TOPLEVEL = ws2x2
MODULE = test_ws2x2
COMPILE_ARGS += -s dump
include $(shell cocotb-config --makefiles)/Makefile.sim
