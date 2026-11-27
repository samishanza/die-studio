# cocotb 1.9 + Icarus Verilog. Run in CI (`sim` job) or wherever iverilog is installed.
SIM ?= icarus
TOPLEVEL_LANG = verilog
VERILOG_SOURCES = $(abspath ../src/mac8.v)
TOPLEVEL = mac8
MODULE = test_mac8
include $(shell cocotb-config --makefiles)/Makefile.sim
