# Data flow

```
RTL (SystemVerilog, or Amaranth -> Verilog)
  -> lint + simulate (Verilator/Icarus + cocotb) ........ VCD, pass/fail
  -> synth (Yosys + ABC) ............................... gate netlist, cell counts, area
  -> floorplan -> place -> CTS -> route (OpenROAD) ...... DEF per stage, HPWL, density, skew, congestion, DRVs
  -> STA + power (OpenSTA, VCD activity if present) ..... WNS, TNS, top-N paths, power breakdown
  -> DRC (Magic, KLayout cross-check), LVS (Netgen) ..... violations with coordinates
  -> GDS (Magic/KLayout)
```

1. The backend creates `runs/<timestamp>-<design>-<pdk>/` and writes `manifest.json` before the first stage.
2. Each stage runs as one job: the runner builds the command, runs it (in Docker or remote, per D3), streams the log over
   WebSocket, and records command, exit code, wall time and log path in the manifest.
3. Parsers in `backend/parsers/` turn reports and files (LEF, DEF, Liberty, SDF, SPEF, VCD, Yosys JSON, OpenROAD
   reports) into `backend/model/` objects. Every number becomes a `Metric` with a fidelity tag and units.
4. The gate checks the parsed results (DRC-clean, LVS-clean, timing met, no unplaced cells, no route overflow) and
   writes admit or refuse, with codes, into the manifest.
5. The frontend reads only the data model through the API. It never parses tool text.
6. Educational engines read the same inputs as the tools and write their own `educational` metrics next to the tools'
   `signoff-tool` ones, for the Compare view and agreement tests.
