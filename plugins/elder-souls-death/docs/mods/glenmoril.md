# GLENMORIL

[Elder Souls - Death guide](../index.html) · [Pack field reference](../packs.md)

Pack `glenmoril`. Required plugins: `Glenmoril.esm`.

[Mod on Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/32998)

Enter or Turn back is a choice before travel. An acknowledgement offers Continue only before travel. An after-arrival notice offers Continue after travel and cannot cancel the journey. Warnings are remembered after actual arrival. An unrecognized scripted route into an unwarned guarded realm retains the after-arrival notice.

## Realms and entry routes

| Realm | How you enter | Warning |
|---|---|---|
| Hub regions | A door or portal | Enter or Turn back |
| Hub regions | A door, portal, or scripted interaction | Enter or Turn back |
| Mission and dream realms | A door or portal | Enter or Turn back |
| Mission and dream realms | Scripted travel | Enter or Turn back |
| A pocket realm | A door or portal | Enter or Turn back |
| A pocket realm | Scripted travel | Enter or Turn back |

Guarded deaths reload a save without changing your previous grave. Some realms are guarded only during a quest interval.

<details>
<summary>Spoilers and maintainer detail</summary>

## Integration records

[Shipped pack JSON](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/packs/glenmoril.json) defines the installed rules. [Entry coverage](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/entry-coverage.md) records the reviewed routes. These inventories describe coverage, not proof that every route passed a runtime test.

### Special rules

Glenmoril is a staged world, not one permanently guarded map. The Lalanoah and hunter-headquarters hub window begins after quest Glenmoril.esm:007733 stage 70 is done and ends after stage 80 is done. Mission and dream realms have their own windows. The Scuttling Void stays locked while resident.

Mission dialogue confirms before the journey's quest or equipment changes. Completed-mission replay chalices confirm before resetting or starting the quest and before registering for sleep. Turn back leaves the chalice available for another attempt.

### Glenmoril, Lalanoah's realm and hunter headquarters

Domain `glenmoril-hubs`. Death reloads a save while a listed quest or locked-door window is active. Your previous grave stays unchanged.

| Scope | Records |
|---|---|
| Worlds | `Glenmoril.esm:006F1A`, `Glenmoril.esm:00981E` |
| Locations and descendants | `Glenmoril.esm:006F1B`, `Glenmoril.esm:00981F` |

| Guard windows. Fields follow the pack reference. |
|---|
| `{"door": null, "end_quest": "Glenmoril.esm:007733", "ends": [80], "quest": "Glenmoril.esm:007733", "require_running": false, "residence_release": false, "start_stages": [70]}` |

| Entry route | Warning | Evidence |
|---|---|---|
| `Glenmoril.esm:0073D4` to `Glenmoril.esm:0073ED` (E0200) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `Glenmoril.esm:0077AA` to `Glenmoril.esm:008401` (E0201) | Enter or Turn back | Pre-entry confirmation. defaultsetStageActSCRIPT sets zzzLrhMq01 stage70. Confirmation precedes the stage-owned guarded hub sequence. |
| `Glenmoril.esm:007B91` to `Glenmoril.esm:007B8E` (E0202) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `Glenmoril.esm:00D5FB` to `Glenmoril.esm:00DCEF` (E0203) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `Glenmoril.esm:00DCF4` to `Glenmoril.esm:00DCF0` (E0204) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `Glenmoril.esm:00DCFA` to `Glenmoril.esm:00DCF1` (E0205) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `Glenmoril.esm:00DCFB` to `Glenmoril.esm:00DCF2` (E0206) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `Glenmoril.esm:00DD16` to `Glenmoril.esm:00DCF3` (E0207) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `Glenmoril.esm:00DE26` to `Glenmoril.esm:00DE25` (E0208) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `Glenmoril.esm:01719B` to `Glenmoril.esm:017198` (E0209) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `Glenmoril.esm:017737` to `Glenmoril.esm:017738` (E0210) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `Glenmoril.esm:0552B6` to `Glenmoril.esm:009B43` (E0211) | Enter or Turn back | Pre-entry confirmation. XTEL |

### Glenmoril mission and dream realms

Domain `glenmoril-missions`. Death reloads a save while a listed quest or locked-door window is active. Your previous grave stays unchanged.

| Scope | Records |
|---|---|
| Worlds | `Glenmoril.esm:009598`, `Glenmoril.esm:009DE8`, `Glenmoril.esm:00AA1A`, `Glenmoril.esm:00BC78`, `Glenmoril.esm:00CA16`, `Glenmoril.esm:00DE4D`, `Glenmoril.esm:00EF8C`, `Glenmoril.esm:00FDFA`, `Glenmoril.esm:0109CC`, `Glenmoril.esm:01159E` |
| Locations and descendants | `Glenmoril.esm:009599`, `Glenmoril.esm:009DEA`, `Glenmoril.esm:00AA1B`, `Glenmoril.esm:00BC7D`, `Glenmoril.esm:00CA17`, `Glenmoril.esm:00DE4E`, `Glenmoril.esm:00EF8D`, `Glenmoril.esm:00F817`, `Glenmoril.esm:0109CD`, `Glenmoril.esm:0115A0` |

| Guard windows. Fields follow the pack reference. |
|---|
| `{"door": null, "end_quest": "Glenmoril.esm:010323", "ends": [100], "quest": "Glenmoril.esm:010323", "require_running": false, "residence_release": false, "start_stages": [10]}` |
| `{"door": null, "end_quest": "Glenmoril.esm:012587", "ends": [80], "quest": "Glenmoril.esm:012587", "require_running": false, "residence_release": false, "start_stages": [10]}` |
| `{"door": null, "end_quest": "Glenmoril.esm:014B78", "ends": [70], "quest": "Glenmoril.esm:014B78", "require_running": false, "residence_release": false, "start_stages": [10]}` |
| `{"door": null, "end_quest": "Glenmoril.esm:0175E7", "ends": [90], "quest": "Glenmoril.esm:0175E7", "require_running": false, "residence_release": false, "start_stages": [10]}` |
| `{"door": null, "end_quest": "Glenmoril.esm:03B8F6", "ends": [140], "quest": "Glenmoril.esm:03B8F6", "require_running": false, "residence_release": false, "start_stages": [10]}` |

| Entry route | Warning | Evidence |
|---|---|---|
| `Glenmoril.esm:009810` to `Glenmoril.esm:009752` (E0212) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `Glenmoril.esm:00DCEF` to `Glenmoril.esm:00D5FB` (E0213) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `Glenmoril.esm:00DCF0` to `Glenmoril.esm:00DCF4` (E0214) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `Glenmoril.esm:00DCF1` to `Glenmoril.esm:00DCFA` (E0215) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `Glenmoril.esm:00DCF2` to `Glenmoril.esm:00DCFB` (E0216) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `Glenmoril.esm:00DCF3` to `Glenmoril.esm:00DD16` (E0217) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `Glenmoril.esm:00DE25` to `Glenmoril.esm:00DE26` (E0218) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `Glenmoril.esm:017198` to `Glenmoril.esm:01719B` (E0219) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `QF_zzzGHReplayMq02_048C5FD1.Fragment_2` on `Glenmoril.esm:010323` to `Glenmoril.esm:010A9D` | Enter or Turn back | pre-entry. GHReplayChaliceScript confirms the mission domain before resetting or starting the replay quest. Its later sleep/respawn move is already accepted. |
| `QF_zzzGHReplayMq03_04967042.Fragment_2` on `Glenmoril.esm:012587` to `Glenmoril.esm:010A9D` | Enter or Turn back | pre-entry. GHReplayChaliceScript confirms the mission domain before resetting or starting the replay quest. Its later sleep/respawn move is already accepted. |
| `QF_zzzGHReplayMq04_04B505B7.Fragment_2` on `Glenmoril.esm:014B78` to `Glenmoril.esm:010A9D` | Enter or Turn back | pre-entry. GHReplayChaliceScript confirms the mission domain before resetting or starting the replay quest. Its later sleep/respawn move is already accepted. |
| `QF_zzzGHReplayMq05_04F7C558.Fragment_2` on `Glenmoril.esm:0175E7` to `Glenmoril.esm:010A9D` | Enter or Turn back | pre-entry. GHReplayChaliceScript confirms the mission domain before resetting or starting the replay quest. Its later sleep/respawn move is already accepted. |
| `QF_zzzGHReplayMq06_0403B8F6.Fragment_2` on `Glenmoril.esm:03B8F6` to `Glenmoril.esm:010A9D` | Enter or Turn back | pre-entry. GHReplayChaliceScript confirms the mission domain before resetting or starting the replay quest. Its later sleep/respawn move is already accepted. |

### Glenmoril, Scuttling Void

Domain `glenmoril-void`. Death reloads a save while you are in this realm. Your previous grave stays unchanged.

| Scope | Records |
|---|---|
| Worlds | `Glenmoril.esm:000D62` |
| Locations and descendants | `Glenmoril.esm:006FFC` |
| Cells | `Glenmoril.esm:0162A6` |

| Entry route | Warning | Evidence |
|---|---|---|
| `Glenmoril.esm:007B8E` to `Glenmoril.esm:007B91` (E0220) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `QF_zzzGHMq02Infection_049A5019.Fragment_0` on `Glenmoril.esm:012C78` to `Glenmoril.esm:012C30` | Enter or Turn back | pre-entry. The last clean mission dialogue confirms the Scuttling Void before the mission-resolution dream starts. The stage handler itself is not paused. |
| `QF_zzzGHMq03BO_049A5034.Fragment_0` on `Glenmoril.esm:012C8D` to `Glenmoril.esm:012C30` | Enter or Turn back | pre-entry. The last clean mission dialogue confirms the Scuttling Void before the mission-resolution dream starts. The stage handler itself is not paused. |
| `QF_zzzGHMq04BO_04B369C2.Fragment_0` on `Glenmoril.esm:0149C9` to `Glenmoril.esm:012C30` | Enter or Turn back | pre-entry. The last clean mission dialogue confirms the Scuttling Void before the mission-resolution dream starts. The stage handler itself is not paused. |

## Sources

[plugins/elder-souls-death/scripts/patches/GHReplayChaliceScript.patch](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/scripts/patches/GHReplayChaliceScript.patch)

[tools/recreate/death/scan/policy.json](https://github.com/jdsmith2816/eldersouls/blob/main/tools/recreate/death/scan/policy.json)

[Decisions and runtime limitations in issue #228](https://github.com/jdsmith2816/eldersouls/issues/228).

</details>
