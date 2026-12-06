# Checker parity status

Python and C# now agree on zero open decisions on both frozen profiles. Both `ParityComparison` runs exit `0`, and `tools/summarize_parity.py` publishes both comparisons with zero unexplained differences. This establishes finding parity on these inputs, not complete unit 11 coverage or Synthesis host acceptance.

Keep the Python audits. Do not ship this patcher as a complete integration audit until the remaining discovery rules and host checks below are complete.

## Before and after source normalization

| Frozen profile | Python before | Checker before | Python after | Checker after |
|---|---:|---:|---:|---:|
| Complete release profile | 91 | 116 | 0 | 0 |
| Earlier no-LOD snapshot | 123 | 123 | 0 | 0 |

The complete capture includes all 447 enabled plugins, including `DynDOLOD.esm`, `DynDOLOD.esp`, `Occlusion.esp`, and the seven LOD archive loaders. The earlier snapshot has 437 plugins and excludes the three generated plugins. Neither comparison changes the installed profile.

The earlier 27 complete-profile comparison differences and the shared open decisions came from generated winning-record evidence. The corrected comparisons have no remaining open decisions to list. The before counts are retained in each summary and in the original frozen comparisons.

## Approval semantics and provenance

Each tool has one shared definition of the three generated plugins, matching the tree review gate. Approval record pins and fingerprint record projections select the winning source beneath those plugins. Real source changes, missing source records, and changed script pins still reopen reviews. Generated-only records cannot satisfy an expected source pin.

Generated plugins remain in the runtime view. Both audits still evaluate actual door destinations, aliases, script bindings, route evidence, deleted or missing forms, and ownership against runtime winners. Reports and input comparisons retain the actual winning plugin bytes and record hashes. Runtime destination and route fields are not replaced with source-only routes.

Python previously fingerprinted raw winners for exact reviews. It also has a separate reviewed-Returnable shortcut that accepts a reviewed realm when its current inferred classification remains Returnable. That shortcut is unchanged. The checker still requires valid source pins before inheriting an approved Returnable world. These captures agree without removing that protection.

The migration changes no review policy:

- All 1,164 Python review keys are verified against their original exact fingerprints before normalization. Of these proofs, 1,139 come from the original frozen capture and 25 from the current complete capture. The migration changes 123 normalized digests and leaves no unverified keys.
- All 1,331 C# review identities, legacy fingerprints, policies, script pins, and non-generated record pins are preserved. Exactly 131 generated-provider pins move to historically verified source records. All shared non-generated plugin bytes and relative order match the original capture.
- The existing RelicsofHyrule `0CB0D1` review is reproduced by its exact original fingerprint in the current frozen capture. Its historical unresolved flag is removed on that proof. No portable fingerprint is added, and no new approval is created.

Python's checked-in migration is `tools/recreate/death/audit_review_migrations.json`. C# retains the unchanged legacy review identities in `ElderSoulsDeath.Patching/Catalog/approvals.json`, with source-normalization provenance. Neither tool approves a newly discovered route.

## Compared inputs

| Compared evidence | Complete matches | No-LOD matches | Differences |
|---|---:|---:|---:|
| Active plugin order | 1 | 1 | 0 |
| Selected plugin bytes | 447 | 437 | 0 |
| Installed winning packs | 21 | 21 | 0 |
| Winning script-provider paths | 25,093 | 25,093 | 0 |
| Relevant selected PEX bytes | 16,576 | 16,576 | 0 |
| Original runtime record hashes | 342,502 | 341,258 | 0 |
| Supplied automatic-door eligibility rows | 44 | 44 | 0 |
| Checked-in approval migration | 1 | 1 | 0 |

Each checker report inventories 760 additional automatic doors. Python reads a supplied 44-door inventory. These are explained inventory extensions, not uncovered-guard findings or failed decision comparisons. Both checker scans have zero scan errors and zero incomplete-input notices.

The `complete-*.json` files contain the complete-profile evidence. The `release-*.json` files contain the corrected no-LOD comparison. Each summary includes the measured before counts and hashes of the paired comparison, Python audit, and checker report. Each decisions file has an empty `rows` array. Fingerprint versions remain distinct.

## Reproduce the comparisons

Keep the original raw Python captures immutable. Run `tools/recreate/death/migrate_audit_reviews.py --help` from the repository root for the exact-review replay generator. It requires the original, source-only, and current frozen captures plus the compiled integration stage. Its proof directory contains the normalized approved audits and the current unapproved candidates. The generator verifies source-plugin hashes and order. It also verifies the seven additional archive loaders contain only TES4 headers before accepting them as irrelevant to source-record selection.

Use the unapproved capture and source-pin migration tools described in the README to reproduce the C# migration. Then scan each copied profile with the standalone checker and compare it against the corresponding normalized Python audit and its unchanged input inventories.

From this directory, publish each successful comparison:

```powershell
python tools/summarize_parity.py --comparison "<comparison>/parity.json" --report "<checker>/Reports/ESD/report.json" --python "<normalized Python capture>" --snapshot "<copied profile metadata>/snapshot.json" --before-comparison "<original comparison>/parity.json" --prefix complete --out parity
```

Use `--prefix release` for the no-LOD snapshot. The exporter refuses unmatched decisions, scan failures, and any unexplained input difference. It records each remaining decision and its reason rather than requiring a particular decision count.

The measured checker verification is 57 passing solution tests with the pinned .NET 10.0.404 SDK, plus seven passing importer and source-migration tests. Regressions cover generated WRLD and related-record overrides, real source changes beneath generated overrides, missing source records, generated override chains, and actual runtime destination changes.

## Remaining acceptance boundaries

The following work is required before claiming full unit 11 parity:

- Preserve the remaining legacy evidence and discovery rules beyond the migrated approvals. Newly introduced scripted gate events still need discovery matching, not only invalidation of an existing reviewed gate.
- Port scripted gate-event matching, complete death/recovery ownership, dungeon-keyword bindings, rental and ownership-transition inventory, and the remaining correction/binding checks.
- Complete a Synthesis host run under MO2. Confirm an empty dedicated-group plugin, stable sidecar paths, and matching standalone/Synthesis input selections.

The Synthesis project builds, but compilation is not host execution proof. Synthesis 0.36.6 has no headless runner. Its [official release](https://github.com/Mutagen-Modding/Synthesis/releases/tag/0.36.6) lists only `Synthesis.zip`. No MO2, Synthesis GUI, or game launch is part of this source-normalization proof. Patcher-browser visibility remains excluded.

### Curator's remaining manual host run

1. Outside MO2, configure the README's dedicated final `Elder Souls - Death Check` group at the committed checker revision. Keep the existing record-producing `Synthesis` group unchanged.
2. Use Mutagen `0.54.4`, Synthesis `0.36.6`, and the SDK pinned by `global.json`. Build outside MO2.
3. Set `Mo2Instance` to the intended instance, `Mo2Profile` to `1. Elder Souls`, and `OutputRoot` to a stable report directory outside installed input mods.
4. Open Synthesis through MO2 with that profile and run only the dedicated final group.
5. Retain `Reports/ESD/report.md`, `report.json`, and the exported `Elder Souls - Death Check.esp` from their separate destinations.
6. Inspect the checker plugin in xEdit and confirm it contains only its TES4 header. Never disable the record-producing `Synthesis.esp`.
7. Run the README's `compare` command against the host `report.json` and the normalized complete-profile Python capture. Require exit `0` and matching input inventories.
8. Record the host output paths and comparison before accepting the checker for a release.
