# Context

## What this is
Die Studio: an RTL-to-GDSII studio for AI-accelerator blocks (systolic arrays, MAC units, on-chip SRAM, NoC routers),
built on open-source tools and the SkyWater SKY130 PDK. Each stage of the flow is a separate, re-runnable job whose
results are parsed into one data model and shown in linked views: dashboard, RTL editor, schematic, floorplan, 2D and 3D
layout, timing (with a critical-path flythrough), power, waveforms, design-space exploration and run comparison.

It is a learning and research tool. Numbers come from real tools or from our own engines that are tested against them,
and every number is tagged with its fidelity. It never claims sign-off quality.

## Who it is for
The owner: a Stanford CS + EE student interested in AI chips and semiconductors, building a portfolio project on GitHub.

## Machine constraints (measured 2026-11-26)
- Apple M2, 8 GB RAM, arm64, macOS (Darwin 25.6).
- Disk: 228 GB, about 4.6 GB free. The flow image plus one PDK needs far more (see decision.md D3).
- Docker is not installed. Homebrew, uv and pre-commit are not installed.
- System Python is 3.10.11 (pydantic 2.10.6, pytest 9.2.0 present). The plan targets 3.11.
- Node v24.16.0 and npm are present.
- The OpenROAD-flow-scripts image `openroad/orfs` is published for amd64 only (checked on Docker Hub 2026-11-26), so on
  this Mac it would run under emulation: slower, and memory-hungry on 8 GB.

## Sources of truth
- Rules: `CLAUDE.md`.
- Decisions: `decision.md`.
- Data flow: `data-flow.md`.
- Plan and handoffs: `docs/plans/`.
- Licences: `docs/research/licences.md`.
