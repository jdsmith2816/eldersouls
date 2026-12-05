# Monsters fixes

Build the curator-approved Monsters Merged repairs without changing the selected instance. SDA is out of scope; the Serana pass in `tools/fix/groupb.py` owns it.

## Build

1. Set `steam_game` and `papyrus_export` in `tools/local.toml`. Prepare the Creation Kit declarations at `.scratch/stock-1170/Data/Source/Scripts`.
2. Run `python tools/fix/monsters/restorations.py`. Its two inspected newer archives must be in `.scratch/monsters-fix/newer`; use `--archive-root` for another folder. The default command never downloads or writes to the instance.
3. Run `python tools/fix/monsters/build.py --verify`.
4. Run `python tools/fix/monsters/inline_sources.py` and `python tools/fix/monsters/test_plan.py`.
5. Audit the staged result with `python tools/fix/monsters/downstream.py --staged --fixed-plugin ".scratch/monsters-fix/build/merged/Monsters Merged.esp" --out .scratch/monsters-fix/merge/staged` and `python tools/fix/monsters/merge_definition.py check --metadata "MO2/mods/Monsters Merged/merge - Monsters Merged" --plugin ".scratch/monsters-fix/build/merged/Monsters Merged.esp" --report .scratch/monsters-fix/merge/staged/identity-check.json`.
6. Run `python tools/upgrade/fixes.py check` and `python tools/check_paths.py`.

The one assets-mod output is `.scratch/monsters-fix/build/dist`. Its inactive `optional/Monsters Merged - Fixes.esp` overrides only the original Bogmort record. It is an input to the merge, never a gameplay plugin. Direct source edits are staged under `build/source-edits`; the repaired shipped plugin is `build/merged/Monsters Merged.esp`. `build/install-plan.json` names every original destination and before/after hash. Nothing is installed by these builds.

`record-fixes.json` identifies each record by its stable source FormKey. Only the curator's `MM - *` sources are edited directly. Non-Mihail source repairs belong in the inactive fixes input. The builder mirrors each field through the pinned map/cache into the shipped merge. It checks source-to-merged semantic equality, including VMAD object links, and preserves the merged record set and FormIDs. It also repairs the later Balance and Tweaks shield override so a future remerge does not restore the bad path. Unowned source and merged subrecords retain their original bytes; the four name edits change only FULL.

The verifier rebuilds all source, merged, script and asset outputs independently and requires identical hashes. Its typed reference audit checks the written merged plugin against the active release providers. Every script is compiled by the Creation Kit compiler. The existing PEX canonicalizer removes compiler dictionary-order and metadata differences without changing code.

Only source patches, list-owned scripts, policies and builders are public. No complete upstream plugin, source, mesh, texture or audio payload is committed. `inputs.json` pins the winning script payloads, exported sources, export tool and compiler. `asset-corrections.json` pins edited NIFs and intended texture providers. `restorations.json` pins both newer archives and the nine selected members.

## Apply

Wait for approval and close MO2, Skyrim and other editors using the selected lane. No install command is safe during an active session.

1. Run `python tools/fix/monsters/restorations.py --publish-downloads`. This copies the verified Coral Atronachs 578698 and Ice Golem 449790 archives into the selected MO2 downloads directory and writes their exact Nexus metadata with the existing metadata pattern. It refuses an open MO2 or Skyrim process. Wabbajack can then source the nine unchanged members from their archives rather than inline them.
2. Preview with `python tools/upgrade/apply.py --dry-run --only "Elder Souls - Monsters Fixes"`.
3. Run `python tools/upgrade/apply.py --only "Elder Souls - Monsters Fixes"`. The manifest hook runs `install.py` `preflight` before the copy and `apply` after it. Together they install the loose assets, scripts and inactive fixes input, back up and install the verified direct source and shipped-merge files, then register the exact zMerge definition. They refuse unexpected destination hashes, a missing archive or metadata, and an open MO2 or Skyrim. No new active plugin slot is added. The original source mods stay enabled as asset providers.

The installed source records must match the build's hash pins, the build's output hashes, or the output `install.py` last wrote there. `install.py` records each output it installs in `.scratch/monsters-fix/installed.json`, so a later build can replace an earlier installed output and nothing else. Once `install.py` has replaced a pinned plugin, the build reads that input from its backup under `.scratch/monsters-fix/backups/<sha256>`, so a rebuild after apply still starts from the pinned originals. Rebuild against updated sources before applying again. Never overwrite unexpected edits or accept a renumbered merge by changing its baseline.

## Inline provenance

`build/inline-expectations.json` lists all nine archive-backed files, the six generated Monsters PEX files, the inactive fixes input, the modified source/merged plugins and the three edited NIFs. The generated files can appear as inline or binary-patch directives; inspect the actual Wabbajack compile report. This inventory is not a Wabbajack compile result.

## Scope

- Six necromancy effects own their summons and spawn beside the caster. The priest's `mihailLONreanimate` gives these effects no duration, so the effect has already ended when its script starts. The summons therefore live for 20 seconds, the duration the author's `mihailLONhowl` gives the same effects, and go early on caster death, disable or unload. Caster status is checked every 0.25 seconds. Counts, bases and spell durations stay unchanged. The script never calls a native function on the effect, which the engine has unbound. The shared werewolf script stays unchanged.
- Eleven Necrophage bases use a local death script with the original explosion, scale, ingredient drop and removal. The shared wisp script stays unchanged.
- Only the two Czart hypnosis effects use local particles. Their existing PSGD and fades stay unchanged. Particles start for the Czart's self shout and clear on effect finish. The shared particle script stays unchanged.
- Bogmort cancellation captures its reference once. The Seeker uses bounded updates and rejects stale delayed transitions. Jyrik removes both alternate abilities before entering storm form.
- Keep three Seeker mirrors, MS13 and orphan candidates unchanged. Unproven missing assets and inherited flame-body-part bone strings stay unchanged.
- The approved thirteen sound descriptors use the size-matched attenuation in `audio.json`. Only BNAM bytes 4 and 5 change. Their audio payloads and any source distortion remain unchanged.
- Five music tracks (Capra Demon, Guardian Spectres, Lords of Necromancy, Shadow Atronachs, Taurus Demon) point at the music folder their mod installs. The MM conversion renamed either the track path or the folder, not both, so their lair cells played no music. Four get back the unmodified Nexus plugin's path; Taurus Demon points at its renamed folder. The `.xwm` files equal their archive members and stay unchanged.
- The Rock Atronach and Rock Golem shields (`MM - Rock Atronachs.esp:005906`, `MM - Rock Golems.esp:00AA28`) keep the inherited 1.5.3 MOD2 path `Actors\FrostAtronach\shield.nif`. That path is missing. Both armors are nonplayable, so players cannot loot them or see MOD2. The worn ARMA model is separate and renders. The curator reverted the vanilla-stub repoint because players never see MOD2 and the stub is not a shield.

## In-game verification

Use a disposable save and reload after each destructive actor test. These are test requirements, not runtime-certification claims. `test_plan.py` writes current-profile console FormIDs to `.scratch/monsters-fix/in-game-tests.md` and `.json`: twelve core rows and one row per uncorrected asset path. Resolve canonical identities again in DevBench if the load order changes.

The asset rows cover 42 paths: 41 unrecoverable files and the rock shield folder mismatch, which names the inherited missing path `Actors\FrostAtronach\shield.nif`. Each row gives the nearest creature bases that reach the path through FormID links in the merge, direct console commands on the affected record, and the inferred symptom. A path no active record reaches has neither. The evidence behind each row is in `.scratch/monsters-fix/missing/unresolved-tests.md`. Record reachability does not prove that a particular model view is reachable in play. An armor inventory/drop test does not prove an orphan equipped-body model rendered. File absence alone is not a demonstrated crash.

`runtime_rows.py` runs these rows unattended through DevBench, in god mode in QASmoke, from a fixture save it creates first (`fixture`, entered from `--base-save`, default `ES228_Base`). Every form resolves at runtime as plugin plus local ID. `python tools/fix/monsters/runtime_rows.py --batch --launch --close` launches `Dev - Classic`, runs every item in its own process, relaunches after a hang or crash, and closes the game. `--list` prints the items; name items, `rows`, `assets` or `asset:<n>` (the checks for row n of `assets.md`) to run a subset, and `--from <item>` to resume.

- The rows are `necromancer` (placement, 20-second lifetime, caster death, caster moved to an unloaded cell, and no `ESMonstersSummonEffect` Papyrus lines), `necrophage`, `czart`, `seeker`, `jyrik`, `bogmort`, four audio comparisons, `music`, `shield` and `wisp`. A summon is found by `Actor.GetActorBase`, because a placed skeleton's own base is a temporary leveled base. The `seeker` row places fresh Seekers of `Dragonborn.esm:038FCA` in QASmoke and never enters the Apocrypha. The audio rows play each monster descriptor and its vanilla reference from one marker 450 units away, six times each with music muted, and compare median session peaks from the Windows meter. The `music` row pushes each of the five repaired music types and the vanilla `MUSCombatBoss` control with `MusicType.Add`, listens for 10 seconds, and requires each track 6 dB above the floor and above -50 dBFS. The `shield` row is a forced debug-drop check, not a normal-play path. Both armors retain nonplayable flag `0x4`, so players cannot loot them, see them in an inventory or see them dropped in normal play.
  The `wisp` row places Blighted Wisp bases `21756C`, `221775` and `221776` separately on the lit cage stage. It captures each spawn and compares the steady model with the same view while disabled. The shared stage keeps actor AI enabled and uses `SetDontMove` to prevent walking, so rendered 3D follows placement. These frames prove placed-actor rendering, not the summon spell's behavior.
- The asset items run once per distinct record (`record:<plugin>:<local>`), plus the owner creature for paths no record reaches (`owner:<plugin>:<local>`). Visual checks run at noon in clear weather on the tundra west of Whiterun (`coc TestTundra`), because QASmoke is too dark to judge a frame; sound checks stay in QASmoke. Actors, armor, weapons and statics are placed, framed and compared with the same view while disabled; spells are cast twice at a frozen dummy or on the player at a quarter of game speed, with five captures after each cast from launch to impact; descriptors are played three times and measured. Each result is `no visible problem`, `invisible or purple`, `silent` or `crash`, with the stage brightness as `baseline_luma`. This profile has no capture provider, so pass `--native`.
- Results go to `.scratch/monsters-fix/runtime`. A batch with asset items also writes `assets.md`, `contact-sheet.png` and `frames/asset-<n>.png` (one strip per record, the view before and every capture) beside its `summary.md`; `--report <batch folder>` rebuilds them.

## Remerge edited sources

`merge-definition.json` preserves both zMerge definitions with lane-relative paths. Each input has its original asset `dataFolder` and exact inactive `sourcePath`. `merge-identities.json` preserves the original maps, caches, and merged record identities. No upstream plugin payload is stored in these files.

Monsters keeps the original 118 inputs in their original order. Direct record edits belong only in the `MM - *` sources. The Bogmort property repair belongs in `Monsters Merged - Fixes.esp`, after all 118 inputs and its masters. That input overrides `ogBogmort.esp`, not `Monsters Merged.esp`. Keep it inactive in gameplay. The fixes add no new record identities and change no existing input order, so the fixes cannot cause renumbering by themselves.

The installed zEdit 0.6.7 does not load `fidCache.json` during a merge. Its Clobber method recalculates IDs from the source records and input order. Keeping a cache beside the output does not lock the IDs. Compare every remerge with the committed baseline before replacing the shipped output.

The checker permits the new `Monsters Merged - Fixes.esp` input's empty map object and empty cache array when zMerge emits them. It rejects every other new source entry and every allocation by the fixes input. The original 118 source assignments and merged record identities stay strict.

1. Build and install the source repairs through the guarded Monsters installer, with the lane closed.
2. Render the definitions with `python tools/fix/monsters/merge_definition.py stage`. Read the generated `sources.json`. Use `--lane <authoring-lane>` to select a separate lane.
3. In the closed authoring lane, copy only the registered source ESPs from `optional` to their original mod roots. Leave the inactive copies in `optional`. Keep their asset folders intact. Do not copy sources between providers. The persisted `dataFolder` controls assets and hashes; xEdit loads ESPs through the authoring lane's virtual Data folder.
4. Run `python tools/fix/monsters/merge_definition.py stage --lane <authoring-lane> --install`. This updates `tools/zEdit/profiles/Skyrim SE/merges.json` without replacing other merge definitions.
5. In that authoring lane, open zEdit's `Skyrim SE` merge profile. Keep Clobber, the saved load order, and the original output name. Set the merge output root to a separate candidate directory. Do not overwrite the shipped output.
6. Check the candidate with `python tools/fix/monsters/merge_definition.py check --metadata "<candidate>/merge - Monsters Merged" --plugin "<candidate>/Monsters Merged.esp"`. The command exits nonzero on a map, cache assignment, merged identity, record type, or editor ID change. Stop on any difference. Do not update the baseline to accept renumbering.
7. Audit the final repaired merge with `python tools/fix/monsters/downstream.py --fixed-plugin ".scratch/monsters-fix/build/merged/Monsters Merged.esp"`. Add `--staged` to read the build's staged merge inputs instead of the lane copies. The report covers every merge-owned fixed field and later active plugins. It also checks later inputs inside the merge.
8. Preserve the Draugr Patrols shield's `MOD2` in the later `MM - Balance and Tweaks Patch.esp` override. The Rock Atronach and Rock Golem shields have no later merge-input or active gameplay override in the reviewed profile, including Balance and Tweaks and Synthesis. Rescan after changing those plugins. Preserve unrelated record fields. If a later generated plugin hides another fixed field, rerun that generator after the repaired sources and merge.
9. After accepting the candidate, hide the source ESPs again and restore the gameplay profile. Never activate the standalone merge input beside the shipped merge.

New Equippables retains its 38 original inputs and Clobber method. Check a candidate with `--merge "New Equippables Merged"` and its metadata directory. Its shipped cache includes 27 allocated IDs absent from its shipped plugin. The checker reports those baseline omissions separately and still rejects new identity changes.

The current fixed-record audit finds no later gameplay-plugin override of the 51 repaired Monsters identities. With `--staged`, the Balance and Tweaks shield override and the Bogmort fixes input both carry their fixed fields. The broader Synthesis, Occlusion, DynDOLOD, and compatibility-plugin overrides in the original review affect other records. Do not replace their unrelated changes.
