# Checker parity status

The checker has finding parity with Python on the scoped release snapshot. Both report the same 123 open decisions. There are no unexplained finding differences. This is not full unit 11 coverage or proof of Synthesis execution. Keep the Python tools and do not ship this patcher as a complete integration audit.

## Compared input

Both tools read the same copied `1. Elder Souls` profile and the installed winning providers. The copied plugin lists exclude `DynDOLOD.esm`, `DynDOLOD.esp`, and `Occlusion.esp` because those outputs are being rebuilt. No installed profile or mod is changed by the capture.

The [comparison summary](parity/release-summary.json) records the scope and counts. The [open-decision report](parity/release-decisions.json) explains every remaining decision with both fingerprints, the original approval, and changed winning records. The [inventory differences](parity/release-differences.json) list the additional automatic-door rows. The standalone `compare` command regenerates the detailed comparison from frozen Python JSON and a portable report.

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

## Finding parity and approval migration

| Open decisions | Python | Checker | Unexplained differences |
|---|---:|---:|---:|
| Cells | 31 | 31 | 0 |
| Scripted gate events | 92 | 92 | 0 |
| Other kinds | 0 | 0 | 0 |
| Total | 123 | 123 | 0 |

The checked-in `esd-approval-1` catalog contains 1,331 migrated review rows. It imports the existing explicit approvals for all 623 previously reported portable findings. Teleports into Forgotten Vale from `Dawnguard.esm:006BDA` and `Dawnguard.esm:007C25`, and into Grove Matron from `LB_GroveMatronStaff.esp:01B810`, now inherit their valid approved world returns.

This is an explicit fingerprint-version migration, not a claim that Python and portable finding hashes are identical. The catalog retains reviewed policy separately from discovered evidence. Its record and script pins must still match. Changed related records reopen an approval even when the current first-rule discovery does not rediscover the candidate.

All 123 remaining decisions have a related record whose complete-profile winner was `DynDOLOD.esp`. Removing that plugin changes the selected record and Python's review fingerprint. For example, `Dragonborn.esm:0142EC` changes from `DynDOLOD.esp` to `Atlas Map Markers.esp`. These reviews remain open in both tools; the migration does not approve the changed evidence.

One historical cell approval, `RelicsofHyruleDragonborn.esp:0CB0D1`, cannot be reproduced from the available complete-profile candidate inventory. Its current Python fingerprint differs from the approved fingerprint, and it also depends on the changed `Dragonborn.esm:0142EC`. The catalog records this unresolved historical fingerprint explicitly and never treats its replacement pins as approval.

The scoped checker has no scan errors or incomplete-input notices. Its exit code is `1` because those 123 decisions remain. The paired `compare` command exits `0` because the compared input evidence and open decisions match. The earlier complete-profile Python capture was clean; the restored complete profile still needs a new paired run.

## Reproduce the compact evidence

First capture both audits against the same copied profile and run the standalone `compare` command from the README. Then run this command from the patcher directory:

```powershell
python tools/summarize_parity.py --comparison "<comparison>/parity.json" --report "<checker>/Reports/ESD/report.json" --python "<scoped Python capture>" --baseline-python "<complete-profile Python capture>" --snapshot "<copied profile metadata>/snapshot.json" --out parity
```

The exporter refuses unmatched findings or unexplained excluded-provider changes. It writes the summary, every open decision, and the additional inventory rows.

## Remaining acceptance boundaries

The following work is required before claiming full unit 11 parity:

- Preserve the remaining legacy evidence and discovery rules beyond the migrated approvals. Newly introduced scripted gate events still need discovery matching, not only invalidation of an existing reviewed gate.
- Port scripted gate-event matching, complete death/recovery ownership, dungeon-keyword bindings, rental and ownership-transition inventory, and the remaining correction/binding checks.
- Compare the restored complete release profile after the LOD rebuild.
- Run the built patcher through the installed Synthesis 0.36.6 under MO2. Confirm an empty dedicated-group plugin, stable sidecar paths, and matching standalone/Synthesis input selections. This host run has not been completed.

The Synthesis project builds. A successful build is not the missing MO2 execution proof. Its patcher-browser visibility remains excluded.
