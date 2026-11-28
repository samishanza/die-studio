# OpenROAD heatmap settings do not repopulate the map

**Symptom.** `gr_label.tcl` dumped the Routing heatmap seven times with different `Direction` and `Type` settings;
all seven CSVs were the same map (FarmShare run `20261128T060036Z-mac8-sky130`, job 2033097).

**Cause.** At OpenROAD `93e80ffb`, `Gui::setHeatMapSetting` (`web/src/guiDispatch.cpp`) stores the setting and calls
`redraw()`, but the map is built once (`ensureMap`) and cached, so `dump_heatmap` writes the cached map.

**Fix.** After changing settings, call `gui::set_heatmap <name> rebuild` (the special option handled in the same
function: `destroyMap(); ensureMap();`), then dump. Checked on job for tag `labels-mac8`: H and V now differ and
All = max(H, V) exactly. A test asserts the rebuild line is present.

**Also.** For the Routing source, Type Usage and Type Capacity are rescaled to 100 x value / max of the map
(`correctMapScale`); only Type Congestion is an exact ratio.
