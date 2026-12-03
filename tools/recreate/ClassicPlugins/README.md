# Classic package and quest generators

These generators recreate the installed package behavior and quest categories without using either original plugin's record bodies as build inputs. They require Python, the .NET 9 SDK, and the selected MO2 instance's installed masters and patches. Mutagen.Bethesda.Skyrim is pinned to 0.53.1.

## Commands

Run in the repository root. In PowerShell:

```powershell
$env:ES_MO2='lanes/classic'
python tools/recreate/classic_plugins.py
python tools/recreate/classic_plugins.py --verify-only
```

The first command builds and verifies both plugins. The second verifies existing outputs. Neither command installs files, changes a profile, or starts MO2. Both write evidence into `.scratch/recreate/`.

| Output | Contents |
| --- | --- |
| `plugins/dist/mannequinstayput/MannequinStayPut.esp` | One new package template and the vanilla `MannequinStay` override |
| `plugins/dist/miscellaneousquests/Miscellaneous Quests...as Miscellaneous Quests.esp` | The 37 category overrides in `quests.tsv` |

## Build inputs

`classic_plugins.py` resolves enabled file providers from the release profile's MO2 priority order. It scans active plugin headers and target record identities to determine each pre-mod source and later winning override. It passes those paths and the active load order to the .NET program in `request.json`.

`Program.cs generate` reads only the pre-mod sources. It authors the new package template through Mutagen's typed model. It copies `MannequinStay` from its pre-mod source and changes only the template link. It copies each specified quest from its last pre-mod override and changes only `Type` to `Misc`. User-installed masters supply the remaining text, scripts, conditions, and records. No original plugin data or Papyrus bytecode is embedded in this project.

The generated plugins retain their original filenames and remain non-light ESPs. Their master lists follow the selected profile's load order. Installation must preserve the existing positions of those filenames. Do not append the quest plugin after the general patch.

## Verification contract

`Program.cs verify` opens the generated plugins again. It requires exactly two package records and 37 quest records. It compares both packages against the installed original. For each quest, it compares the generated record with its pre-mod source plus the category rule. It also compares the old and substituted effective winning records at the unchanged plugin slot. Later winning patches stay unchanged.

The comparison retains package input dictionary keys, ordered procedure children and bindings, event data, script fragment names, quest flags, priorities, stages, objectives, alias data, conditions, and resolved FormKeys. It compares inline and localized text as English text. It sorts script/property collections by name, VMAD alias bindings by object and alias ID, and quest fragments by stage and stage index. It folds quest alias-name case. It excludes record version-control metadata, record/schema versions, VMAD object-format serialization, compression presentation, and the condition schema's explicitly unused parameters. Condition FormLink-or-index unions compare the active interpretation, including alias and package-data indices, rather than both serialized interpretations.

`records.json` includes every original-versus-generated difference, every source-rule comparison, every effective-record comparison, and the effective quest fields. Intermediate differences are not silently accepted as final behavior changes. A source-rule difference, package difference, effective-record difference, or effective quest type other than 6 fails the command.

`integration.json` records original and output hashes, the unchanged plugin slots, and master resolution. It checks each generated master and the full master list of every active plugin that masters either replaced filename. It also confirms that the original files' hashes did not change.

This is static record equivalence, not a mannequin equip, cell-reload, save-game, or runtime test. Generated ESPs are build outputs, not source assets. Publish only after the list's integration checks.
