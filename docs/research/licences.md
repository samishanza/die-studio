# Licences

Checked 2026-11-26 from each project's GitHub licence metadata and, where GitHub reported none, the licence file itself.
"Use" says how Die Studio touches the component. GPL components only ever run as separate processes.

| Component | Licence | Source checked | Use |
|---|---|---|---|
| Yosys | ISC | GitHub metadata | Subprocess in flow image |
| OpenROAD | BSD-3-Clause | GitHub metadata | Subprocess in flow image |
| OpenSTA | GPL-3.0 | GitHub metadata | Subprocess only |
| OpenROAD-flow-scripts | BSD-3-Clause for build and run scripts only; each bundled tool and platform keeps its own licence | `LICENSE_BUILD_RUN_SCRIPTS` | Flow image |
| Magic | Permissive UC Berkeley notice (permission to use, copy, modify and distribute with the copyright notice) | `LICENSE` | Subprocess |
| Netgen | GNU GPL version 1 | `Copying` | Subprocess only |
| KLayout | GPL-3.0 | GitHub metadata | Subprocess only (including its Python module, run as a subprocess) |
| Verilator | LGPL-3.0 in `LICENSE`; dual licensing with Artistic-2.0 unverified | `LICENSE` | Subprocess |
| Icarus Verilog | GPL-2.0 | GitHub metadata | Subprocess only |
| cocotb | BSD-3-Clause | GitHub metadata | Python dependency (testbenches) |
| SkyWater SKY130 PDK | Apache-2.0 | GitHub metadata (google/skywater-pdk) | PDK data |
| volare | Apache-2.0 | GitHub metadata | Optional PDK installer |
| Amaranth | BSD-2-Clause | GitHub metadata | Python dependency (generators) |
| NumPy | BSD-3-Clause (LICENSE.txt: three-clause text with the non-endorsement clause; GitHub metadata says NOASSERTION because bundled components carry their own licences) | numpy/numpy LICENSE.txt | Python dependency (generators, reference models, mapping) |
| amaranth-yosys | ISC | GitHub metadata | Python dependency: Yosys compiled to WebAssembly, used by Amaranth to emit Verilog |
| wasmtime (Python) | Apache-2.0 | GitHub metadata (bytecodealliance/wasmtime-py) | Python dependency of amaranth-yosys |
| gdstk | BSL-1.0 (Boost) | GitHub metadata | Python dependency (GDS reading) |
| uvicorn | BSD-3-Clause | GitHub metadata | Python dependency (ASGI server) |
| Starlette | BSD-3-Clause | GitHub metadata | Python dependency (via FastAPI) |
| httpx | BSD-3-Clause | GitHub metadata | Test dependency (FastAPI TestClient) |
| sky130hd.lyp (layer map) | from ORFS repo (BSD-3-Clause repo licence); layer data derives from SKY130 (Apache-2.0) | ORFS @ 8ba54e723 | Vendored at backend/pdk/sky130hd/ for layer names and colours |
| SKY130 sky130_fd_sc_hd (tt_025C_1v80 Liberty, merged LEF, tech LEF) | Apache-2.0 (file headers: "Copyright 2020 The SkyWater PDK Authors", SPDX Apache-2.0) | Extracted from the pinned ORFS image by .github/workflows/platform.yml; SHA-256 in backend/pdk/sky130hd/SOURCE.sha256 | Vendored (gzip) for the educational STA, power and placement engines |
| ORFS sky130hd setRC.tcl | BSD-3-Clause (ORFS repo) | same image | Per-layer wire R and C for engine estimates |
| SKY130 metal stack (z, thickness) | Apache-2.0 | google/skywater-pdk docs/_static/metal_stack.ps | Numbers copied into backend/pdk/sky130hd/stack.json for Layout3D |
| OpenRAM | BSD-3-Clause | GitHub metadata | Possible SRAM macros (Phase 4) |
| ASAP7 | BSD-3-Clause | GitHub metadata (The-OpenROAD-Project/asap7) | Phase 6 only |
| FastAPI | MIT | GitHub metadata | Backend dependency |
| pydantic | MIT | GitHub metadata | Backend dependency |
| PyTorch | BSD-style (PyTorch `LICENSE`, multiple copyright holders) | `LICENSE` | ML dependency (Phase 6) |
| three.js | MIT | GitHub metadata | Frontend dependency |
| react-three-fiber | MIT | GitHub metadata | Frontend dependency |
| deck.gl | MIT | GitHub metadata | Frontend fallback for 2D layout |
| Monaco editor | MIT | GitHub metadata | Frontend dependency |
| uv | MIT or Apache-2.0 (dual: LICENSE-MIT and LICENSE-APACHE) | GitHub repo files | Dev tool: installs Python 3.11 and the venv; not shipped |

Not yet checked (check before adding): React, Vite, TypeScript, Icarus/Verilator macOS builds, the exact SKY130 cell
library distribution used by the flow image, any OpenRAM-generated SKY130 macros, ruff, pytest.
