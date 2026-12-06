# Audit and stage terrain repairs

Read this guide before changing LAND records, evaluating terrain gaps, or investigating tree and terrain clipping. Follow the instance and live-tool rules in [AGENTS.md](../../AGENTS.md).

## Recheck after a load-order change

Run this command from the repository root:

```text
python tools/audit/landscape_gaps.py
```

The command resolves the release profile without MO2. It audits the five official masters through the cleaned providers first. It checks six vanilla cells against Mutagen's exported height arrays and an independent signed-byte prefix-sum decoder. It then audits the active terrain, rebuilds the reviewed hash-pinned repair, and checks the staged overlay.

Reports stay under `.scratch/landscape-gaps`. `audit.json` records input hashes, each height gap, per-sample water and border exclusions, the size distribution, and overlay failures. `decode-validation.json` retains the independent reader comparison. The stable build output is `.scratch/landscape/mod/Elder Souls - Landscape Fixes.esp`; the manifest reads that folder.

No command in this workflow launches MO2 or Skyrim. The builders never install their output. Do not write to an instance while its MO2 or game session is running.

The builder publishes its staged plugin with an atomic replacement. Rebuilding cannot write through an existing staged hardlink. A later flat-only deployment must also replace the lane's data file atomically; never copy over a hardlinked file in place. Leave MO2 unchanged while another game session runs.

The overlay must remove every selected gap, introduce no geometry findings, and increase no existing height, normal, or color mismatch. The check also compares the actual plugin's texture links, layer data, vertex colors, and interior heights with the resolved inputs. Unchanged texture-layer payloads make texture findings invariant. An override-only ESL adds no new object IDs; the light-plugin object-ID limit is not a limit on the number of overridden LAND records.

The audit also compares the replacement against the active installed terrain overlay. A clean unpatched-baseline comparison alone cannot prove that an existing repair was retained. The Bonemist control checks the entire normal boundary and all four southern corner copies, not just the moved height samples.

## Review changed inputs

If a pinned input changes, the builder stops. Do not replace hashes without reviewing the terrain and its winning CELL and WRLD metadata.

1. Run `python tools/audit/landscape_gaps.py --audit-only` to refresh the count validation.
2. Run `python tools/fix/landscape_plan.py` to write a proposal under `.scratch/landscape-gaps`.
3. Review each source-side decision in `proposed-plan.json`. Official-master provenance outranks a curvature heuristic. A geometric preference between two mod-authored edges is an inference, not proof of area ownership.
   Preserve reviewed full-boundary normal matches and normal-only corner closures when adopting a new proposal. The active-overlay comparison rejects a replacement that drops an installed repair.
4. Stage a proposal with `python tools/fix/landscape.py --plan .scratch/landscape-gaps/proposed-plan.json --out .scratch/landscape-gaps/prototype`.
5. Adopt the reviewed operations and exact input hashes in `tools/fix/landscape/plan.json`. Rerun the single audit command.
6. Update the entries grouped by source mod in `tools/upgrade/fixes.toml`.

The planner excludes unchanged official seams and official seams that a mod already reduced. It proposes gaps of at least eight units. Eight units is one complete VHGT height step, not floating-point noise. An exposed eight-unit Wyrmstooth sample in Classic produced a visible black tear that disappeared in the matched candidate view. This supports eight units as a screening threshold, not a claim that every such gap is exposed or reachable. See the paired evidence in `.scratch/landscape-gaps/report.md`.

The planner never smooths interior heights or quantizes a requested boundary. It closes shared corners across all adjoining cells. It rejects unrepresentable signed-byte gradients and incomplete or inconsistent normal stencils. Normal regeneration uses the combined post-edit terrain and updates every copy of each affected shared vertex. Review rejected rows instead of weakening those checks.

## Interpret the counts

An edge count is not a visible-defect count. Diagonal corner findings are separate from cardinal height edges. Several Bethesda worlds contain large stored discontinuities. The report keeps the official baseline separate from mod changes.

Reachable candidates are exterior samples above their effective water plane and inside exported border-region polygons when those polygons exist. The water check resolves XCLW's default-height sentinels. Polygon boundaries count as inside. A candidate is not proof of a walkable route or exposed terrain. Cliffs, collision, buildings, artificial arena terrain, quest access, and submerged terrain need separate judgment. Missing border data is not proof that no other border restriction exists.

The decoder accumulates signed column-zero deltas down the rows, then accumulates each row eastward. It applies the factor of eight once. East/west comparisons use column 32 against column zero. North/south comparisons use row 32 against row zero. Signed XCLC coordinates select neighbors on both sides of zero.

The curator suggested that the remembered Creation Kit terrain and navmesh repairs may have belonged to an older project. Their location is not established, so they are not a positive control in either retained instance. The Bonemist repair and the asymmetric binary fixtures provide explicit positive controls here.

## Capture comparisons later

The screenshot runner only uses an already-running, claimed Classic game slot. It never launches a session or changes a load order. Read `python tools/audit/landscape_screenshots.py --help` before execution.

```text
python tools/audit/landscape_screenshots.py --phase before
python tools/audit/landscape_screenshots.py --phase before --execute --who LandscapeFix
python tools/audit/landscape_screenshots.py --phase after --execute --who LandscapeFix
```

The default plan ranks selected repairs by the largest reachable baseline gap at a vertex actually changed by the overlay. Each view records that sample index and distinguishes its gap from the whole-edge maximum, which may be underwater or unchanged. Capture the before phase without the terrain plugin and the after phase with it, in separate disposable sessions. Both phases use identical absolute positions. The after phase requires a completed before manifest with the same camera-plan hash. The runner checks the loaded plugin state, world, settled camera position, and angles before capture. It sets noon and clear weather without saving.

Each view stores an explicit camera position and angles. Bonemist uses the east-side pose that exposed the tear in an archived before capture. The original south-side pose looks into a boulder there. Other poses still need an exposure check during the capture batch.

Prepare each fresh disposable session for capture. Enable god mode with `tgm`, disable detection with `tdetect`, and disable combat AI with `tcai`. These are toggles; do not repeat them when their desired state is already set. Without that preparation, death respawn can move the player away from Bonemist and hitStop can slow time during capture.

Native capture is the default because the list has no registered DevBench capture provider. Use `--no-native` only to test a registered provider. Use `--flat` for an already-running claimed flat-lane session.

Do not execute either phase when the assignment prohibits game use. A prepared plan is not a completed screenshot comparison.

## Install a reviewed build

The reviewed expanded plugin is SHA-256 `7d018673babba89a27a37b40c596edc6958499f96b141d6a164bf9e94696a07b`. It has 52 LAND overrides and no new records. The plan and builder reproduce those bytes.

The two exposed Reach and Wyrmstooth tears are closed in matched views. The Bonemist repair remains intact. Keyboard walking crossed the Reach `-2,-20 N` sample 16, Wyrmstooth `17,-6 E` sample 18, and Bonemist `7,10 E` sample 9 in both directions without an observed fall-through, snag, or invisible wall. The Wyrmstooth route crosses the snow-covered rock above the LAND; it does not isolate LAND collision. The other 20 selected edges remain unverified or occluded. Do not describe them as visually clean.

1. Rebuild with `python tools/fix/landscape.py --out .scratch/terrain-install/rebuild`. Check the output hash against the reviewed plugin.
2. Re-evaluate changed inputs with the audit and the matched capture procedure above. Retain the original baseline until review is complete.
3. Before installation, walk the changed exposed edges in both directions with normal collision. Record positions, engine frames, and screenshots. A free-camera comparison alone does not check walking.
4. Close the target MO2 and game. Copy the reviewed ESP to a new sibling of `MO2/mods/Elder Souls - Landscape Fixes/Elder Souls - Landscape Fixes.esp`, verify the sibling's hash, then replace the destination with `os.replace`. Never overwrite the existing file in place.
5. Check the installed MO2 hash and the flat hash separately. A flat comparison restores its baseline by path replacement before releasing the slot. That independent flat file is intentionally stale after the MO2 installation; deploy the flat lane again before its next release-content test.
6. Run the tests below, `python tools/upgrade/fixes.py check`, and `python tools/check_paths.py`.

The retained walk driver and its positions, frame sequences, setup failures, and installation receipt are under `.scratch/terrain-install`. The copy-on-write capture driver remains `.scratch/flat-rows/expanded_capture.py`. Its bundle pins the Bonemist-only MO2 baseline, so create a newly reviewed bundle before using it after installation or an upgrade. It refuses an unexpected MO2 hash rather than silently changing the comparison.


## Tests

```text
python -m unittest discover -s tools/audit -p "test_landscape*.py"
python tools/upgrade/fixes.py check
```

The fixtures cover signed decoding, negative cell coordinates, shared edges and corners, water sentinels, border polygons, overlay regressions, partial-edge operations, normal regeneration on both adjoining LANDs, preserved interiors, deterministic plugin rebuilds, and reachable screenshot targets that actually changed.

## Tree and terrain clipping

Use `python tools/audit/tree_clipping.py --help` as the command reference. Keep clipping evidence separate from stored height-edge mismatches. A tree clipping through terrain does not establish a LAND seam.

```text
python tools/audit/tree_clipping.py audit --reuse
python tools/audit/tree_clipping.py build
python tools/audit/tree_clipping.py prototype-models --prototype-count 2
python -m pytest -q tools/audit/test_tree_clipping.py tools/audit/test_tree_records.py tools/audit/test_tree_navcut.py tools/audit/test_tree_patch.py
```

The audit reads the active winning records of `1. Elder Souls`, validated terrain heights, oriented OBND bounds, winning loose-file or BSA render triangles, and winning navmesh footprints. It uses full-height named trunk/bark geometry. Central-stem inference has medium confidence; alpha-stem inference has low confidence. PyNifly V30.4.0 supplies the mesh reader. Its first use downloads that reader into `.scratch`; no third-party mesh enters the repository.

The audit writes `.scratch/clipping/report.md`, ranked JSON, top-30 screenshot rows, and approval lists named `disable-list.json` and `navcut-list.json`. Every approval defaults to false. Root offsets use robust per-base placement calibration with scale. Sparse or noisy placement profiles lower confidence. A lower-stem-only report does not validate the full-height candidates. Rerun the full audit with the current source before approving its lists.

The audit excludes Initially Disabled references (`0x800`) and references parked at Z at or below `-30000`, including deleted references that Quick Auto Clean has undeleted and parked. These are not buried-tree candidates. The coverage fields `excluded-disabled` and `excluded-parked` count references, and overlap when both conditions apply.

DynDOLOD output is never edited by hand or by patch. When its placement differs from the last non-DynDOLOD source record, the audit labels the output stale and evaluates the source placement. The page shows the source plugin, the placement winner, and the base record type, including static and harvestable objects placed by Dark Forests. The builder resolves source references without DynDOLOD and refuses generated FormKeys. Load the patch before DynDOLOD and regenerate LOD in a batch after review. Game frames show the installed generated placement; the offline geometry shows the source placement.

`python tools/audit/tree_review.py` writes `.scratch/clipping/review.html` for case-by-case review. Open it from disk beside its `frames-review` and `scenes` folders. The page shows the highest ranked roads, wayshrines, buildings, walking routes, doors, floating trees, and buried trees. Each case has large, enlargeable frames and an interactive 3D inspection of the audit's exported tree, nearby objects, terrain, and walking mesh. The generator caches a hash-pinned three.js build under `.scratch/vendor` and embeds it in the page. No network or running game is needed to inspect the generated page.

Each case shows every finding for its placed reference, not just the finding that selected its category. Choose **Disable**, **Add navcut box**, **Move object**, **Leave as is**, or **Skip**. The audit's suggestion is labelled. Disable removes that placed object; a navcut keeps it and changes walking routes only. Move records intent without a computed destination, so the builder refuses it. The category, decision, and chosen-action filters help review the queue. Decisions, including rejections, remain in the same browser storage for the current audit inputs. Earlier approvals import without dropping blocked choices; the page flags those choices for recheck and the builder refuses them with the reason.

Disable eligibility comes from a typed scan of winning source records and their incoming links. Persistent references, enable parents, scripts on the reference or its base, quest links, and dependent records block Disable. Unreferenced FormList membership alone does not block it. The check follows FormList consumers and searches winning PEX scripts, distribution INIs, JSON, and TOML for external readers; their hashes are part of the safety cache key. The same refusal reason appears beside the disabled button and in the builder. A door-linked navmesh triangle blocks navcut even when other findings suggest it. [xEdit's triangle flags](https://github.com/TES5Edit/TES5Edit/blob/dev-4.1.6/Core/wbDefinitionsCommon.pas) define Door as bit 10 (`0x0400`); bit 11 is Found. A navcut on a door triangle could stop NPCs from using the door.

Export and save `approvals.json` beside the page before running `build`. The export retains `schema`, `inputs`, `disable`, and `navcut`, plus the chosen per-case actions. Only approved fixes enter the two build lists. Rejections stay in browser storage. Without that file, `build` reads the `approved` flags in the two lists.

`python tools/audit/tree_frames.py` prints paired camera plans for every case selected by the review page. `--execute --who TreeReviewUx2` captures them in an already running, claimed flat lane launched with `--no-enb`, at a resolution of at least 1600 pixels wide. It toggles grass off once with `tg`, hides the HUD with `tm`, sets noon and clear weather, and drives an absolute free camera. It loads the tree's cell and moves the player to the tree reference. It checks the player's position and worldspace after both moves. The player stays at that reference while the free camera moves; the two poses are independent. Check the first frame before continuing the batch: grass and the HUD must be gone, and the trunk target must be visible. Do not repeat `tg` in that session. The green cross marks the camera target near the tree, not a confirmed contact. The runner restores the HUD and starting location. Close the disposable session after capture to restore normal grass rendering. It does not launch a session or edit a profile. New captures use `frames-review`; older top-30 frames remain in `frames`.

If geometry hides a subject, save reviewed camera corrections in `.scratch/clipping/frame-overrides.json`. Each frame ID maps to an absolute `position` and `target`, each with three coordinates. The runner retakes changed poses while preserving unchanged frames. `--exclude-case CASE` leaves a failed capture case available in 3D and hides its stale game frames. The page labels it "No game frame yet; inspect the 3D view."

The default audit requests two real winning-model NAVCUT prototypes. `prototype-models` reruns that phase without the audit. Review the generated round-trip evidence before treating either prototype as verified. The builder preserves each source NIF's original format, including LE-format data that Skyrim SE accepts.

Edit only reviewed approvals before running `build`. Approvals without a scoped review reject changed plugin or profile hashes. A reviewed rebase may retain a `review_scope` containing the approved references, their context objects and bases, source winners for REFR, CELL, WRLD, LAND and NAVM records in their cells, and the relevant winning model hashes. The scoped builder checks those records and models instead of rejecting unrelated load-order edits. It checks disable safety against the current inputs. It stages disable overrides and independent boxes that use CollisionMarker STAT `00000021`, a REFR `XPRM` box primitive, and collision layer 49 in `XTRI`. It never edits navmeshes. `prototype-models` stages hash-pinned embedded hexagonal-prism NAVCUT mesh prototypes and TREE base overrides with the `Obstacle` flag, `0x02000000`. It checks render and collision round trips.

Before the release compile, run `python tools/audit/tree_review_gate.py .scratch/tree-build2/current-audit/approvals.json --require-installed`. This rechecks the 54 approved references and their cells without rerunning geometry. It rejects changed source winners, new or changed cell contents, changed reviewed models, or a placement patch that no longer wins exactly its approved disables. A scoped navcut derivative also pins the generated plugin's hash and maps each approved tree to its new box reference. The installed check requires exactly those active winning boxes, CollisionMarker bases, layer 49, upright rotation and XPRM half-height 128. Both tree plugins load before DynDOLOD. It never changes approvals or generated LOD. Keep the original curator export unchanged; retain each scoped derivative beside it.

The source snapshot excludes all generated plugins: `DynDOLOD.esm`, `DynDOLOD.esp`, and `Occlusion.esp`. Regenerating LOD must not replace the reviewed source winners with generated cell overrides or generated FormKeys. Correct a historical scope that included generated records only after comparing the generated-excluded winners against hash-pinned review-time source inputs. Keep a backup and record that evidence in the scoped derivative. Never rebaseline a changed source record.

Prefer reviewed per-reference boxes until baseline and comparison runs establish model-wide cell-load, frame-time, and pathing costs. Neither NAVCUT option fixes clipping through buildings. These commands never launch MO2 or Skyrim, install output, or enable plugins.

Per-reference boxes stay upright. They retain the tree's yaw but set pitch and roll to zero. Their horizontal centre follows the measured trunk, and their vertical centre uses terrain height. The full height is 256 units, so the box extends 128 units above and below ground to cover floating or sunken navmesh. The staged manifest records the centre, radius, height, and yaw. A missing terrain height stops the build.
