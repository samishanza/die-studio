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

## Next-phase candidates (read 2026-11-27 from the pinned image, probe run 46089881613; not yet in use)

| item | licence as read | source | status |
|---|---|---|---|
| ORFS example design aes (`aes_cipher_top`) | BSD-style 2-clause terms, ASICs World Services (OpenCores aes_core) | `flow/designs/src/aes/LICENSE` and file headers | usable for Phase 3 once added |
| ORFS example design jpeg (`jpeg_encoder`) | same BSD-style terms (OpenCores video_systems) | `flow/designs/src/jpeg/LICENSE` | usable for Phase 3 once added |
| ORFS example design riscv32i | Apache-2.0 | `flow/designs/src/riscv32i/LICENSE` | usable for Phase 3 once added |
| ORFS example design gcd | no licence stated (README: generated with PyMTL, derived from opencelerity.org) | `flow/designs/src/gcd/README.md` | **unverified, do not use** until a licence is found |
| ORFS example design ibex | not read (sources are in `src/ibex_sv`; the probe looked elsewhere) | | **unverified, do not use** until read |
| `sky130ram` OpenRAM SRAMs (1rw1r 44x64, 80x64, 64x256, 128x256) | Read 2026-11-29 at ORFS `8ba54e723175`. The folder has no licence file, although ORFS's README says platform licences are kept in the platform folder. The README has no licence text. The macro files have no licence header. The only statement in the folder is the `Makefile` header: Apache-2.0, "Copyright 2020 Regents of the University of California". **Provenance:** the macros are **not** from VLSIDA/sky130_sram_macros. That repository (Apache-2.0 LICENSE, read in full; unmodified Apache 2.0 text, 202 lines, no NOTICE file; HEAD `965df150c754`) has no macro with these names. Its macros are `sky130_sram_{1,2,4,16}kbyte_*`. The image's files were generated with OpenRAM and committed to ORFS by Colin Holehouse: configs in `c4e8f48defc9` and the 44x64 files in `d93f3396d993` (2021-02-07). | `flow/platforms/sky130ram/*`, ORFS history, `github.com/VLSIDA/sky130_sram_macros` | **not used**: the user's condition (files match the VLSIDA repo) fails. The user chose VLSIDA's own macros instead |
| VLSIDA `sky130_sram_macros` (e.g. `sky130_sram_1kbyte_1rw1r_32x256_8`: 479.78 x 397.5 µm, power pins `vccd1`/`vssd1` on met3 and met4, OBS met1-met4, about 12 MB with GDS) | Apache-2.0: LICENSE file read in full, standard text, no NOTICE file | `github.com/VLSIDA/sky130_sram_macros` at `965df150c754` | **in use** (macro-dose v2, user-approved 2026-11-29). `sky130_sram_1kbyte_1rw1r_32x256_8` was downloaded to `macros/vlsida/`; its files match the upstream blobs (`PROVENANCE.md`). GDS and derived layouts are not redistributed publicly |
| ORFS AutoTuner 0.0.1 | BSD-3-Clause (pyproject classifier) | `tools/AutoTuner/pyproject.toml` | candidate baseline; its dependencies (Ray, Ax, Optuna, HyperOpt, ...) each need a licence check before install |

## Dependencies added 2026-11-27 (approved by the user; licences read from PyPI and npm metadata before install)

| package | version | licence | use |
|---|---|---|---|
| BoTorch | 0.18.1 | MIT | Phase 1 acquisition functions (`ml` extra) |
| GPyTorch / linear_operator | 1.15.2 / 0.6.1 | MIT / MIT | BoTorch dependencies |
| PyTorch | 2.15.0 | Apache-2.0 AND Apache-2.0 WITH LLVM-exception AND BSD-2-Clause AND BSD-3-Clause AND BSL-1.0 AND ISC AND MIT AND Zlib | BoTorch backend; Phase 3 models |
| SciPy, multipledispatch, threadpoolctl | 1.18.1, 1.0.0, 3.8.0 | BSD-3-Clause, BSD, BSD-3-Clause | BoTorch dependencies |
| pyre-extensions, ninja | 0.0.32, latest | MIT, Apache-2.0 | BoTorch dependencies |
| scikit-learn (+ joblib) | 1.9.1 (1.6.0) | BSD-3-Clause | Phase 3 GBDT baseline, metrics |
| @tanstack/react-router | 1.170.46 | MIT | Phase 6 routing |
| @tanstack/react-table | 9.3.1 | MIT | Phase 6 tables |
| @tanstack/react-virtual | 3.14.28 | MIT | Phase 6 long lists |
| cmdk (+ @radix-ui dialog, primitive, id) | 1.1.1 | MIT | Phase 6 command palette |
| zod | 4.6.7 | MIT | Phase 6 URL and API schema validation |
| @playwright/test | 1.65.1 | Apache-2.0 | dev only: screenshot and navigation tests |

A scan of every installed package after install found only permissive licences, apart from three already present
before this change: certifi (MPL-2.0, unmodified, used as a library), gdstk (BSL-1.0) and caniuse-lite (CC-BY-4.0,
browser data used by the build tooling). None is GPL.

2026-11-30: SciPy (BSD-3-Clause, already recorded above as a BoTorch dependency) is now declared directly in the
`flow` extra, because `backend/parsers/pg_spice.py` and `backend/flow/strap_cut.py` use it for the sparse solve.
