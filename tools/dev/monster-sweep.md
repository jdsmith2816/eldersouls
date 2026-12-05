# Monster sweep

The sweep inventories added and changed NPC bases offline. The live command tests four monsters per batch in qasmoke. It reloads a clean save after the loot checks and yields the game slot when normal work queues.

## Prepare and test offline

```powershell
python tools/dev/monster_sweep.py prepare
python -m unittest discover -s tools/dev -p test_monster_sweep.py -v
```

`prepare` reads the release profile, mounted BSAs and winning loose files. It writes its reports, observer and reader output under `.scratch/monster-sweep`. .NET also creates ignored build intermediates beside its project. It does not launch a game, claim a slot, deploy files or edit MO2.

The inventory includes all added or changed NPC bases, including unique bosses and conservative humanoid candidates. Static disposition does not exclude a scripted boss. The inventory resolves leveled lists and NPC templates. Merged actors retain their playable merged identity and their source identity where the recorded merge map provides it.

`inventory.json` contains each base's plugin, race, skeletons, animation projects, behavior graphs, spells, death items, inventory and script names. Its shared `vmad_records` map contains the complete VMAD bindings. Each monster's `assets` lists its asset roots. Follow their `dependencies` in `asset_checks` for mesh, texture and Havok providers. `script-providers.json` comes from `tools/audit/script_conflicts.py`'s provider calculation. Missing assets, missing scripts and parse errors are failures, not live passes. Static Havok checks cover projects, character files, skeletons and behavior graphs; optional clip names in generated graphs are tested through live animation instead.

The pinned Mutagen reader exports typed visual references from races, equipment, spells, effects, projectiles, impacts and other visual records. The inventory follows those references to their meshes and texture sets. Existing generated FaceGen meshes and face tints are included for the inherited traits source. The complete typed reference trace is in `visual-links/providers.jsonl`. Concrete NPC, item and spell leveled-list leaves are stored once in the top-level `leveled_lists` map.

The observer consists of a generated light plugin and three compiled Papyrus scripts. Its quest has one player alias for `OnHit` and six actor aliases for `OnSpellCast`. No event is inferred from a health change, attack-state sample or equipped spell.

Offline tests check inventory resolution, provider order, event attribution, verdict decisions, deployment restoration and crash bisection. They do not prove that a monster passes in Skyrim. Before the live run, every static-clean monster remains `pending-live`.

`prepare` also compares AlchemyAdjustments' noncanonical self-slot EFIDs with the typed reader, the read-only Original plugin and the saved 199-problem reference baseline. The exact headers, master tables and per-ingredient counts are in `reference-crosscheck.json`. Raw slots beyond the master table resolve to the plugin itself in the typed reader. They are not missing masters.

## Start during downtime

The existing flat lane must contain `Dev - Classic`, DevBench, SKSE and Crash Logger. Rebuild or sync that lane through `lane.py` if its plugins differ from the audited release. Do not deploy over a running lane.

First check the fixed-stage framing without certifying mechanics:

```powershell
python tools/dev/monster_sweep.py run --lane flat --frame-probe --wait-idle
```

Open its accepted wolf image before running the control batch. Captures with mean grayscale brightness below 5 on the 0 through 255 scale retry once, then fail. This rejects black fade frames; it does not prove that a creature is visible. The image judge must also accept the creature's presence.


```powershell
python tools/dev/monster_sweep.py run --lane flat --control --wait-idle --combat-timeout 45
```

Run the vanilla wolf, skeever, frost-casting draugr and mudcrab controls first. The control run stops after one batch. Every mechanical check must pass before the runner admits added creatures.

The runner writes `frames.json` beside the row result. Inspect a sample of its living and corpse frames. Then use eval's image judge in one batch:

```python
%load tools/dev/monster_judge.py
result = await judge_frames(
    ".scratch/monster-sweep/rows/control-ATTEMPT",
    hand_checks={
        "ABSOLUTE_FRAME_PATH": {"creature_visible": True, "textured": True, "bind_pose": False},
    },
)
```

Use the actual paths and observations from your inspection. The function writes `judge.json`. It accepts a yes probability of at least 0.9 and a no probability of at most 0.1. Other answers enter its review list with their frame paths. Calibration requires every control frame to pass and the inspected sample to agree. The file records the judge model and thresholds.

After calibration, run the added-creature batches:

```powershell
python tools/dev/monster_sweep.py run --lane flat --wait-idle --max-batches 1 --combat-timeout 45
```

Call `await judge_frames("ROW_FOLDER")` for each added batch. The judge checks visible bodies, textures, bind poses, missing parts, corpse placement and dropped items. It does not judge hit events, transforms, spells, inventory transfers or script ownership.

Controls are tied to the driver, stage helper, observer and judge-step hashes. Changing one requires another control run and calibration. A whole failed batch stops the session without an automatic retry.

Omit `--wait-idle` to exit when no idle slot is available. `--max-batches 1` limits a run to one batch. Use the same command to resume. `--batch-size` accepts one through four and is fixed for a progress file.

The runner takes an idle claim owned by its process. It does not reorder normal claims. It checks `lane.should_yield` before a launch and at each completed batch boundary. It closes only its own flat game and releases only its own claim. It launches with `--flat --fast-load`.

The first live run loads `ES228_Base` by default, enters qasmoke and creates an `ESMonsterSweepClean_` save with a deterministic suffix for this output folder and its inputs. Separate sweep folders do not overwrite each other's saves. Pass `--base-save NAME` to use another clean character save. No base save is created during offline preparation. The first-run check rejects a qasmoke fixture containing another actor. The fixture records its inventory fingerprint, complete observer build hash, base-save name, lane, reference set, player position and inventory.

Creating the clean fixture temporarily opens the death mod's engine save restriction and restores its previous value after the save attempt. It does not change the death quest's saving rules.

Before each batch, the runner reloads the clean cage fixture. `monster_stage.py` owns the curator's fixed player spot and heading, Dragonborn's `02A1B9` spawn marker, and the cage limits. The runner opens gate `02A1C2` for combat and spawns one subject at a time through the marker. Bounds and field of view determine placement. Large subjects stay within the cage depth while the camera moves back along the same line. Visual subjects can stand just outside the open gate for a close view.

Visual captures use a deterministic free-camera pose at the unchanged player's eye position. Pitch is computed from the eye-to-body-centre height difference and distance. The projected bounds determine the field of view. Each frame records its pose, pitch, distance, bounds and actual subject position. Two temporary white lights illuminate the subject. Captures hide the HUD and restore its visibility. The player remains in god mode at its original scale.

### Keep actor 3D synchronized

`EnableAI(False)` is not a valid visual freeze before relocation. In the live wolf test, `MoveTo` and `GetPosition` reported the new location while the rendered body stayed at its old location. `EnableAI(True)` with `SetDontMove(True)` updated the rendered body and stopped movement. Visual captures use that combination, then release `SetDontMove`. Disabling the subject itself remains valid for the paired hidden-model image.

Some dropped armor has loaded geometry but zero record bounds. Those rows use their explicit ground pose and record `bounds_source=explicit-ground-pose`. Zero record bounds alone do not prove that a model is missing. The geometry and image checks still apply.

Each actor receives these checks:

- Its reference has loaded 3D and named skeleton bones.
- Multiple articulated local bone transforms change across at least three timed observations during combat. Root movement cannot satisfy this check. The actor stays in the camera view so animation culling does not freeze off-screen bones.
- The player alias records a hit whose aggressor is this actor.
- Each castable spell or shout produces a matching `OnSpellCast` event. The runner equips each spell or shout and restores magicka, but does not call `Spell.Cast` to manufacture an event. Passive abilities and other non-cast spell types are recorded separately.
- New Papyrus error headers are counted once with their complete stacks, after the save-load baseline. A reference match and an attached or actor-spell script match attribute an error. External scripts acting on that reference and unrelated errors remain separate diagnostics.
- Killing the actor produces a dead reference whose 3D remains loaded. Its bones must move out of the alive pose and then settle. Knock-state observations are recorded. An essential base flag is restored immediately after the kill attempt.
- The engine opens the corpse's loot menu before inventory enumeration. Each playable runtime loot item can be dropped from the corpse, load its 3D, activate with engine default processing for the player and appear in the player's inventory. The corpse count must decrease. NonPlayable equipment and internal leveled-list entries are recorded separately, not treated as transferable loot. Living, combat, corpse and dropped-item frames identify their subject in `frames.json`.

The runner then reloads the clean save. It checks that batch-created references and picked-up inventory do not survive. This removes corpses, summons, dropped items and save-owned effects together. `Delete()` is only a fallback after a failed reload. A failed reload stops the session rather than admitting another batch with partial cleanup.

## Results and crashes

The runner writes these files under `.scratch/monster-sweep`:

| File | Contents |
|---|---|
| `report.md` | Summary, static failures, per-monster verdicts and crash state |
| `inventory.json` | Inventory and shared asset dependency/provider map |
| `script-providers.json` | Script providers calculated by the existing audit |
| `static-findings.json` | Deduplicated findings and all affected bases |
| `reference-crosscheck.json` | Current and Original EFIDs, typed resolutions, baseline match and loot reach counts |
| `crash-logger-session.json` | Crash Logger's successful load line from the fresh SKSE session whose header identifies this flat game |
| `summary.json` | Verdict counts and inventory errors |
| `progress.json` | Remaining work, the in-flight batch, results and bisection tree |
| `fixture.json` | Clean-save identity and baseline |
| `observer/build.json` | Compiled observer hashes and parsed alias bindings |
| `rows/<attempt>/runtime.jsonl` | Every DevBench request and response |
| `rows/<attempt>/*-monster.json` | Per-actor observations and reasons |
| `rows/<attempt>/result.json` | Batch outcome, assertions, samples and log excerpt |
| `rows/<attempt>/frames.json` | Creature, check, frame path and camera result for every capture |
| `rows/<attempt>/judge.json` | Image-only judgments, model, thresholds, calibration and review list |
| `control-progress.json` | Separate mechanical control results and driver/observer signature |
| `rows/<attempt>/crash/` | New Crash Logger logs copied before teardown |

The in-flight batch is saved before spawning. A process crash stops the run. On the next invocation, that batch is split into two halves ahead of untested work. Both halves are retained. Each crashing half is split until a singleton crashes. A singleton is reported as an isolated crash. If both halves stop crashing, the report records `interaction-or-not-reproduced`; it does not invent a single culprit.

A Python interruption without the batch's own recorded crash retries the entire in-flight batch. Logs from another game cannot start bisection. If the previous sweep's game still runs, the runner refuses to assume ownership. Close it through `lane.py` using its recorded owner before resuming.

The runner installs its observer only into the claimed, closed flat lane. It backs up the copied plugin lists and restores them byte-for-byte after closing. An unfinished deployment is reconciled on the next start. It refuses to overwrite an unowned observer path, edit a hardlinked plugin list or restore over somebody else's changes. It never installs into MO2.

The driver retains its claim while it closes the flat game and restores the observer deployment. It releases only after restoration. A normal claimant cannot start in the same lane between those operations.

To regenerate the report without running a game:

```powershell
python tools/dev/monster_sweep.py report
```

Keep the inventory and observer pinned during a sweep. Use another `--out .scratch/monster-sweep-NAME` for a changed inventory. `--reset-fixture` rebuilds the clean-save baseline at the next live start without discarding progress; use it only when the underlying fixture is intentionally replaced.
