# Elder Souls Death integration checker

Check an installed Skyrim SE load order without changing its plugins, scripts, packs, or mod-manager profile. The shared C# classifier has a standalone command line and a Synthesis front end.

The frozen complete release profile and the earlier no-LOD snapshot both pass the finding-parity gate in [PARITY.md](PARITY.md), with zero open decisions in each tool. Approval pins and fingerprint record projections skip generated LOD plugins, while runtime checks still read their actual winners. This is not full unit 11 coverage. Keep the Python audits until the remaining discovery rules and host acceptance checks are complete. The checker does not generate active policy or record overrides. A static teleport or locking call does not prove that the player can reach that branch.
The Synthesis project builds, but host execution through MO2 is not yet verified. Keep the patcher out of a release until that run and its empty-plugin/sidecar paths are recorded.

## Build and test

Install the .NET SDK pinned by `global.json`. Restore the pinned Mutagen 0.54.4 and Synthesis 0.36.6 packages. Run these commands from this directory:

```powershell
dotnet build ElderSoulsDeath.sln
dotnet test ElderSoulsDeath.sln
```

The CLI and Synthesis executable need .NET 10. A runtime-only installation cannot build a Git patcher.

## Run the standalone checker

Read an MO2 instance without opening MO2:

```powershell
dotnet run --project ElderSoulsDeath.Cli -- --mo2 "<instance>" --profile "1. Elder Souls" --out "<report directory>"
```

The instance's directory settings select its mods, profiles, game, and overwrite directories. Enabled mods follow MO2 priority. Applicable plugin archives load before loose scripts. Hidden `.mohidden` files do not participate.

Read a deployed Data directory:

```powershell
dotnet run --project ElderSoulsDeath.Cli -- --data "<game>/Data" --plugins "<profile>/plugins.txt" --out "<report directory>"
```

Add `--loadorder "<profile>/loadorder.txt"` when that file supplies the order. Otherwise the enabled entries in `plugins.txt` supply the order. Official masters present in Data are implicit. Add `--json` to print the machine-readable report to standard output.

The exit codes are:

- `0`: No decisions or scan errors within the implemented rule set.
- `1`: The scan completed, but integration decisions remain.
- `2`: The scan failed or its effective load order is incomplete.

The checker reads the actual files, not the old Python scan cache. Close tools that replace mods during a scan.

## Run in Synthesis

1. Add a separate final group named `Elder Souls - Death Check`. Keep the existing `Synthesis` group enabled and unchanged.
2. Add the Git repository `https://github.com/jdsmith2816/eldersouls` with project path `plugins/elder-souls-death/patcher/ElderSoulsDeath.Synthesis/ElderSoulsDeath.Synthesis.csproj`. Pin an approved source commit. Do not follow a moving branch for a release.
3. Set this patcher's manual library versions to Mutagen `0.54.4` and Synthesis `0.36.6`. Do not upgrade the list's older patchers.
4. Set Synthesis's .NET executable path to the SDK installation that contains the pinned version. Build outside MO2. Keep Synthesis's block on building inside MO2 enabled. For local testing, publish the Synthesis executable outside MO2 and add it as an External Program Patcher.
5. For MO2, set **Mo2Instance** and **Mo2Profile** to the instance and profile you launch. The VFS hides overwritten loose files; these explicit settings let the checker inspect the upstream script under an ESD override. The checker verifies the physical winners against virtual Data bytes before reporting.
6. Set **OutputRoot** to a stable report directory outside the installed input mods. Its default is the patcher's settings-data directory under `Output`.
7. Open Synthesis through MO2 with the intended game profile. Run the dedicated final group.
8. Read `Reports/ESD/report.md` and `report.json`. A Synthesis success with a `WARNING` means the report completed, not that the audit is clean.

Synthesis exports an empty `Elder Souls - Death Check.esp`. This checker does not suppress the group's plugin. You can disable only this empty audit plugin. Never disable the list's record-producing `Synthesis.esp` on this checker's advice.

Synthesis normally writes its plugin into virtual Data. MO2 places a new file in overwrite unless you selected a dedicated output mod. Arbitrary sidecar reports are not copied with the plugin. **OutputRoot** is the sidecar destination; the report names the patcher's plugin-output path separately. Keep both destinations when you package the result.

If the group cannot see an enabled plugin because of its position or blacklist, the checker reports incomplete input and fails. Place the group last.

## Read the findings

| Finding | Meaning | Action |
|---|---|---|
| `missing_dependencies` | An installed pack will be skipped because a required plugin is not enabled. | Enable its dependency or remove that integration pack. |
| `missing_packs` | Loaded plugins have a catalog integration, but no applicable installed pack. | Install that integration and its companion artifacts. |
| `worlds`, `cells`, `gates` | A place or scripted gate has no applicable policy, or a reviewed fingerprint reopened. | Review the entries, exits, changed records and scripts, recovery ownership, and policy. |
| `automatic_doors` | An automatic door into guarded space does not meet native tracking requirements. | Review the base, XTEL destination, and entry binding. |
| `teleports` | A possible player teleport has no resolved or covered destination. | Inspect the retained call, player check, and destination branches. |
| `changed_script_pins` | The selected upstream script is absent or differs from the reviewed input. | Review the upstream change and rebuild the integration. An old override can hide this change. |
| `shared_script_conflicts` | A reviewed Death override is absent or loses to another script. | Resolve or combine the changes. Do not blindly replace the other mod's script. |
| `missing_forms`, `missing_aliases` | A pack names a missing, deleted, or invalid winning record or alias ID. | Repair the integration against the actual winners. |
| `guard_cells` | An unsafe-cell rule names an exterior grid cell. | Use a reviewed realm scope instead. |
| `beds` | A bed's effective owner is missing. | Resolve the owner before permitting checkpoints. |

Duplicate domain keys reject the later pack. Duplicate domain or recovery-owner slots prevent a clean scan. Parser errors prevent a clean scan.

## Use reports and drafts

The tool writes only its own manifest-listed files:

- `Reports/ESD/report.md` is the readable report.
- `Reports/ESD/report.json` includes findings, coverage, input content hashes, selected plugin paths, and pack winners.
- `Reports/ESD/manifest.json` records output ownership and hashes.
- `Review/ESD/stubs/*.json` contains inert author drafts with the origin, fingerprint, evidence, and unresolved policy.

A draft is not a runtime pack. Do not copy it into `SKSE/Plugins/ElderSoulsDeath`. It has no approved classification or allocated domain slot. New named realms still require the runtime capability tracked in issue #238.

The tool refuses to overwrite unowned files or its outputs that you edited. Save author work elsewhere. Finding fingerprints use `esd-portable-1`. The versioned `esd-approval-1` catalog explicitly migrates reviewed Python policy; it does not equate the two hash schemes. PEX code identities preserve the Python model, including operand kinds and named-member order.

### Reviewed approvals

`ElderSoulsDeath.Patching/Catalog/approvals.json` is checked-in policy, embedded in both front ends and included in the catalog hash. It retains the source review keys, fingerprints, classifications, reasons, and available reviewer metadata. Each approval pins its origin FormKey, winning source plugin and record hash, related source records, and selected scripts. Source pins skip `DynDOLOD.esm`, `DynDOLOD.esp`, and `Occlusion.esp`. Regenerating those plugins does not approve a changed source record. A portable finding also needs its exact approved fingerprint. A matching identity alone never approves a candidate.

Changed or missing dependencies reopen the review, even when fresh discovery does not produce that candidate. A valid approved Returnable world also covers teleports into that world, including targets whose world comes from their parent cell. An invalidated approval cannot supply that inherited return.

The scanner still reads generated plugins. Door destinations, aliases, script bindings, return routes, missing or deleted forms, ownership, and input inventories use the actual runtime winners. Finding fingerprints normalize the pinned winner and record hash, but retain runtime destination and route evidence.

Maintainers can reproduce the migration with `tools/import_approvals.py --help`. Supply frozen Python evidence and the unapproved portable report captured for that migration. Use `--history-only` for the complete-profile historical export, then import the scoped capture with that export as `--previous`. Subsequent imports must pass the checked-in catalog as `--previous`; unchanged source reviews retain their existing pins. The tool verifies legacy review fingerprints before migrating approvals. A prior approval whose original fingerprint cannot be reproduced remains explicitly open, not approved with replacement pins.

Use `dotnet run --file tools/capture_unapproved.cs -- "<copied MO2 instance>" "<profile>" "<output>"` to capture portable candidates without approving them. `tools/normalize_approval_sources.py --help` describes the source-pin migration. It requires the original portable capture, unchanged source-plugin hashes and order, and Python's exact-legacy-review migration. It does not replace source or script pins to accept changed inputs.

Discovered evidence remains in reports and inert drafts. The importer reads existing reviewed Python policy; it does not approve a newly found route or write runtime policy.

## Compare with the Python audit

Keep an immutable copy of the Python audit JSON outputs, `audit_decisions.json`, and the automatic-door report. Compare that directory with a report from the same installed inputs:

```powershell
dotnet run --project ElderSoulsDeath.Cli -- compare --python "<frozen audit directory>" --report "<report directory>/Reports/ESD/report.json" --out "<comparison directory>"
```

The command writes `parity.md` and `parity.json`. It compares plugin order and bytes, winning packs, script providers and selected script bytes, original record hashes, automatic-door eligibility, and open decisions. It verifies the checked-in approval migration separately from finding fingerprints. A successful comparison means the compared decisions and inputs match; it does not mean either audit is clean. Additional automatic-door inventory rows do not fail the comparison. See [the parity status](PARITY.md) before using this checker instead of the Python audits.

## Dependency licenses

This repository's source uses its [MIT license](../../../LICENSE.md). Mutagen and Synthesis declare GPL-3.0-only. A distribution that includes those libraries must include their notices, the GPL license, and the corresponding source required by that license. Do not redistribute another mod's source scripts or game archives with this checker.
