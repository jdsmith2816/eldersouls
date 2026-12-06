# Checker parity status

The portable checker is not a replacement for the full Python unit 11 audit. Keep the Python tools. Do not publish generated policy or ship this patcher as a complete integration audit.

## Compared input

Both tools read the same copied `1. Elder Souls` profile and the installed winning providers. The copied plugin lists exclude `DynDOLOD.esm`, `DynDOLOD.esp`, and `Occlusion.esp` because those outputs are being rebuilt. No installed profile or mod is changed by the capture.

The [comparison summary](parity/release-summary.json) records the scope and counts. [Every difference](parity/release-differences.json) has its origin, fingerprint where applicable, classification, and cause. The standalone `compare` command regenerates the detailed comparison from frozen Python JSON and a portable report.

| Compared evidence | Matches | Differences |
|---|---:|---:|
| Active plugin order | 1 | 0 |
| Selected plugin bytes | 437 | 0 |
| Installed winning packs | 21 | 0 |
| Winning script-provider paths | 25,093 | 0 |
| Relevant selected PEX bytes | 16,576 | 0 |
| Original winning record hashes | 341,258 | 0 |
| Supplied automatic-door eligibility rows | 44 | 0 |

The portable checker inventories 760 additional automatic doors. The Python automatic-door command reads a supplied 44-door candidate inventory. Those additional rows are inventory, not 760 uncovered-guard findings.

## Finding differences

The portable report has 626 decisions. None is a verified new problem missed by Python in this comparison.

| Cause | Count | Examples |
|---|---:|---|
| Explicit Python approvals are not imported by the portable fingerprint scheme | 623 | `Alternate Start - Live Another Life.esp:031377`; `Dawnguard.esm:00285A` |
| Teleports inherit an approved Returnable-world decision in Python | 3 | Forgotten Vale calls from `Dawnguard.esm:006BDA` and `Dawnguard.esm:007C25`; Grove Matron call from `LB_GroveMatronStaff.esp:01B810` |
| Verified new findings missing from Python | 0 | None established |

The portable finding fingerprint is `esd-portable-1`. It is not the Python review fingerprint. The checker does not silently accept an old approval under a new hash scheme.

The scoped Python run also reports 123 reopened reviews: 31 cells and 92 gate events. Every one includes a related record whose former winner was `DynDOLOD.esp`. Removing that plugin changes the winning raw record and therefore its review fingerprint. For example, related cell `Dragonborn.esm:0142EC` changes from `DynDOLOD.esp` to `Atlas Map Markers.esp`. These are scope-induced review changes, not evidence of 123 newly discovered behavior defects. The complete profile's earlier Python capture had no unclassified findings.

## Remaining acceptance boundaries

The following work is required before claiming full unit 11 parity:

- Preserve the complete legacy review-fingerprint model, including reviewed returnable-world decisions and their dependent calls.
- Port scripted gate-event matching, complete death/recovery ownership, dungeon-keyword bindings, rental and ownership-transition inventory, and the remaining correction/binding checks.
- Compare the restored complete release profile after the LOD rebuild.
- Run the built patcher through the installed Synthesis 0.36.6 under MO2. Confirm an empty dedicated-group plugin, stable sidecar paths, and matching standalone/Synthesis input selections. This host run has not been completed.

The Synthesis project builds. A successful build is not the missing MO2 execution proof. Its patcher-browser visibility remains excluded.
