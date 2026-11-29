# LVS of designs with the VLSIDA SRAM: the CDL masters, then unsupported bitcell devices

**Symptom 1.** On dv2c_t95_k4 (four SRAMs), LVS failed in 2 s at `write_cdl`:
`[ERROR ODB-0287] Master sky130_sram_1kbyte_1rw1r_32x256_8 was not in the masters CDL files`.

**Cause 1.** In ORFS 8ba54e723175:
- `scripts/cdl.tcl` runs `write_cdl -masters $::env(CDL_FILE)`.
- The LVS rule `6_final_concat.cdl` is `cat 6_final.cdl $(CDL_FILE)`.
- `CDL_FILES`, which we had set, is only used for hierarchical block CDLs.
- `platforms/sky130hd/config.mk` sets `CDL_FILE` unconditionally, so a design's config.mk cannot extend it.

**Fix 1.**
- A design lists its macros' LVS netlists in `DIE_CDL_MASTERS`.
- `die run` passes `CDL_FILE="<platform sky130hd.cdl> <macro .lvs.sp>..."` on the make command line, which takes
  precedence over the platform's assignment. This is implemented in `backend/cli.py` as `cdl_masters` and
  `PLATFORM_CDL`.
- Both consumers take the list: `write_cdl` loops over `-masters` as a Tcl list (checked with
  `info body write_cdl` in the pinned OpenROAD), and the concat rule cats every listed file.
- The SRAM netlist defines 93 subcircuits and redefines no `sky130_fd_sc_hd` cell.

**Symptom 2.** Run `20261129T223444Z-dv2c_t95_k4_lvs-sky130` completed LVS (38 min) and reported
`ERROR : Netlists don't match`. Its LVS database says:
`Circuits dv2_top and DV2_TOP could not be compared because the following subcircuits failed to compare:
sky130_sram_1kbyte_1rw1r_32x256_8`.
- Every `sky130_fd_sc_hd` cell matched.
- The SRAM and its leaf cells (`openram_dp_cell*`, `openram_dff`, `sense_amp`, `write_driver`, the decoder NANDs)
  have no schematic counterpart.

**Cause 2.** The SRAM schematic builds its bitcells from `SKY130_FD_PR__SPECIAL_NFET_LATCH` and
`SKY130_FD_PR__SPECIAL_PFET_PASS` devices. The ORFS sky130hd KLayout deck does not extract those from layout, so the
schematic hierarchy is flattened ("no layout") and cannot be paired.

**Resolution (user decision).**
- SRAM runs are recorded **LVS-unsigned**.
- `macros/vlsida/drc_waivers.json` marks the macro `lvs.status = unsigned`. `collect.parse_lvs` then adds
  `lvs_unsigned`.
- The gate returns code `lvs_unsigned` only if every other check passes. `failures.classify` makes that `label_only`:
  never admitted, never counted as refused. IR-drop labels are unaffected.
- LVS-unsigned means the top level was not compared either.
- Possible later fix (not tried): black-box the SRAM on both sides of the comparison, so the top level and the macro
  pins are still checked.
