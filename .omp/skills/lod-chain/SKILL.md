---
name: lod-chain
description: Regenerate, verify, hybrid-pack, and publish Elder Souls Classic terrain, TexGen, grass, DynDOLOD, and occlusion output.
---

# Classic LOD chain

Read `AGENTS.md` and `docs/agents/lod-chain.md` before LOD work. Follow the guide in order. Read its linked patch-order, landscape, and Wabbajack guides when directed.

Use the repository tools named in the guide:

- `tools/upgrade/lod_chain.py` for input gates, generation profiles, probes, native-log verification, and completion.
- `tools/upgrade/lod_grass_risk.py` and `tools/upgrade/lod_grass.py` for the approved partial cache refresh.
- `tools/upgrade/install_lod.py` for the generated-layer union before packing.
- `tools/upgrade/pack_lod.py` and `tools/upgrade/lod_loose_overrides.json` for hybrid packing and generated-path winner comparisons.
- `tools/audit/tree_review_gate.py` for the mandatory installed tree gate.
- `tools/wabbajack/package_assets.py` for release archives and download metas.
- `tools/dev/lane.py` for the MO2 slot.

Keep settings, accepted inputs, sequencing, publication rules, and evidence requirements in `docs/agents/lod-chain.md`. Do not duplicate them here.
