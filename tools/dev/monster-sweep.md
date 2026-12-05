# Monster sweep

The offline inventory retains added and changed NPC bases. Live tier 1 tests one representative per distinct skeleton set and behavior-graph set. Representatives maximize race, body-model and custom-spell coverage. Body models, textures and skin bones are audited offline. Only offline cases that cannot be decided from their assets need additional live checks. Tier 2 cast-tests custom-effect spells not assigned to tier 1. Non-humanoid creatures run before custom-race humanoids, with custom skeletons or behavior first. Each batch has at most four cases and yields to normal claims after its clean-save reload.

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

Run the vanilla wolf, skeever, frost-casting draugr and mudcrab controls first. The control run stops after one batch. Every gate check must pass before the runner admits added creatures.

The runner writes `frames.json` beside the row result. Open the control frames, including its empty-cage and hidden-creature negatives. Then use eval's image judge in one batch:

```python
%load tools/dev/monster_judge.py
result = await judge_frames(
    ".scratch/monster-sweep/rows/control-ATTEMPT",
    hand_checks={
        "ABSOLUTE_FRAME_PATH": {"creature_visible": True, "textured": True, "bind_pose": False},
    },
)
```

Use the actual paths and observations from your inspection. The function writes `judge.json`. It accepts a yes probability of at least 0.9 and a no probability of at most 0.1. Other answers enter its review list with their frame paths. The file records hand-check agreement, the judge model and thresholds. Uncertain answers do not block mechanically certified batches and never become a visual pass or failure.

After the mechanical controls pass, build the representative plan:

```powershell
python tools/dev/monster_cases.py
```

This reads the pinned flat-lane plugin snapshots, not changing MO2 source files. It writes `cases.json` with every representative, represented base and exclusion. It prints the case count and a flat-time planning estimate from the passing control batch. The estimate is not a measured added-creature runtime.

Run the added-creature cases. The default gate is `core`, which is the Classic sweep. Pass `--gate full` for post-Classic work that still needs the detailed assertions.

```powershell
python tools/dev/monster_sweep.py run --lane flat --wait-idle --gate core --combat-timeout 45
python tools/dev/monster_sweep.py run --lane flat --wait-idle --gate full --combat-timeout 45
```

Both modes run the same checks, including authored dissolution, conjure deletion, invulnerability and NoActivation exemptions. Do not delete those checks. `core` fails a case only for a crash or hang, Papyrus errors attributed to the creature's own scripts and effects, no loaded 3D, or a confident missing-body or purple-texture judgment. Forced casts, natural hits, ragdoll settle, corpse bone reads, corpse activation, loot pickup and placement precision are recorded on the row and do not fail the case or stop the batch. Asset paths and collision stay in the offline audits. `full` keeps today's corpse, loot, cast, hit, ragdoll and placement assertions as failures. Only a whole batch with harness faults stops automatically. Creature findings, including script errors, remain failures and do not stop later cases.

Run the remaining custom spell witnesses with `--tier 2`. Run `python tools/dev/monster_body_audit.py` for the complete offline body audit, then render its undecidable profiles with `--tier 3`. Clear offline failures do not enter tier 3. Each phase has separate progress. Each cast's wait comes from its real cast-time metadata plus the margin recorded in `cases.json`; it is not a fixed 45 seconds.

Call `await judge_frames("ROW_FOLDER")` for each added batch, then regenerate the report. `visual-review.json` and the report identify each uncertain creature, frame path and question for the curator. Uncertain answers do not fail a case. In `core`, a confident visual failure counts only for a missing body or a purple texture. In `full`, any confident visual mismatch remains a failure. The judge checks visible bodies, textures, bind poses, missing parts, corpse placement and dropped items. It does not judge hit events, transforms, spells, inventory transfers or script ownership.

Controls are tied to the driver, stage helper, model-bound reader, runtime authoring reader, observer and judge-step hashes. Mechanical changes require another control run. An explicitly accepted visual-only change retains the original control signature and evidence with the acceptance record. Every gate failure is classified as a harness fault or a creature finding.

Omit `--wait-idle` to exit when no idle slot is available. `--max-batches 1` limits a run to one batch. Use the same command to resume. `--batch-size` accepts one through four and is fixed for a progress file.

The runner takes an idle claim owned by its process. It does not reorder normal claims. It checks `lane.should_yield` before a launch and at each completed batch boundary. It closes only its own flat game and releases only its own claim. It launches with `--flat --fast-load`.

The first live run loads `ES228_Base` by default, enters qasmoke and creates an `ESMonsterSweepClean_` save with a deterministic suffix for this output folder and its inputs. Separate sweep folders do not overwrite each other's saves. Pass `--base-save NAME` to use another clean character save. No base save is created during offline preparation. The first-run check rejects a qasmoke fixture containing another actor. The fixture records its inventory fingerprint, complete observer build hash, base-save name, lane, reference set, player position and inventory.

Creating the clean fixture temporarily opens the death mod's engine save restriction and restores its previous value after the save attempt. It does not change the death quest's saving rules.

Before each batch, the runner reloads the clean cage fixture. `monster_stage.py` owns the curator's fixed player spot and heading, Dragonborn's `02A1B9` spawn marker, and the cage limits. The runner opens gate `02A1C2` for combat and spawns one subject at a time through the marker. Actor placement and visual framing are separate. The actor is relocated before the player returns to the fixed spot, so a melee attacker cannot occupy that reset point. Only the camera retreats for a large body. Oversized subjects use the cage's centre line rather than failing its depth guard. Movement remains frozen during the transition from photography to combat staging.

Pitch and camera distance come from the eye-to-body-centre difference and measured bounds. Native angles wrap at two pi; the pitch check compares their normalized difference. Huge subjects retain their actual camera readback without a pitch-tolerance failure. Projected bounds determine the field of view. Each frame records its pose, pitch, distance, bounds and actual subject position. One warm candle light illuminates the subject. Captures hide the HUD and restore its visibility. The player remains in god mode at its original scale.

Before every capture, the runner closes Book, MessageBox, Lockpicking, Container and Barter menus through DevBench. It waits until none remains in `openMenus`. Message boxes use their cancel button through the menu tool because hiding the window alone does not dismiss their callback. A menu that stays open prevents the capture.

### Keep actor 3D synchronized

`EnableAI(False)` is not a valid visual freeze before relocation. In the live wolf test, `MoveTo` and `GetPosition` reported the new location while the rendered body stayed at its old location. `EnableAI(True)` with `SetDontMove(True)` updated the rendered body and stopped movement. Visual captures use that combination, then release `SetDontMove`. Disabling the subject itself remains valid for the paired hidden-model image.

Loaded dropped armor and actors can report unusable record bounds. Those rows read their base model or body-ARMA NIF bounds from the flat lane and record the models, providers and hashes. Actor body bounds combine all assigned base models. Conflicting archived copies stop the row rather than guessing a winner. Dropped items are temporarily keyframed for placement and restored to their original motion type. Zero record bounds alone do not prove a missing model.

Corpse captures preserve the reference's settled position, orientation and AI state. Only the camera and temporary lights change after the ragdoll settles. Living actors use enabled AI with movement frozen during spell relocation, then resume movement before the cast observation.

Each actor receives these checks:

- Its reference has loaded 3D and named skeleton bones.
- Multiple articulated local bone transforms change across at least three timed observations during combat. Root movement cannot satisfy this check. The actor stays in the camera view so animation culling does not freeze off-screen bones.
- The player is moved to 90 to 170 units from the actor on a MoveTo landing, facing it, with AI on, before combat observation. A landing outside that window is a harness miss. Natural hits in that window are recorded and are not a failure.
- Assigned custom-effect spell or shout targets are forced. Fire-and-forget spells use Papyrus `Spell.RemoteCast`. Concentration spells use the console form `<actor>.cast <spell> 14 left|right|voice`. If that force does not apply an effect for the cast type, the forced check is not applicable and the natural window is the evidence. A magic score of 0 makes a spell not applicable.
- New Papyrus error headers are counted once with their complete stacks, after the save-load baseline. A reference match and an attached or actor-spell script match attribute an error. External scripts acting on that reference and unrelated errors remain separate diagnostics. A missing DodgeID animation variable is expected list-wide and is not a finding.
- Killing an ordinary actor produces a dead reference whose 3D remains loaded, moves out of the alive pose and then settles. Base-authored ghost or summon flags, ghost keywords, explicit no-corpse script properties, and an effect script that deletes a conjure can instead permit dissolution. That check still requires an observed dead reference and absent 3D. Its death evidence names the authoring rule. No corpse frame or loot pass is invented for a dissolved or deleted body. Those checks are not applicable. An essential flag is restored immediately after the kill attempt.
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
| `cases.json` | Risk-ordered representatives, signature tuples, all represented bases, exclusions and planning estimate |
| `case-progress.json` | Separate live progress and bisection state for the scoped representative cases |
| `spell-progress.json` | Separate progress for uncovered custom-effect spell witnesses |
| `body-review-progress.json` | Separate live progress for the offline body profiles that need engine inspection |
| `body-audit/results.json` | Every offline body profile, asset provider, NIF parse, texture and skin-bone finding |
| `body-audit/live-cases.json` | Only undecidable body profiles, with every represented base and reason |
| `runtime-authoring.json` | Pinned base flags, lifecycle permissions, body models and body-audit load status |
| `visual-review.json` | Creature, frame path, question and probability for each uncertain image judgment |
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
