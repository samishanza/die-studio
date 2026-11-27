# Die Studio

A browser-based studio for taking AI-accelerator blocks (systolic arrays, MAC units, SRAM, NoC routers) from RTL to a
routed layout on the open-source SkyWater SKY130 process, with every stage visible: placement, the metal stack in 3D,
critical-path flythroughs, congestion and power heatmaps, and waveforms of the array computing.

For learning and research. Numbers come from real open-source tools (Yosys, OpenROAD/OpenSTA, Magic, Netgen, KLayout,
Verilator) or from our own engines tested against them, and each number is tagged `signoff-tool`, `educational` or
`estimate`. Nothing here is sign-off quality.

Status: Phase 0 (scaffold and plan). See `docs/plans/`.

## Running it

```
uv venv --python 3.11 .venv && uv pip install --python .venv -e ".[dev,api]"
.venv/bin/uvicorn backend.api.app:app --port 8000          # API, localhost only
cd frontend && npm install && npx vite                     # UI at http://localhost:5173
.venv/bin/die gh-run designs/mac8 --until lvs              # or start a run from the Dashboard
```
The flow itself runs on a GitHub-hosted x86 runner (`.github/workflows/flow.yml`); results land in `runs/github/`.
