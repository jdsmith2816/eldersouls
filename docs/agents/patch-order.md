# Classic archive and patch order

Read this guide before you change Classic's mod list or plugins, or regenerate behaviors, grass or LOD. `AGENTS.md` holds the rules that apply to every task.

Close MO2, Skyrim, and DynDOLOD before changing Classic. Do not close a running session someone else started to free the instance.

## Order

1. Install the available source archives with `python tools\upgrade\apply.py`. This disables their 1.5.3 predecessors without deleting the originals.
2. Apply the plugin repairs with `python tools\fix\update_esm_collisions.py --apply`, then `python tools\fix\groupb.py --apply`. The Group B pass runs RoM, Serana, Soulmancer, and BeastHHBB in that order and threads the General Patch and Synthesis outputs between them. Without `--apply`, it stages and verifies under `.scratch\groupb\combined`; `--dry-run` also prints the installation plan without changing the lane. Replaced files are backed up under `.scratch\groupb\backup`.
   Run `python tools\fix\dyndolod_scripts.py`, then `python tools\fix\dyndolod_messages.py --apply`. The script repair restores Zulfardin's shipped Tribute vendor, which did not work in 1.5.3, and compiles OCW's shipped quest-dressing source with the Steam Creation Kit.
   Run `python tools/fix/wayshrine_height.py --apply` before Synthesis. It restores Wyrmstooth's world max-height data in SWIFT's compatibility plugin and preserves every other field and record. Without `--apply`, it stages the repair under `.scratch/wayshrine-height`.
3. Regenerate behaviors, AllGUD, Synthesis, FaceGen, grass, and LOD only after those repaired plugins are installed. Generated outputs must reflect the final load order.
   Follow [the LOD chain guide](lod-chain.md) for the terrain-only inputs, ordered tool runs, installation with `python tools\upgrade\install_lod.py xLODGen TexGen DynDOLOD`, and verified BSA packaging.
   Never edit DynDOLOD output, by hand or by patch. Treat it as correct for the load order it was generated from. When its placement disagrees with the current source, the output is stale: fix the source record and rerun DynDOLOD. `dyndolod_scripts.py` and `dyndolod_messages.py` repair the source mods that DynDOLOD's log flags, not its output.
   Batch LOD regeneration. xLODGen, TexGen and DynDOLOD are too expensive to rerun for each change, so collect the changes that affect LOD (placements, terrain, models with LOD) in a pending list on their issue and regenerate once per batch, before a release candidate. When stale LOD gets in the way of a test session, disable the DynDOLOD output mod in that dev profile for the session instead of regenerating.

Do not compile or launch Classic between archive installation and the patch pass.

## Apply the manifest

Rebuild Dear Diary's custom-skill label fix before applying the manifest: `python tools\recreate\csf-ui\build.py --ffdec <ffdec.jar>`.

The build reads the pinned Dear Diary 3.0 Extended UI menu from the selected instance and writes only build artifacts under `tools\recreate\csf-ui\dist`. The manifest installs its StatsMenu above Dear Diary without replacing the Wood and Paper assets.

Build CFTO's missing Windhelm fragment before applying the manifest: `python tools/fix/cfto_fragment.py`. The builder reads the hash-pinned CFTO 2.0 download and writes `.scratch/cfto-fragment/mod/Scripts/TIF__051F5F71.pex`. The manifest installs this PEX-only addition as `Elder Souls - CFTO Missing Fragment`, above CFTO's Fixes and Winterhold mod. It preserves the shipped sibling's opcodes, properties, and fragment names without replacing the plugin.

Build the list-owned OAR settings before applying the manifest: `python tools/upgrade/oar_config.py`. The manifest enables `Open Animation Replacer - ES Config` above OAR in `1. Elder Souls` and `Dev - *` profiles. It hides the welcome banner and animation-loading progress box while keeping Shift+O available. Move any generated `overwrite/SKSE/Plugins/OpenAnimationReplacer.ini` outside MO2 so overwrite cannot replace the shipped settings.

Apply Classic's mod list changes (installs, mod and profile INI pins, overlays, Stock Game root files, enables and disables in every profile): `python tools\upgrade\apply.py` (MO2 closed; reads `tools\upgrade\manifest.toml`).

- Preview without touching MO2: `--dry-run`.
- Report config drift between each 1.5.3 mod and its successor: `python tools\upgrade\drift.py`.

## Group B repairs

`groupb.py` preserves its installed-original plugin inputs under `.scratch\groupb\combined\originals` before the first run. Keep that directory for repeatable rebuilds. The old mod folders remain read-only sources, not release providers. Monsters Merged is a copied upstream input, not a live junction. Each staged run refreshes it only from the original 1.5.3 merge or the exact output recorded in `.scratch\monsters-fix\installed.json`; `originals\upstream-inputs.json` records its hash and builder. Soulmancer uses the same receipt check rather than requiring the pre-repair merge.

To install an already verified staging run without rebuilding, use `python tools/fix/groupb.py --apply-staged` with the selected instance closed. This uses the normal installer and backups. It refuses changed staged files, changed installed inputs, a different lane, or a staging report with new reference problems. Run the full pass again if any input changed. Installation replaces each file atomically, so a running flat lane keeps its old hardlinked file. Processes in the selected instance, and processes whose executable path cannot be read, still block installation.

The Serana step keeps SDA 4.4.1's accepted features and thresholds. It repairs Bonds of Friendship's perk link, restores USSEP's starting drain02 spell on mental-model alias 3, and compiles the pinned Stage4 drain05 and stock dialogue outfit-call patches into `Elder Souls - Patches\Scripts`. The outfit fragment passes SDA's current-location and non-forced-refresh arguments. It also recreates the upstream-missing Alex-name romance fragment from its equivalent shipped response, preserving the scene call and stage-15 transition. Only PEX files ship. No new plugin is added. Group B uses the selected instance from `tools\reconstruct\paths.py` and repairs broken preserved-original junctions after a lane rename before checking their pinned hashes.

The Serana pass also preserves SDE's deleted courtyard INFO `00321D` and its `DLC1VQ03Hunter < 200` limits on `004B13` and `004B32`. The RoM pass carries the selected spectral Dragon Priest effect's description, hit art and keywords through the active General Patch without replacing ISC's audio. The optional RoM ISC patch stays inactive.

The General Patch also carries RoM's four Dawnbreaker effects with SDA's Serana exclusion first as an AND condition. The RoM pass copies each RoM record and preserves its remaining conditions and fields. Do not append the exclusion after the trailing OR group or copy SDA's complete stagger condition list.

Run `python tools\fix\groupb.py --audit-only` to audit every active plugin's typed references and master order without rebuilding. It writes `.scratch\groupb\combined\applied-references.json` and exits nonzero if any issue exists. The staged pass records the original issues separately and refuses to apply if the replacements introduce another issue; it does not repair unrelated existing references.

## Regenerate AllGUD

Build the xEdit compatibility repairs with `python tools/fix/allgud_scripts.py`. The builder requires the two hash-pinned, Wabbajack-patched 1.5.3 scripts in the selected instance. It writes repaired copies and a receipt under `.scratch/allgud/scripts`, never into the installed tool. Only the ARMA model container name and leading `meshes\` normalization change.

Run the repaired AlternateTextureModelsplosion first against the final release load order. Load its generated plugin and meshes, then run the repaired Weapon Mesh Generator with every weapon category, archive scanning, and static templates enabled. Keep mirrored staves disabled and the alternate-texture editor-ID prefix and suffix blank. Run the original Skeleton Patcher against the winning skeletons as well. Stage every output outside MO2.

The generation view must expose loaded BSA meshes as loose inputs because xEdit can export zero-filled buffers from those archives. After xEdit loads the final order, run `python tools/fix/allgud_resources.py --data .scratch/allgud/Data --log .scratch/allgud/resources-native-log.txt` against that physical view and its loading log; the working BSA reader follows the recorded archive order and never replaces loose winners.

Before installation, compare the complete inventory against the 1.5.3 output directives, resolve every failed input, and verify that every generated plugin model path exists in the staged meshes. Install the real plugin and meshes together with MO2 closed and a backup. Package the complete output through the [AllGUD release-asset policy](wabbajack.md#compile), not the plugin alone.

## Regenerate behaviors

Regenerate behaviors: run the MO2 executable `Pandora`. It runs unattended with the patch selection in `MO2\mods\Elder Souls - Pandora Output\Pandora_Engine\ActiveMods.json` (recovered from the 1.5.3 Nemesis cache; `tools\reconstruct\data\behavior_patches.json`) and writes only to that mod. The output folder comes from the manifest overlay `tools\upgrade\overlay\Pandora Behaviour Engine+\Settings.json`; Pandora 5.0.0-beta ignores the `--output` argument, so keep the overlay.

## Audit stale forwards

Audit later overrides against manifest replacements, installed list-owned fix plugins, and explicit fix-ledger record identities without changing either instance: `python tools\upgrade\stale_forwards.py`. Every active plugin can be a later overrider, including generated outputs and merges. The report separates winning changed-field disagreements from stale copies restored by the final winner. Independent edits require review and are not automatically bugs.

- Verify staged repairs with `--overlay-dir ".scratch/groupb/combined/first/out/Elder Souls - Patches" --out ".scratch/stale-forwards/staged"`; repeat `--overlay-dir` or `--overlay <plugin>` for other active replacements, and use `--insert-after <plugin>` or `--overlay-manifest <json>` for new active plugins.
- Overlay mirrored merges, not inactive merge-input fixes.
- Reports are `report.md` and `report.json` under `--out`, default `.scratch\stale-forwards`.
- Synthetic fixtures: `python -m unittest discover -s tools/upgrade -p test_stale_forwards.py`.
