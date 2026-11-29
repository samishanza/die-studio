# Power-network export (macro dose v2, strap removal)

These files are written by `backend/flow/tcl/pg_export.tcl` (OpenROAD 93e80ffb, from ORFS 8ba54e723175) into
`orfs/reports/<platform>/<design>/base/die_pg/<SOURCE_TYPE>/`, then gzipped and parsed by the collectors. A sample
from one k0 run is in `runs/farmshare/macro-dose/sample-export-k0/`, with a `meta.json` holding its counts and checks.
Every example below is copied from that sample.

All values come from OpenROAD's PSM on the VDD net, or from an exact linear solve of PSM's own network. Power and
currents come from an RTL VCD (about 1% of pins annotated), so they are fidelity `estimate`.

## `pg_VDD.sp(.gz)`: PSM's network (`write_pg_spice`)
The file holds SPICE-like lines, comments starting with `*`, and a `.OPTION / .OP / .SAVE / .END` footer.

```
R0 ITermNode_li1_10810_573920 Node_met1_10810_573920 R=1.000000e-03
* Sink for ANTENNA_7/VPWR
I0 ITermNode_li1_1035000_329120 0 DC -3.776e-11
V0 Node_met5_135120_410880 0 DC 1.800000
```

- **`R<k> <n0> <n1> R=<ohms>`.** One line per wire piece or via. An instance terminal joins the rail through a 1 mΩ
  resistor.
- **`I<k> <node> 0 DC <amps>`.** One line per instance-terminal sink, preceded by `* Sink for <instance>/<terminal>`.
  It draws `<amps>` from the node to ground.
  - PSM drops sinks with |I| < 1e-18 A.
  - A few sinks are negative (12 of 23,541 in the sample). Keep them as written.
  - A hard macro (the SRAM) has a single sink for its whole current.
- **`V<k> <node> 0 DC <volts>`.** One line per source node. These are exactly the sources PSM used.
  - v2 runs pass 280 µm bump sites with `-vsrc` (`bumps_vdd.csv` in the design folder). They land on met5 nodes: 12
    in the sample.
  - Runs without `-vsrc` (v1 macro dose, strap removal) hold every met5 VDD node at VDD: 1,026 nodes on dr_k0_p0.
  - Each new run's manifest records which model it used, in `parameters.pg_sources`.
- **Node names.**
  - `Node_<layer>_<x>_<y>` is a grid node. `ITermNode_<layer>_<x>_<y>` is an instance-terminal node.
  - x and y are in DEF units (1000 per µm).
- **Solving it.** PSM holds source nodes at exactly V: there is no series resistance; the "1 ohm" in its code is only
  the stamp scale. Solving G·v = i with source nodes eliminated reproduces PSM's worst drop to its printed digits.
  - Reference implementation: `backend/parsers/pg_spice.py`, `read` and `solve`.

## `inst_voltage.csv(.gz)`: PSM per-terminal voltage (`analyze_power_grid -voltage_file`)
`Instance,Terminal,Layer,X location,Y location,Voltage`. Locations are in µm, voltage in V; one row per instance
terminal.

## `branch_current.csv(.gz)`: PSM per-connection current (`analyze_power_grid -enable_em -em_outfile`)
`Node0 Layer,Node0 X location,Node0 Y location,Node1 Layer,Node1 X location,Node1 Y location,Current`, in µm and A.

## `pdn.npz`: the same network as arrays (numpy, compressed)
| key | meaning |
|---|---|
| `node_name`, `node_layer`, `node_x_um`, `node_y_um` | one entry per node, indexed 0..N-1 |
| `r_u`, `r_v`, `r_ohm` | resistors between node indices |
| `src_node`, `src_volts` | the V lines |
| `sink_node`, `sink_amps`, `sink_term` | the I lines, with `instance/terminal` |

## `node_voltage.npz`: exact solve of `pg_VDD.sp`
- `node_name` and `v` (V), in the same order as `pdn.npz`.
- `branch_current_a`: per resistor, from `r_u` to `r_v`.
- **Checks.** These are recorded in `meta.json` for the sample, and in `index.json` per run:
  - KCL: the largest node residual relative to the total sink current, and source supply against the sink total;
  - the exact worst drop against PSM's printed worst drop.
