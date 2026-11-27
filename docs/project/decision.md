# Decisions

| ID | Decision | Status |
|---|---|---|
| D1 | Generator language | Decided: Amaranth (Python) |
| D2 | Flow tools image | Proposed: `openroad/orfs`, pinned by digest below; not pulled |
| D3 | Where the flow runs | Decided 2026-11-26: GitHub-hosted x86 runner (`.github/workflows/flow.yml`, `die gh-run`) |
| D4 | PDK | Decided: SKY130, `sky130_fd_sc_hd`; ASAP7 only in Phase 6 |
| D5 | Backend | Decided: Python 3.11, FastAPI, pydantic v2, local worker pool, WebSocket streaming |
| D6 | Frontend | Decided: React + TypeScript + Vite; react-three-fiber for 3D; custom WebGL2 canvas for 2D layout (deck.gl as fallback); canvas waveform viewer; Monaco |
| D7 | Geometry | Decided: `gdstk` for GDS; own tested LEF/DEF/Liberty parsers; KLayout only as a subprocess |
| D9 | DRC and LVS engines | Decided: KLayout decks shipped in ORFS sky130hd (`make drc`, `make lvs`); Magic/Netgen cross-check later |
| D8 | Python version | Decided: 3.11.18 via uv (per-user), project venv `.venv/` |

## D1. Amaranth, not Chisel
- Amaranth is a Python library (BSD-2-Clause), installed with pip into the same venv as the backend. Generators,
  cocotb testbenches and the explorer then share one language and one process.
- Chisel needs a JVM, sbt and Scala. That is roughly a gigabyte of toolchain on a machine with under 5 GB free, and a
  second language for every contributor.
- Trade-off accepted: Chisel has the larger ecosystem for accelerators (for example Gemmini). We generate plain
  Verilog from Amaranth, so the flow is unaffected.

## D2. Flow image
- Candidate: `openroad/orfs:26Q4-615-g8ba54e723`, digest
  `sha256:b7be8a1b7be792eface91b4df4a737bee93ec15136a77a03ed0bdf1416905510` (Docker Hub, tagged 2026-11-26).
- Compressed size 1.69 GB (Docker Hub). Uncompressed size: unverified.
- Architecture: amd64 only. On Apple Silicon it runs under emulation.
- Whether the image bundles the SKY130 platform files and which tools (Magic, Netgen, KLayout) it contains: unverified
  until pulled. Check with `--help` and `ls` inside the image, then update this row.
- The digest is pinned at the moment of the first successful pull, not before.

## D3. Where the flow runs (open)
Options, in order of preference:
1. Free disk to at least 25 GB, install Docker Desktop (or a lighter runtime such as Colima, which still needs a VM
   image), pull the image, keep one PDK. Needs the user to free space and approve a system install.
2. Run the flow on a remote Linux x86 machine (a Stanford cluster, a cloud VM, or a GitHub Actions runner) and sync run
   folders back. Native amd64, no emulation, no local disk pressure.
3. Native macOS builds of Yosys/Verilator/Icarus only (small), for Phase 1's lint, simulate and synthesise steps; the
   physical stages wait for 1 or 2.
Decided (2026-11-26, user delegated the choice): option 2 on a GitHub-hosted `ubuntu-24.04` runner. Native amd64, no
local disk or Docker needed, free minutes for a private repo, and the run folder returns as a workflow artifact.
The local Docker and ssh executors stay in the code for later. Trade-offs: a run waits for a runner and the image pull
(about 1.7 GB) each time; hosted runners have about 16 GB RAM, which limits the largest arrays in Phase 4.

## D8. Python
System Python is 3.10.11. A 3.11 venv needs a per-user Python (uv or pyenv) or a python.org installer (system-wide,
needs approval). Decided: uv installed per-user with pip, Python 3.11.18 managed by uv, `.venv/` in the repo (gitignored).

## D9. DRC and LVS
The pinned ORFS image runs DRC and LVS through KLayout (`flow/util/klayout_drc.py` with
`platforms/sky130hd/drc/sky130hd_drc.py`, and KLayout LVS against `6_final.cdl`), not Magic and Netgen. On mac8 both
ran clean (0 DRC markers; "Netlists match"). The image probe found no `magic` or `netgen` on PATH (KLayout is not on
PATH either but is found by the Makefile), so whether Magic/Netgen are in the image is unverified. A Magic DRC +
Netgen LVS cross-check, which is what efabless/OpenLane sign-off used for SKY130, is a later addition; until then
the UI labels these results "KLayout DRC/LVS (ORFS deck)".
