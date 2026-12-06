# The Wheels of Lull

[Elder Souls - Death guide](../index.html) · [Pack field reference](../packs.md)

Pack `wheelsoflull`. Required plugins: `WheelsOfLull.esp`.

[Mod on Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/748)

Enter or Turn back is a choice before travel. An acknowledgement offers Continue only before travel. An after-arrival notice offers Continue after travel and cannot cancel the journey. Warnings are remembered after actual arrival. An unrecognized scripted route into an unwarned guarded realm retains the after-arrival notice.

## Realms and entry routes

| Realm | How you enter | Warning |
|---|---|---|
| A guarded interior | A door or portal | Enter or Turn back |
| A guarded interior | A door, portal, or scripted interaction | Enter or Turn back |
| A guarded interior | An item interaction | Enter or Turn back |
| Hub and mission interiors | A door or portal | Enter or Turn back |
| Hub and mission interiors | A door, portal, or scripted interaction | Enter or Turn back |
| Hub and mission interiors | An item interaction | Enter or Turn back |
| Hub and mission interiors | Scripted travel | Enter or Turn back |

Guarded deaths reload a save without changing your previous grave. Some realms are guarded only during a quest interval.

<details>
<summary>Spoilers and maintainer detail</summary>

## Integration records

[Shipped pack JSON](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/packs/wheelsoflull.json) defines the installed rules. [Entry coverage](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/entry-coverage.md) records the reviewed routes. These inventories describe coverage, not proof that every route passed a runtime test.

### Whistling King's foundry encounter

Domain `lull-foundry-encounter`. Death reloads a save while a listed quest or locked-door window is active. Your previous grave stays unchanged.

| Scope | Records |
|---|---|
| Cells | `WheelsOfLull.esp:152225` |

| Guard windows. Fields follow the pack reference. |
|---|
| `{"door": "WheelsOfLull.esp:18AB39", "end_quest": null, "ends": [], "quest": null, "require_running": false, "residence_release": false, "start_stages": []}` |
| `{"door": "WheelsOfLull.esp:18AB3E", "end_quest": null, "ends": [], "quest": null, "require_running": false, "residence_release": false, "start_stages": []}` |

| Entry route | Warning | Evidence |
|---|---|---|
| `WheelsOfLull.esp:18580D` to `WheelsOfLull.esp:18AB3E` (E0234) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `WheelsOfLull.esp:18AB54` to `WheelsOfLull.esp:18AB39` (E0235) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `WheelsOfLull.esp:2FB6F4` to `WheelsOfLull.esp:18AB39` (E0236) | Enter or Turn back | Pre-entry confirmation. Whistling King trigger confirms before either door locks, controls disable, the boss moves, or doOnce changes. The trigger volume can have no visible geometry. |
| `WheelsOfLull.esp:49E1B1` to `WheelsOfLull.esp:49E1A0` (E0237) | Enter or Turn back | Pre-entry confirmation. _Lull_IdiotScript confirms the selected destination in its owning script; shader-only binding. |
| `_Lull_IdiotScript.OnEquipped` on `WheelsOfLull.esp:49E199` to `WheelsOfLull.esp:49E1A0` | Enter or Turn back | pre-entry. The lantern is MISC, not slotted equipment. Each branch confirms before adding equipment, teleporting, or changing usage globals. |

### Wheels of Lull, Lull-Mor and mission interiors

Domain `lull-hub`. Death reloads a save while a listed quest or locked-door window is active. Your previous grave stays unchanged.

| Scope | Records |
|---|---|
| Locations and descendants | `WheelsOfLull.esp:4EF8F8`, `WheelsOfLull.esp:4EF8F9`, `WheelsOfLull.esp:4EF8FE`, `WheelsOfLull.esp:4EF8FF` |
| Cells | `WheelsOfLull.esp:00AA4E` |

| Guard windows. Fields follow the pack reference. |
|---|
| `{"door": null, "end_quest": "WheelsOfLull.esp:005913", "ends": [10], "quest": "WheelsOfLull.esp:005912", "require_running": false, "residence_release": false, "start_stages": [10]}` |

| Entry route | Warning | Evidence |
|---|---|---|
| `WheelsOfLull.esp:18580D` to `WheelsOfLull.esp:18AB3E` (E0234) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `WheelsOfLull.esp:18AB54` to `WheelsOfLull.esp:18AB39` (E0235) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `WheelsOfLull.esp:2FB6F4` to `WheelsOfLull.esp:18AB39` (E0236) | Enter or Turn back | Pre-entry confirmation. Whistling King trigger confirms before either door locks, controls disable, the boss moves, or doOnce changes. The trigger volume can have no visible geometry. |
| `WheelsOfLull.esp:49E1B1` to `WheelsOfLull.esp:49E1A0` (E0237) | Enter or Turn back | Pre-entry confirmation. _Lull_IdiotScript confirms the selected destination in its owning script; shader-only binding. |
| `WheelsOfLull.esp:000899` to `WheelsOfLull.esp:3571F9` (E0238) | Enter or Turn back | Pre-entry confirmation. MQ06 portal dialogue TIF__0403E17F confirms before stage10 and siege setup. Shader on the moving portal or talk activator. |
| `WheelsOfLull.esp:00089A` to `WheelsOfLull.esp:3571F9` (E0239) | Enter or Turn back | Pre-entry confirmation. MQ06 portal dialogue TIF__0403E17F confirms before stage10 and siege setup. Shader on the moving portal or talk activator. |
| `WheelsOfLull.esp:0BE75C` to `WheelsOfLull.esp:048B50` (E0240) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `WheelsOfLull.esp:18AB39` to `WheelsOfLull.esp:18AB54` (E0241) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `WheelsOfLull.esp:18AB3E` to `WheelsOfLull.esp:18580D` (E0242) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `WheelsOfLull.esp:247F86` to `WheelsOfLull.esp:247F84` (E0243) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `WheelsOfLull.esp:2C3745` to `WheelsOfLull.esp:37154A` (E0244) | Enter or Turn back | Pre-entry confirmation. _lull_returnGateScript |
| `WheelsOfLull.esp:2C3747` to `WheelsOfLull.esp:37154A` (E0245) | Enter or Turn back | Pre-entry confirmation. _lull_returnGateScript |
| `WheelsOfLull.esp:2C88D7` to `WheelsOfLull.esp:2C374A` (E0246) | Enter or Turn back | Pre-entry confirmation. _lull_UpgateMainScript, _lull_UpgateMainScript confirms the selected destination in its owning script; shader-only binding. |
| `WheelsOfLull.esp:300999` to `WheelsOfLull.esp:30099E` (E0247) | Enter or Turn back | Pre-entry confirmation. _Lull_TramScript, _Lull_TramScript confirms the selected destination in its owning script; shader-only binding. |
| `WheelsOfLull.esp:30099A` to `WheelsOfLull.esp:30099E` (E0248) | Enter or Turn back | Pre-entry confirmation. _Lull_TramScript, _Lull_TramScript confirms the selected destination in its owning script; shader-only binding. |
| `WheelsOfLull.esp:352077` to `WheelsOfLull.esp:048B4F` (E0249) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `WheelsOfLull.esp:361DCF` to `WheelsOfLull.esp:37154A` (E0250) | Enter or Turn back | Pre-entry confirmation. _Lull_ReturnToSea |
| `WheelsOfLull.esp:36C34D` to `WheelsOfLull.esp:30099E` (E0251) | Enter or Turn back | Pre-entry confirmation. _Lull_TramScript, _Lull_TramScript confirms the selected destination in its owning script; shader-only binding. |
| `WheelsOfLull.esp:36C34E` to `WheelsOfLull.esp:30099E` (E0252) | Enter or Turn back | Pre-entry confirmation. _Lull_TramScript, _Lull_TramScript confirms the selected destination in its owning script; shader-only binding. |
| `WheelsOfLull.esp:5217E7` to `WheelsOfLull.esp:5217E0` (E0253) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `_Lull_ArcheronTeleportBall.OnEquipped` on `WheelsOfLull.esp:36718E` to `WheelsOfLull.esp:59186A` | Enter or Turn back | pre-entry. This MISC teleport ball has no equipment slot. Confirmation precedes effects and all objective or quest-stage changes in each eligible branch. |
| `_Lull_IdiotScript.OnEquipped` on `WheelsOfLull.esp:49E199` to `WheelsOfLull.esp:49E1A0` | Enter or Turn back | pre-entry. The lantern is MISC, not slotted equipment. Each branch confirms before adding equipment, teleporting, or changing usage globals. |
| `_Lull_IdiotScript.OnEquipped` on `WheelsOfLull.esp:49E199` to `WheelsOfLull.esp:49E19E` | Enter or Turn back | pre-entry. The lantern is MISC, not slotted equipment. Each branch confirms before adding equipment, teleporting, or changing usage globals. |
| `_Lull_IdiotScript.OnEquipped` on `WheelsOfLull.esp:49E199` to `WheelsOfLull.esp:45FE88` | Enter or Turn back | pre-entry. The lantern is MISC, not slotted equipment. Each branch confirms before adding equipment, teleporting, or changing usage globals. |
| `_lull_returnGateScript.OnActivate` on `WheelsOfLull.esp:2C3744` to `WheelsOfLull.esp:37154A` | Enter or Turn back | pre-entry. Native player activation or the reviewed owning-script precursor confirms before this entry. |
| `_Lull_ReturnToSea.OnActivate` on `WheelsOfLull.esp:3E6B41` to `WheelsOfLull.esp:37154A` | Enter or Turn back | pre-entry. Native player activation or the reviewed owning-script precursor confirms before this entry. |
| `_Lull_SQ_LullMorTeleportScript.OnEquipped` on `WheelsOfLull.esp:25D29A` to `WheelsOfLull.esp:59186A` | Enter or Turn back | pre-entry. This MISC teleport ball has no equipment slot. Its handler confirms before spawning an effect or moving the player. |
| `_Lull_SybandisScript.OnActivate` on `WheelsOfLull.esp:49E1A5` to `WheelsOfLull.esp:59186B` | Enter or Turn back | pre-entry. Native player activation or the reviewed owning-script precursor confirms before this entry. |
| `_Lull_TramScript.OnActivate` on `WheelsOfLull.esp:300998` to `WheelsOfLull.esp:30099E` | Enter or Turn back | pre-entry. The owning script confirms the branch-selected destination before MoveTo. Turn back performs no quest or trigger mutation. |
| `_Lull_TramScript.OnActivate` on `WheelsOfLull.esp:300998` to `WheelsOfLull.esp:3009D3` | Enter or Turn back | pre-entry. The owning script confirms the branch-selected destination before MoveTo. Turn back performs no quest or trigger mutation. |
| `_Lull_TramScript.OnActivate` on `WheelsOfLull.esp:36C34C` to `WheelsOfLull.esp:30099D` | Enter or Turn back | pre-entry. The owning script confirms the branch-selected destination before MoveTo. Turn back performs no quest or trigger mutation. |
| `_Lull_TramScript.OnActivate` on `WheelsOfLull.esp:36C34C` to `WheelsOfLull.esp:30099D` | Enter or Turn back | pre-entry. The owning script confirms the branch-selected destination before MoveTo. Turn back performs no quest or trigger mutation. |
| `_lull_UpgateMainScript.OnActivate` on `WheelsOfLull.esp:2C372C` to `WheelsOfLull.esp:2C374A` | Enter or Turn back | pre-entry. The owning script confirms the branch-selected destination before MoveTo. Turn back performs no quest or trigger mutation. |
| `_lull_UpgateMainScript.OnActivate` on `WheelsOfLull.esp:2C372C` to `WheelsOfLull.esp:2C373D` | Enter or Turn back | pre-entry. The owning script confirms the branch-selected destination before MoveTo. Turn back performs no quest or trigger mutation. |
| `_lull_UpgateMainScript.OnActivate` on `WheelsOfLull.esp:2C372C` to `WheelsOfLull.esp:2C3742` | Enter or Turn back | pre-entry. The owning script confirms the branch-selected destination before MoveTo. Turn back performs no quest or trigger mutation. |
| `QF__Lull_MQ06_04005912.Fragment_3` on `WheelsOfLull.esp:005912` to `WheelsOfLull.esp:3571F9` | Enter or Turn back | pre-entry. TIF__0403E17F confirms before MQ06.SetStage(10), so Turn back precedes the Thalmor marker, siege relocation, equipment changes, locks, and portal removal. |
| `TIF__04038EB8.Fragment_0` on `WheelsOfLull.esp:038EB8` to `WheelsOfLull.esp:31A016` | Enter or Turn back | pre-entry. The dialogue fragment confirms before quest stages, actor moves, camera effects, or disabled references change. |
| `TIF__0403E185.Fragment_0` on `WheelsOfLull.esp:03E185` to `WheelsOfLull.esp:375AE6` | Enter or Turn back | pre-entry. The dialogue fragment confirms before quest stages, actor moves, camera effects, or disabled references change. |
| `TIF__0429596E.Fragment_0` on `WheelsOfLull.esp:29596E` to `WheelsOfLull.esp:30099E` | Enter or Turn back | pre-entry. The dialogue fragment confirms before quest stages, actor moves, camera effects, or disabled references change. |
| `TIF__0429596F.Fragment_0` on `WheelsOfLull.esp:29596F` to `WheelsOfLull.esp:30099E` | Enter or Turn back | pre-entry. The dialogue fragment confirms before quest stages, actor moves, camera effects, or disabled references change. |

## Other pack rules

| Rule | Records |
|---|---|
| Prison cells that block ordinary respawn | `WheelsOfLull.esp:052FA4` |

A world-flag exception removes only that flag's respawn veto. Other realm, jail, and fast-travel guards still apply. An unsafe-cell rule does not create an entry warning. Initialization gates delay startup, not travel.

## Sources

[Decisions and runtime limitations in issue #228](https://github.com/jdsmith2816/eldersouls/issues/228).

</details>
