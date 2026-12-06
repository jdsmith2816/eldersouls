# Death pack reference

A pack adds data to the installed Death system. It does not add executable script behavior. See [Supporting another mod](../README.md#supporting-another-mod) for the review and test procedure.

For the shipped integrations and their entry behavior, see [Supported mods](../README.md#supported-mods). Those pages are generated from the pack data and entry inventories.

The field reference includes source record IDs and quest-stage examples.

<details>
<summary>Spoilers and maintainer detail</summary>


## What JSON can change

Without recompiling the DLL or any scripts, you can add start gates, ignored kill targets, unsafe interior cells, world-flag exceptions, and entry bindings into an existing generated domain. You can also replace an existing domain's JSON policy or extend its spatial forms. A second pack with the same domain key is rejected. To replace a shipped policy, supply a replacement of its existing JSON filename, preserve its other rules, and check which file wins in your mod manager.

A new named domain is **not a complete JSON-only integration**. The native loader accepts its rules, but the installed policy script still needs its domain key, slot, count, and warning token. The [policy generator](https://github.com/jdsmith2816/eldersouls/blob/main/tools/recreate/death/build_realm_policy.py) writes those functions and token plans. The [controller](https://github.com/jdsmith2816/eldersouls/blob/main/tools/recreate/death/src/ElderSouls_DeathScript.psc) cancels native entry confirmation when the token is missing. New recovery owners and local checkpoint braziers also need generated script or record support. These changes need the repository toolchain and the Creation Kit Papyrus compiler, but not a DLL rebuild. Runtime addition of new named realms is planned, without a promised version.

## File and installation rules

Install UTF-8 JSON without a byte-order mark at `Data/SKSE/Plugins/ElderSoulsDeath/<id>.json`. The loader reads `.json` files in filename order at data load. Restart Skyrim after a change.

Ship your integration as its own mod folder, such as `Elder Souls - Death - <id>`, with `SKSE/Plugins/ElderSoulsDeath/<id>.json` inside it. Enable the folder above the core, as the [installer](https://github.com/jdsmith2816/eldersouls/blob/main/tools/recreate/death/install.py) does for shipped packs. Check file conflicts separately, especially for replacement JSON and patched PEX files. The folder name and JSON filename are packaging conventions, not additional parser fields.

Every plugin in `requires` must be loaded. Otherwise, the entire pack is skipped. An empty array adds no requirement. Unknown fields are ignored. A later pack that repeats an already accepted domain key is rejected as a whole, not merged. Domain forms are ordered by descending `priority`, then ascending `index`, with worlds before locations before cells.

These rules come from [PackLoader.h](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/src/PackLoader.h). The parser accepts integer numbers, not fractions or exponents. Use unique object keys. Form references are strings of the form `Plugin.esp:LOCALID`, with a nonempty plugin name and hexadecimal local ID no larger than `FFFFFF`. Do not include `0x` or the load-order prefix. For a light plugin, use its file-local ID, not its runtime `FE...` FormID.

## Minimal JSON-only pack

This example adds the reviewed Beyond Reach prison cell to the unsafe-cell rules. It needs `arnima.esm`, but no new domain, token, patched script, or DLL. The shipped Arnima pack already contains this rule, so you do not need this example alongside it. Use the pattern with your own reviewed interior cell instead.

Save the following as `arnima-prison.json`:

```json
{
	"schema": 1,
	"id": "arnima-prison",
	"requires": ["arnima.esm"],
	"domains": [],
	"gates": [],
	"flag_allowlist": [],
	"unsafe_cells": ["arnima.esm:12738A"]
}
```

The [shipped Arnima pack](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/packs/arnima.json) identifies this cell. An unsafe-cell rule prevents ordinary respawn there. It does **not** create an Enter or Turn back warning before entry. Such warnings require a domain and an intercepted route or patched script. Use `unsafe_cells` for reviewed interior prisons, not exterior grid cells.

## Top-level fields

All fields in this section are read by [the loader](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/src/PackLoader.h#L454-L703). Required arrays can be empty.

| Field | Type | Meaning and example |
|---|---|---|
| `schema` | Required integer | Must be `1`. |
| `id` | Required string | Pack identifier used in skip and rejection messages. Example: `"arnima-prison"`. |
| `requires` | Required string array | Loaded plugin names, all required. Example: `["arnima.esm"]`. |
| `domains` | Required object array | Spatial domains and their death policy. Example: the Boethiah domain below. |
| `gates` | Required object array | Entry bindings for placed references or base forms. Example: the Boethiah portal below. |
| `flag_allowlist` | Required form-reference array | Worlds exempt from the world no-fast-travel-flag veto. Example: `["ExampleRealm.esp:000800"]`. This does not bypass a domain guard or disabled fast-travel controls. |
| `start_gates` | Optional object array | Predicates that defer controller initialization during a character start. Example: `[{"quest":"ExampleStart.esp:000800","until_completed":true}]`. |
| `stage_confirms` | Optional object array | Quest-stage destinations for scripts that call `ESDeathEntry.ConfirmStage`. Example: the Arnima row below. |
| `recovery_owners` | Optional object array | Quest and player-alias identities for recovery owners. Example: `{"key":"custom-training","index":4,"quest":"ExampleTraining.esp:000800","alias":0}`. New identities also need generated policy support. |
| `unsafe_cells` | Optional form-reference array | Explicit unsafe parent cells. Example: `["arnima.esm:12738A"]`. |
| `ignored_targets` | Optional form-reference array | Actors or actor bases excluded from kill-gold rewards. Example: `["ExampleSummon.esp:000800"]`. The runtime checks the actor reference, base object, and actor base. |

The `Example*.esp` identities in tables are illustrative. Replace them with records from your loaded plugins. The runtime resolves forms after parsing. Valid JSON does not prove that a record exists or has the right type.

## Domain fields

Every field below is required in each `domains` object, including nullable fields and empty arrays. This is the shipped [Boethiah domain](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/packs/artifactsofboethiah.json), not an additional pack to install alongside it:

```json
{
	"key": "boethiah-plane",
	"index": 5,
	"priority": 10,
	"classification": "Conditional",
	"quest_owned": false,
	"owner_quest": null,
	"owner_alias": -1,
	"allow_after_release": false,
	"windows": [],
	"worlds": ["ArtifactsOfBoethiah.esp:004FC2"],
	"locations": [],
	"cells": ["ArtifactsOfBoethiah.esp:007244"]
}
```

| Field | Type | Meaning and example |
|---|---|---|
| `key` | String | Stable domain name, such as `"boethiah-plane"`. It must match the generated policy identity. |
| `index` | Integer | Saved domain slot, such as `5`. Use the assigned slot in `domain_slots.json`. Do not reuse another slot or invent a free one. |
| `priority` | Integer | Larger values take precedence in domain lookup. Example: `10`. |
| `classification` | String | `"Returnable"` never blocks by domain policy. `"Locked"` always blocks. `"Conditional"` blocks while any window is active. A Conditional domain with no windows also blocks. |
| `quest_owned` | Boolean | Whether a quest owns recovery in this domain. Example: `false`. This is not a new recovery implementation. |
| `owner_quest` | Form reference or `null` | Recovery quest. Use `null` when absent. It cannot be null when `quest_owned` is true. Example: `"ExampleRealm.esp:000801"`. |
| `owner_alias` | Integer | Player reference-alias ID in `owner_quest`, or `-1` when unused. Example: `0`. |
| `allow_after_release` | Boolean | Allows the domain's release state to bypass jail and unsafe-cell checks after an end stage is done and the domain no longer blocks. Example: `false`. True requires at least one window with a nonempty `ends` array. |
| `windows` | Object array | Quest and locked-door predicates. Example: the Glenmoril window below. |
| `worlds` | Form-reference array | Worldspaces in the domain. Example: `["ArtifactsOfBoethiah.esp:004FC2"]`. |
| `locations` | Form-reference array | Locations in the domain, including their descendants. Example: `["Glenmoril.esm:006FFC"]`. |
| `cells` | Form-reference array | Individual cells in the domain, including detached interiors. Example: `["ArtifactsOfBoethiah.esp:007244"]`. |

The [domain index](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/src/DomainIndex.h) matches a reference's cell, worldspace, and location ancestry. One place can belong to several domains. The [policy predicates](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/src/PolicyEval.h) define blocking and release. Domain slots, warning tokens, and recovery-owner slots are saved identities. The [slot table](https://github.com/jdsmith2816/eldersouls/blob/main/tools/recreate/death/domain_slots.json) is append-only. Do not reorder it or fill retired slots.

### Window fields

Every field is required. The example in [Glenmoril's hub domain](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/packs/glenmoril.json) has `quest` and `end_quest` set to `"Glenmoril.esm:007733"`, `start_stages: [70]`, `ends: [80]`, both booleans false, and `door: null`.

| Field | Type | Meaning and example |
|---|---|---|
| `quest` | Form reference or `null` | Quest tested for running state and start stages. Example: `"Glenmoril.esm:007733"`. |
| `require_running` | Boolean | Require `quest` to be running. Example: `false`. |
| `start_stages` | Integer array | At least one listed stage must be done. An empty array adds no start-stage requirement. Example: `[70]`. |
| `end_quest` | Form reference or `null` | Quest tested for end stages. It is not inferred from `quest`. Example: `"Glenmoril.esm:007733"`. |
| `ends` | Integer array | Any completed stage closes the window, except for the `residence_release` behavior below. Example: `[80]`. |
| `residence_release` | Boolean | Ignore `ends` when testing whether this window blocks. End stages can still contribute to the separate domain-release check. Example: `false`. |
| `door` | Form reference or `null` | If supplied, require this placed door to be locked. Example: `"ExampleRealm.esp:000802"`. |

Stages in these arrays must be integers from `0` through `65535`. Runtime stage-done tests do not match stage `0`. All predicates within one window must pass. Windows are alternatives. These are completed-stage tests, not numeric ranges of the quest's current stage. A missing quest has no done stages and is not running. A missing door is not locked.

## Gate fields

A gate supplies a destination when native door teleport data is insufficient, or when an interaction precedes the quest lock. Ordinary picked and automatic load doors into indexed domains do not each need a gate. The [native entry code](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/src/EntryWarnings.cpp) looks up the placed reference first, then its base form.

| Field | Type | Meaning and example |
|---|---|---|
| `trigger` | Required form reference | Entry reference or base form. Example: `"ArtifactsOfBoethiah.esp:0387F9"`. A base binding affects its instances. |
| `destination` | Required form reference | Placed destination reference used for domain lookup. Example: `"ArtifactsOfBoethiah.esp:00DD52"`. |
| `kind` | Required string | `"door"`, `"portal"`, `"book"`, or `"precursor"`. Selects the shader category, not a teleport implementation. All four shader categories default to off. |
| `prospective` | Required boolean | Uses the scripted-entry domain query, so the warning can precede the destination's active quest lock. Example: `true`. It does not itself advance a quest. |
| `first_stage` | Required integer | Inclusive current-stage lower bound when `quest` is present. Example: `30`. |
| `end_stage` | Required integer | Exclusive current-stage upper bound when `quest` is present. Example: `40`. Outside the interval, normal teleport-data lookup remains available. |
| `intercept` | Required boolean | Permit native activation interception for this binding. Example: `true`. False leaves activation to the ordinary door path or patched owning script. |
| `quest` | Optional form reference | Quest whose current stage controls the binding interval. Example: `"ArtifactsOfBoethiah.esp:003DFB"`. Omit it when unneeded. Null is not accepted here. |

The values above are the [Boethiah portal binding](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/packs/artifactsofboethiah.json). Gate stage fields are required even without a quest. They do not use the window stage-array validator. Use actual nonnegative quest stage values.

## Start gate fields

Each row blocks initialization while all predicates it specifies are true. Any active row keeps initialization blocked. If no start gates load, the runtime waits for MQ101 to complete. See [StartGate.h](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/src/StartGate.h) and [the runtime evaluation](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/src/EntryWarnings.cpp#L830-L859).

| Field | Type | Meaning and example |
|---|---|---|
| `quest` | Required form reference | Start quest. Example: `"Alternate Start - Live Another Life.esp:000DAF"`. |
| `until_completed` | Optional boolean, default `false` | Block until `quest` completes. Example: `true`. A missing quest counts as incomplete. |
| `start_stages` | Optional integer array, default empty | Require any listed stage to be done. Example: `[20]`. Values must be between `0` and `65535`. |
| `end_quest` | Optional form reference | Separate completion quest. Example: `"Skyrim.esm:03372B"`. |
| `end_until_completed` | Optional boolean, default `false` | Require `end_quest` to remain incomplete. Example: `true`. True requires `end_quest`. |

At least one predicate must exist: `until_completed` true, a nonempty `start_stages` array, or `end_until_completed` true. A JSON start gate controls initialization only. It does not add Statue of Mara dialogue, a new start option, or its voice files.

## Stage confirmation fields

These rows are lookup data, not hooks. A script must already call `ESDeathEntry.ConfirmStage`. [StageConfirms.cpp](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/src/StageConfirms.cpp) resolves the exact trigger, quest, and stage first, then a quest-and-stage row without a trigger.

| Field | Type | Meaning and example |
|---|---|---|
| `quest` | Required form reference | Quest about to advance. Example: `"arnima.esm:3B67E6"`. |
| `stage` | Required integer, `0` through `65535` | Target stage. Example: `70`. |
| `destination` | Required form reference | Placed destination used for confirmation. Example: `"arnima.esm:1DD65A"`. |
| `trigger` | Optional form reference | Exact triggering reference. Example: `"arnima.esm:6BD4E2"`. Omit for the quest-and-stage fallback. |

This [Arnima row](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/packs/arnima.json) works with the [patched shared stage trigger](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/scripts/patches/defaultsetStageTrigSCRIPT.patch). Adding the row without the patched script does not intercept a stage change.

## Recovery owner fields

Every field is required. The loader records these rows, but the generated policy script also names recovery owners and tests their aliases. Add a new owner through the canonical policy and regenerate that script.

| Field | Type | Meaning and example |
|---|---|---|
| `key` | String | Stable owner identity. Example: `"custom-training"`. |
| `index` | Nonnegative integer | Assigned recovery-owner slot, separate from domain slots. Example: `4`. A filled slot rejects the new owner row. |
| `quest` | Form reference | Quest that owns player recovery. Example: `"ExampleTraining.esp:000800"`. |
| `alias` | Integer | Player reference-alias ID, not its position in an editor list. Example: `0`. |

## Generated metadata, not runtime fields

[write_packs.py](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/tools/write_packs.py) also writes the following fields. The native loader ignores them. They neither load optional plugins nor verify script hashes at runtime.

| Field | Type | Meaning and example |
|---|---|---|
| `optional` | String array | Generator metadata excluded from required-plugin inference. Example: `["quest_pitfighter_dlc01.esp"]`. |
| `scripts` | Object array | Build provenance for patched scripts. Example: an entry in the shipped Glenmoril pack. |
| `scripts[].pex` | String | Output PEX path. Example: `"Scripts/GHReplayChaliceScript.pex"`. |
| `scripts[].upstream_pex_sha256` | String | SHA-256 of the selected original PEX. Example: `"e9d51400e53ef669bc2dd773419d550e2e8e809530b5a3b13d4f5b8b17956773"`. |
| `scripts[].patch_sha256` | String | SHA-256 of the patch file. Example: `"6095c2ca2f597286ac66e75db888b5d1953d06aac588a22c866624159f8fb90b"`. |

## Log messages

[The loader](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/src/PackLoader.h#L706-L789) does not emit a success line for each pack. In `ElderSoulsDeath.log`, [initialization](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/src/EntryWarnings.cpp#L1050-L1145) emits aggregate counts and the loader's notices.

| Message text | Meaning |
|---|---|
| `Skipped realm pack <id>: a required plugin is not loaded` | The pack contributed no rules. |
| `Rejected realm pack <id>: it repeats a domain key` | An earlier accepted file already supplied the domain. |
| `<filename>.json: Missing or wrong-type field <field>` | Pack parsing failed. Other parser errors also use the filename prefix. |
| `Cannot read realm packs from <directory>` | The pack directory could not be read. |
| `Rejected recovery owner <key>: slot already filled` | That owner row was not accepted. |
| `Guarded entry bindings loaded: <count>; realm domain forms: <count>; flag allow-list worlds: <count>` | Resolved gate, spatial-form, and flag-exception totals. |
| `Realm policy loaded: <count> domains, <count> recovery owners, <count> unsafe cells, <count> dungeon keywords, <count> ignored kill targets` | Policy storage and resolved rule totals. Domain and owner counts include slot storage, not a per-pack success result. |
| `Stage confirms loaded: <count>` | Resolved stage bindings. |
| `Start gates loaded: <count>` | Loaded start-gate rows. Check for unresolved-quest errors too. |
| `Entry binding skipped: trigger ...` or `Stage confirm skipped: quest ...` | At least one required record did not resolve. |
| `Realm domain <key> form <plugin>:<id> is not loaded` | A spatial form did not resolve. |

For the minimal example, confirm that `arnima.esm` is active, no skip or parser error names the pack, and the unsafe-cell behavior works in game. An unchanged aggregate count can mean another pack already supplied the same cell.

</details>
