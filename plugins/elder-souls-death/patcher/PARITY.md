# Checker parity status

The complete release profile does not pass finding parity after the LOD rebuild. Python reports 91 open decisions; the checker reports 116. All compared inputs match. Every finding difference is explained below and in the checked-in evidence. No approval was refreshed to hide a changed record.

Keep the Python audits. Do not ship this patcher as a complete integration audit. The earlier scoped comparison passed, but that result does not establish parity on the restored complete profile.

## Complete-profile comparison

Both tools read the same frozen copy of `1. Elder Souls`, including `DynDOLOD.esm`, `DynDOLOD.esp`, `Occlusion.esp`, and the installed LOD archive loaders. No plugin was excluded. The capture changed no installed profile.

The [complete summary](parity/complete-summary.json) records the input hashes and counts. The [complete decisions](parity/complete-decisions.json) retain every checker finding, its Python status, changed record pins, and the disposition of each earlier scoped decision. The [complete differences](parity/complete-differences.json) explain every comparison difference separately.

| Compared evidence | Matches | Differences |
|---|---:|---:|
| Active plugin order | 1 | 0 |
| Selected plugin bytes | 447 | 0 |
| Installed winning packs | 21 | 0 |
| Winning script-provider paths | 25,093 | 0 |
| Relevant selected PEX bytes | 16,576 | 0 |
| Original winning record hashes | 342,502 | 0 |
| Supplied automatic-door eligibility rows | 44 | 0 |

The checker inventories 760 additional automatic doors. Python reads a supplied 44-door candidate inventory. These additional inventory rows are not uncovered-guard findings.

| Open decisions | Python | Checker |
|---|---:|---:|
| Cells | 41 | 42 |
| Scripted gate events | 46 | 46 |
| Teleports | 2 | 4 |
| Worlds | 2 | 24 |
| Total | 91 | 116 |

Restoring the rebuilt LOD outputs does not close all 123 scoped decisions. Python closes 87 and retains 36. The checker closes 86 and retains 37. The rebuilt records are not the old reviewed snapshot. The evidence lists each original decision separately; it also records the newly reopened decisions.

There are 27 explained finding-comparison differences:

- The checker reopens 22 reviewed Returnable worlds because their raw WRLD records or providers changed to `DynDOLOD.esp` or `Occlusion.esp`. Python accepts each world's existing Returnable review when the current inferred route remains Returnable. The two tools apply different approval-invalidation rules.
- Two `basicRecallScript` calls, `MysticismMagic.esp:45536B` and `MysticismMagic.esp:4CECB4`, inherit Python's Returnable decision for `Skyrim.esm:0D45F0`. The checker cannot inherit that approval after its `Occlusion.esp` record invalidates the migrated pin.
- Python now reproduces and accepts the original exact review for `RelicsofHyruleDragonborn.esp:0CB0D1`. The checker retains the unresolved historical migration fingerprint and its earlier `Atlas Map Markers.esp` pin for `Dragonborn.esm:0142EC`. Its current winner is `DynDOLOD.esp`, so the checker remains open.
- Both tools report the same teleport call sites in `Dawnguard.esm:006BDA` and `Dawnguard.esm:007C25`. Both target Forgotten Vale, whose reviewed raw world record changed from `Synthesis.esp` to `Occlusion.esp`. Their versioned finding fingerprints differ, and neither portable finding has explicit migrated review lineage. `ParityComparison` correctly refuses to equate them by origin alone.

The other 89 open origins match through the explicit review migration. There are no Python-only open origins. The checker has no scan errors or incomplete-input notices. Both audits exit `1` for open decisions; `compare` exits `1` for the differences above.

The standard `tools/summarize_parity.py` exporter refuses this capture because exact finding parity failed. Its refusal is retained with the frozen evidence. The complete-profile JSON files document a failed gate, not a parity claim or new policy.

## Earlier scoped comparison

The `release-*.json` files retain the earlier comparison that excluded the three regenerating LOD plugins. Both tools then reported the same 123 open decisions, comprising 31 cells and 92 scripted gate events. All 123 depended on a record whose complete-profile winner had been `DynDOLOD.esp`.

The checked-in `esd-approval-1` catalog still contains 1,331 migrated reviews. This acceptance run changes neither those reviews nor their record/script pins. Fingerprint versions remain distinct.

## Reproduce the scoped compact evidence

First capture both audits against the same copied profile and run the standalone `compare` command from the README. Then run this command from the patcher directory:

```powershell
python tools/summarize_parity.py --comparison "<comparison>/parity.json" --report "<checker>/Reports/ESD/report.json" --python "<scoped Python capture>" --baseline-python "<complete-profile Python capture>" --snapshot "<copied profile metadata>/snapshot.json" --out parity
```

The exporter refuses unmatched findings or unexplained excluded-provider changes. It writes the summary, every open decision, and the additional inventory rows.

## Remaining acceptance boundaries

The following work is required before claiming full unit 11 parity:

- Preserve the remaining legacy evidence and discovery rules beyond the migrated approvals. Newly introduced scripted gate events still need discovery matching, not only invalidation of an existing reviewed gate.
- Port scripted gate-event matching, complete death/recovery ownership, dungeon-keyword bindings, rental and ownership-transition inventory, and the remaining correction/binding checks.
- Resolve the complete-profile approval-invalidation and fingerprint differences above, then repeat the paired comparison without refreshing unchanged approvals.
- Complete a Synthesis host run under MO2. Confirm an empty dedicated-group plugin, stable sidecar paths, and matching standalone/Synthesis input selections. Host completion remains unproved.

The Synthesis project builds. A successful build is not host execution proof. The installed Synthesis 0.36.6 distribution has no headless runner, and its [official release](https://github.com/Mutagen-Modding/Synthesis/releases/tag/0.36.6) lists only `Synthesis.zip`. Patcher-browser visibility remains excluded.
