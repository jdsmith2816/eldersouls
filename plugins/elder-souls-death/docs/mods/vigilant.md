# VIGILANT

[Elder Souls - Death guide](../index.html) · [Pack field reference](../packs.md)

Pack `vigilant`. Required plugins: `Vigilant.esm`.

[Mod on Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/11849)

Enter or Turn back is a choice before travel. An acknowledgement offers Continue only before travel. An after-arrival notice offers Continue after travel and cannot cancel the journey. Warnings are remembered after actual arrival. An unrecognized scripted route into an unwarned guarded realm retains the after-arrival notice.

## Realms and entry routes

| Realm | How you enter | Warning |
|---|---|---|
| A dream realm | A door, portal, or scripted interaction | Enter or Turn back |
| A dream realm | Scripted travel | Enter or Turn back |
| A guarded interior | A door or portal | Enter or Turn back |
| Guarded interiors | A door or portal | Enter or Turn back |
| Guarded interiors | Scripted travel | Enter or Turn back |
| A guarded province | A door or portal | Enter or Turn back |
| A guarded province | A door, portal, or scripted interaction | Enter or Turn back |
| A guarded province | A forced transition | After-arrival notice |
| A guarded province | Scripted travel | Enter or Turn back |
| A dream realm | Scripted travel | Enter or Turn back |
| A dream realm | Scripted travel | Enter or Turn back |
| A detached realm | A door, portal, or scripted interaction | Enter or Turn back |
| A detached realm | Scripted travel | Enter or Turn back |
| A detached realm | A door or portal | Enter or Turn back |
| A detached realm | A door, portal, or scripted interaction | Enter or Turn back |
| A detached realm | Scripted travel | Enter or Turn back |
| A detached realm | A door or portal | Enter or Turn back |
| A detached realm | A door, portal, or scripted interaction | Enter or Turn back |
| A detached realm | Scripted travel | Enter or Turn back |
| A detached realm | Travel within an already-warned realm | Already-warned internal travel |
| A detached interior | A door or portal | Enter or Turn back |
| A detached interior | Scripted travel | Enter or Turn back |
| Memory realm 1 | A forced transition | After-arrival notice |
| Memory realm 2 | A door, portal, or scripted interaction | Enter or Turn back |
| Memory realm 2 | Scripted travel | Enter or Turn back |
| Memory realm 3 | A door, portal, or scripted interaction | Enter or Turn back |
| Memory realm 3 | Scripted travel | Enter or Turn back |
| Memory realm 4 | A door, portal, or scripted interaction | Enter or Turn back |
| Memory realm 4 | Scripted travel | Enter or Turn back |
| Memory realm 5 | A door, portal, or scripted interaction | Enter or Turn back |
| Memory realm 5 | Scripted travel | Enter or Turn back |
| Memory realm 6 | A door, portal, or scripted interaction | Enter or Turn back |
| Memory realm 6 | Scripted travel | Enter or Turn back |
| Memory realm 7 | A door, portal, or scripted interaction | Enter or Turn back |
| Memory realm 7 | Scripted travel | Enter or Turn back |
| Memory realm 8 | A door or portal | Enter or Turn back |
| Memory realm 8 | A door, portal, or scripted interaction | Enter or Turn back |
| Memory realm 8 | Scripted travel | Enter or Turn back |
| Memory realm 9 | A door, portal, or scripted interaction | Enter or Turn back |
| Memory realm 9 | Scripted travel | Enter or Turn back |
| Memory realm 10 | A door, portal, or scripted interaction | Enter or Turn back |
| Memory realm 10 | Scripted travel | Enter or Turn back |
| Memory realm 11 | A door, portal, or scripted interaction | Enter or Turn back |
| Memory realm 11 | Scripted travel | Enter or Turn back |
| Memory realm 12 | A door, portal, or scripted interaction | Enter or Turn back |
| Memory realm 12 | Scripted travel | Enter or Turn back |

Guarded deaths reload a save without changing your previous grave. Some realms are guarded only during a quest interval.

<details>
<summary>Spoilers and maintainer detail</summary>

## Integration records

[Shipped pack JSON](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/packs/vigilant.json) defines the installed rules. [Entry coverage](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/entry-coverage.md) records the reviewed routes. These inventories describe coverage, not proof that every route passed a runtime test.

### Special rules

The Grand Inquisitor memory begins after a killing hit. It retains an after-arrival Continue notice instead of a choice that would interrupt the resolved encounter. Other reviewed memory precursors confirm before their quest or travel changes.

The Coldharbour checkpoint brazier exists in the generated integration, but its placement verification flags remain false. It is disabled and cannot currently earn a checkpoint.

With bQuestReloadDeaths enabled by default, matching stage-999 quest deaths retain ordinary reload. The native rule requires the matching recent stage event and a null attacker.

### VIGILANT act II, Lamae's dream

Domain `vigilant-act2-dream`. Death reloads a save while you are in this realm. Your previous grave stays unchanged.

| Scope | Records |
|---|---|
| Worlds | `Vigilant.esm:035457` |
| Cells | `Vigilant.esm:035441` |

| Entry route | Warning | Evidence |
|---|---|---|
| `Vigilant.esm:03B67B` to `Vigilant.esm:036E5D` (E0308) | Enter or Turn back | Pre-entry confirmation. Exact Lamae dream trigger requested by DeathEntryCoverage. Owning defaultsetStageTrigSCRIPT confirms before quest stage 20, one-shot state, or disable. Trigger volumes without visible 3D cannot display a shader. |
| `QF_zzzBMMq03_01038526.Fragment_2` on `Vigilant.esm:038526` to `Vigilant.esm:036E5D` | Enter or Turn back | pre-entry. The exact Vigilant.esm:03B67B trigger confirms 036E5D before quest 038526 stage 20, one-shot state, or disable in the winning defaultsetStageTrigSCRIPT. |

### VIGILANT act II, Matron's Chamber during its scripted sequence

Domain `vigilant-act2-matron`. Death reloads a save while a listed quest or locked-door window is active. Your previous grave stays unchanged.

| Scope | Records |
|---|---|
| Locations and descendants | `Vigilant.esm:37FC01` |
| Cells | `Vigilant.esm:034E12` |

| Guard windows. Fields follow the pack reference. |
|---|
| `{"door": null, "end_quest": "Vigilant.esm:038526", "ends": [100, 220, 9999], "quest": "Vigilant.esm:038526", "require_running": false, "residence_release": false, "start_stages": [20]}` |

| Entry route | Warning | Evidence |
|---|---|---|
| `Vigilant.esm:033C55` to `Vigilant.esm:034E6B` (E0309) | Enter or Turn back | Pre-entry confirmation. XTEL; Matron Chamber doorway confirms before the stage20 Lamae capture and dream; its later landing is a return to this chamber. |

### VIGILANT act III, Bruiant estate and cursed rooms

Domain `vigilant-act3`. Death reloads a save while a listed quest or locked-door window is active. Your previous grave stays unchanged.

| Scope | Records |
|---|---|
| Worlds | `Vigilant.esm:047CFA`, `Vigilant.esm:0619A2` |
| Locations and descendants | `Vigilant.esm:047CFC`, `Vigilant.esm:04A8BB` |

| Guard windows. Fields follow the pack reference. |
|---|
| `{"door": null, "end_quest": "Vigilant.esm:065932", "ends": [100, 200, 999, 9999], "quest": "Vigilant.esm:065932", "require_running": false, "residence_release": true, "start_stages": [30]}` |

| Entry route | Warning | Evidence |
|---|---|---|
| `Vigilant.esm:049730` to `Vigilant.esm:048B7C` (E0310) | Enter or Turn back | Pre-entry confirmation. XTEL; Estate exterior XTEL; interior trigger 066A20 sets stage 30 and disables Mansion01IntDoor 04C5C2 |
| `CODispelActivatorScript.OnActivate` on `Vigilant.esm:05823A` to `Vigilant.esm:05823F` | Enter or Turn back | pre-entry. Native player activation or the reviewed owning-script precursor confirms before this entry. |
| `CODispelActivatorScript.OnActivate` on `Vigilant.esm:05BBF4` to `Vigilant.esm:05BBF5` | Enter or Turn back | pre-entry. Native player activation or the reviewed owning-script precursor confirms before this entry. |
| `CODispelActivatorScript.OnActivate` on `Vigilant.esm:05DBC2` to `Vigilant.esm:05DBC3` | Enter or Turn back | pre-entry. Native player activation or the reviewed owning-script precursor confirms before this entry. |
| `CODispelActivatorScript.OnActivate` on `Vigilant.esm:06078E` to `Vigilant.esm:0601F0` | Enter or Turn back | pre-entry. Native player activation or the reviewed owning-script precursor confirms before this entry. |
| `CODispelActivatorScript.OnActivate` on `Vigilant.esm:06486D` to `Vigilant.esm:06486E` | Enter or Turn back | pre-entry. Native player activation or the reviewed owning-script precursor confirms before this entry. |

### VIGILANT act IV, Coldharbour and its detached end realms

Domain `vigilant-coldharbour`. Death reloads a save while you are in this realm. Your previous grave stays unchanged.

| Scope | Records |
|---|---|
| Worlds | `Vigilant.esm:06D275` |
| Locations and descendants | `Vigilant.esm:06D7EA` |
| Cells | `Vigilant.esm:04C45B`, `Vigilant.esm:064F28`, `Vigilant.esm:07FB11`, `Vigilant.esm:083681`, `Vigilant.esm:088A8D`, `Vigilant.esm:0AE0E4`, `Vigilant.esm:0AFB4B`, `Vigilant.esm:0AFB8D`, `Vigilant.esm:0B018E`, `Vigilant.esm:0B01E1`, `Vigilant.esm:0B07D1`, `Vigilant.esm:0B0EF5`, `Vigilant.esm:0B0F6B`, `Vigilant.esm:0B1581`, `Vigilant.esm:0B15BC`, `Vigilant.esm:0B1BDB`, `Vigilant.esm:0B54AA`, `Vigilant.esm:0B5BBE`, `Vigilant.esm:0B6206`, `Vigilant.esm:0B62DD`, `Vigilant.esm:0B630B`, `Vigilant.esm:0B6933`, `Vigilant.esm:0B704A`, `Vigilant.esm:0B76F6`, `Vigilant.esm:0BD759`, `Vigilant.esm:0C09BA`, `Vigilant.esm:0C13C0`, `Vigilant.esm:0C1FE9`, `Vigilant.esm:0C2BA1`, `Vigilant.esm:0C2D85`, `Vigilant.esm:0C3764`, `Vigilant.esm:0C3A57`, `Vigilant.esm:0C485F`, `Vigilant.esm:0C62F3`, `Vigilant.esm:0C8FCF`, `Vigilant.esm:0C98F8`, `Vigilant.esm:0CB07C`, `Vigilant.esm:0CF815`, `Vigilant.esm:0D6B49`, `Vigilant.esm:0D8C1F`, `Vigilant.esm:0DD006`, `Vigilant.esm:0DD01F`, `Vigilant.esm:0DD5ED`, `Vigilant.esm:0E0889`, `Vigilant.esm:0E2693`, `Vigilant.esm:0E63D8`, `Vigilant.esm:0E75A0`, `Vigilant.esm:0E9062`, `Vigilant.esm:0EB072`, `Vigilant.esm:0EDDF6`, `Vigilant.esm:0EE812`, `Vigilant.esm:0F024E`, `Vigilant.esm:0F4D2F`, `Vigilant.esm:0F86C4`, `Vigilant.esm:0F9C21`, `Vigilant.esm:101AA1`, `Vigilant.esm:1038CB`, `Vigilant.esm:109458`, `Vigilant.esm:10CDFD`, `Vigilant.esm:10EBFD`, `Vigilant.esm:1114AF`, `Vigilant.esm:1157FC`, `Vigilant.esm:11821A`, `Vigilant.esm:119953`, `Vigilant.esm:11B381`, `Vigilant.esm:11BC4B`, `Vigilant.esm:11C93B`, `Vigilant.esm:11E11F`, `Vigilant.esm:11E8D4`, `Vigilant.esm:120DA9`, `Vigilant.esm:121AA2`, `Vigilant.esm:123F84`, `Vigilant.esm:125336`, `Vigilant.esm:125B35`, `Vigilant.esm:1353E4`, `Vigilant.esm:136194`, `Vigilant.esm:140815`, `Vigilant.esm:143B78`, `Vigilant.esm:145672`, `Vigilant.esm:1E3F63`, `Vigilant.esm:21AEA7`, `Vigilant.esm:21AFA1`, `Vigilant.esm:224E78`, `Vigilant.esm:239B51`, `Vigilant.esm:253895`, `Vigilant.esm:259C5B`, `Vigilant.esm:273443`, `Vigilant.esm:295515`, `Vigilant.esm:297C76` |

| Entry route | Warning | Evidence |
|---|---|---|
| `Vigilant.esm:0B2BD6` to `Vigilant.esm:093F35` (E0311) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `Vigilant.esm:13C072` to `Vigilant.esm:13C06F` (E0312) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `Vigilant.esm:1435CB` to `Vigilant.esm:08F2F3` (E0313) | Enter or Turn back | Pre-entry confirmation. CHImapaledMolagBalScript activation sets Vigilant.esm:08F2F4 stage 10 before QF_zzzCHMQ02_0208F2F4.Fragment_0 |
| `Vigilant.esm:32622D` to `Vigilant.esm:081E4C` (E0314) | Enter or Turn back | Pre-entry confirmation. defaultsetStageActSCRIPT sets COSubQ01 stage50, whose fragment starts Coldharbour before changing rescue/curse state. |
| `Vigilant.esm:365229` to `Vigilant.esm:081E4C` (E0315) | Enter or Turn back | Pre-entry confirmation. AoMEp04StartPaintingScript owning-script confirmation precedes StartEp4 side effects. |
| `Vigilant.esm:36522E` to `Vigilant.esm:36522F` (E0316) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `Vigilant.esm:442D8C` to `Vigilant.esm:081E4C` (E0317) | Enter or Turn back | Pre-entry confirmation. Exact owl-dream walk-in choice requested by DeathEntryCoverage. Confirm before stage 40 starts Coldharbour quest stage 0; preserve trigger state on Turn back. |
| `Vigilant.esm:4454B8` to `Vigilant.esm:081E4C` (E0318) | Enter or Turn back | Pre-entry confirmation. Exact owl-dream walk-in choice requested by DeathEntryCoverage. Confirm before stage 40 starts Coldharbour quest stage 0; preserve trigger state on Turn back. |
| `Vigilant.esm:4D039F` to `Vigilant.esm:081E4C` (E0319) | Enter or Turn back | Pre-entry confirmation. Exact final walk-in choice requested by DeathEntryCoverage. Confirm before stage 70 starts Coldharbour quest stage 0; preserve trigger state on Turn back. |
| `Vigilant.esm:106679` to `Vigilant.esm:13712A` (E0324) | Enter or Turn back | Pre-entry confirmation. CHHasaamaCorpseScript activation sets Vigilant.esm:13712B stage 10 before QF_zzzCHMemoryQuest02_0213712B.Fragment_0 |
| `Vigilant.esm:0E6A49` to `Vigilant.esm:137E61` (E0325) | Enter or Turn back | Pre-entry confirmation. Enola skull is created in Knight alias 6 (unique actor 0E6A48, placed 0E6A49); alias 7 defaultSetStageOnPlayerAcquire starts memory stage 10. Confirm before opening the corpse. |
| `Vigilant.esm:0CAAAD` to `Vigilant.esm:13FC5D` (E0326) | Enter or Turn back | Pre-entry confirmation. CHJohanTombScript activation sets Vigilant.esm:140225 stage 10 before QF_zzzCHMemoryQuest04_02140225.Fragment_0 |
| `Vigilant.esm:05AE06` to `Vigilant.esm:05ADFE` (E0327) | Enter or Turn back | Pre-entry confirmation. CHHasaamaCorpseScript activation sets Vigilant.esm:05AE03 stage 10 before QF_zzzCHMemoryQuest05_0205AE03.Fragment_2 |
| `Vigilant.esm:06B546` to `Vigilant.esm:06B549` (E0328) | Enter or Turn back | Pre-entry confirmation. CHHasaamaCorpseScript activation sets Vigilant.esm:06A23B stage 10 before QF_zzzCHMemoryQuest06_0206A23B.Fragment_0 |
| `Vigilant.esm:2A5332` to `Vigilant.esm:292EAB` (E0333) | Enter or Turn back | Pre-entry confirmation. CHPelinalMemoryTriggerScript confirms before quest start, stage change, and trigger disable. Trigger volumes may have no visible geometry. |
| `Vigilant.esm:2B9BB1` to `Vigilant.esm:2B8836` (E0334) | Enter or Turn back | Pre-entry confirmation. CHMorihausMemoryTriggerScript confirms before quest start, stage change, and trigger disable. Trigger volumes may have no visible geometry. |
| `Vigilant.esm:2BC399` to `Vigilant.esm:2BC385` (E0335) | Enter or Turn back | Pre-entry confirmation. CHPelinalMemoryTriggerScript confirms before quest start, stage change, and trigger disable. Trigger volumes may have no visible geometry. |
| `QF_zzzCHMemoryQuest01_0212C4F4.Fragment_0` on `Vigilant.esm:12C4F4` to `Vigilant.esm:12BF4C` | After-arrival notice | forced-on-entry. The Inquisitor/Mara alias OnDeath sets memory stage10. The killing hit has already happened, so no cancellable travel choice remains. Pausing the quest fragment would leave the resolved combat encounter half-executed. |
| `QF_zzzCHMemoryQuest02_0213712B.Fragment_0` on `Vigilant.esm:13712B` to `Vigilant.esm:13712A` | Enter or Turn back | pre-entry. Native activation confirmation on Vigilant.esm:106678 precedes the quest stage and its teleport. |
| `QF_zzzCHMemoryQuest03_0213965A.Fragment_0` on `Vigilant.esm:13965A` to `Vigilant.esm:137E61` | Enter or Turn back | pre-entry. Native confirmation before opening the Knight corpse precedes acquisition of the created Enola skull and stage 10. |
| `QF_zzzCHMemoryQuest04_02140225.Fragment_0` on `Vigilant.esm:140225` to `Vigilant.esm:13FC5D` | Enter or Turn back | pre-entry. Native activation confirmation on Vigilant.esm:0CAA73 precedes the quest stage and its teleport. |
| `QF_zzzCHMemoryQuest05_0205AE03.Fragment_2` on `Vigilant.esm:05AE03` to `Vigilant.esm:05ADFE` | Enter or Turn back | pre-entry. Native activation confirmation on Vigilant.esm:05AE05 precedes the quest stage and its teleport. |
| `QF_zzzCHMemoryQuest06_0206A23B.Fragment_0` on `Vigilant.esm:06A23B` to `Vigilant.esm:06B549` | Enter or Turn back | pre-entry. Native activation confirmation on Vigilant.esm:06B546 precedes the quest stage and its teleport. |
| `QF_zzzCHMemoryQuest10_022A532E.Fragment_6` on `Vigilant.esm:2A532E` to `Vigilant.esm:292EAB` | Enter or Turn back | pre-entry. The owning memory trigger confirms after the original Yes choice but before starting or advancing its quest or disabling itself. |
| `QF_zzzCHMemoryQuest11_022B9BAB.Fragment_0` on `Vigilant.esm:2B9BAB` to `Vigilant.esm:2B8836` | Enter or Turn back | pre-entry. The owning memory trigger confirms after the original Yes choice but before starting or advancing its quest or disabling itself. |
| `QF_zzzCHMemoryQuest12_022BC395.Fragment_2` on `Vigilant.esm:2BC395` to `Vigilant.esm:2BC385` | Enter or Turn back | pre-entry. The owning memory trigger confirms after the original Yes choice but before starting or advancing its quest or disabling itself. |
| `QF_zzzCHMQ00_0212F24E.Fragment_0` on `Vigilant.esm:12F24E` to `Vigilant.esm:081E4C` | Enter or Turn back | pre-entry. The defaultsetStageTrigSCRIPT override confirms before the player walks into any of the three quest-start triggers. Vigilant.esm:4D039F sets quest 4D0376 stage 70; 442D8C sets quest 4419E5 stage 40; 4454B8 sets quest 444115 stage 40. Each owning stage fragment starts CH quest 12F24E stage 0 after acceptance. |
| `QF_zzzCHMQ02_0208F2F4.Fragment_0` on `Vigilant.esm:08F2F4` to `Vigilant.esm:08F2F3` | Enter or Turn back | pre-entry. Native activation confirmation on Vigilant.esm:1435CA precedes the quest stage and its teleport. |

### VIGILANT act I/III owl and good-ending dream hole

Domain `vigilant-dream-hole`. Death reloads a save while you are in this realm. Your previous grave stays unchanged.

| Scope | Records |
|---|---|
| Locations and descendants | `Vigilant.esm:4419CF` |
| Cells | `Vigilant.esm:4419CE` |

| Entry route | Warning | Evidence |
|---|---|---|
| `QF_zzzAoMMqGoodEnd_024D0376.Fragment_16` on `Vigilant.esm:4D0376` to `Vigilant.esm:4419E0` | Enter or Turn back | pre-entry. All five stage10 player dialogue choices confirm this dream before the later forced bad-ending capture. No half-executed bleedout handler is cancelled. |
| `QF_zzzAoMqOwl_024419E5.Fragment_7` on `Vigilant.esm:4419E5` to `Vigilant.esm:4419E0` | Enter or Turn back | pre-entry. The preceding player dialogue confirms before its stage changes. The later death or dagger-hit transport cannot be cancelled safely. |
| `QF_zzzCOqOwl_02444115.Fragment_6` on `Vigilant.esm:444115` to `Vigilant.esm:4419E0` | Enter or Turn back | pre-entry. The preceding player dialogue confirms before its stage changes. The later death or dagger-hit transport cannot be cancelled safely. |

### VIGILANT act I, Jo'vanni's dream

Domain `vigilant-jovanni-dream`. Death reloads a save while you are in this realm. Your previous grave stays unchanged.

| Scope | Records |
|---|---|
| Locations and descendants | `Vigilant.esm:37FBBC` |
| Cells | `Vigilant.esm:00185C` |

| Entry route | Warning | Evidence |
|---|---|---|
| `QF_zzAoMMq06_01009E68.Fragment_25` on `Vigilant.esm:009E68` to `Vigilant.esm:00A3CC` | Enter or Turn back | pre-entry. The preceding player dialogue confirms before its stage changes. The later death or dagger-hit transport cannot be cancelled safely. |

### zCHWasteland

Domain `vigilant-segment-06c8a8`. Death reloads a save while you are in this realm. Your previous grave stays unchanged.

| Scope | Records |
|---|---|
| Worlds | `Vigilant.esm:06C8A8` |
| Locations and descendants | `Vigilant.esm:06C8A9` |

| Entry route | Warning | Evidence |
|---|---|---|
| `Vigilant.esm:06F53A` to `Vigilant.esm:06CA17` (E0329) | Enter or Turn back | Pre-entry confirmation. CHHasaamaCorpseScript activation sets Vigilant.esm:06F53C stage 10 before QF_zzzCHMemoryQuest07_0206F53C.Fragment_0 |
| `QF_zzzCHMemoryQuest07_0206F53C.Fragment_0` on `Vigilant.esm:06F53C` to `Vigilant.esm:06CA17` | Enter or Turn back | pre-entry. Native activation confirmation on Vigilant.esm:06F53A precedes the quest stage and its teleport. |

### zCHTrueEndWorld

Domain `vigilant-segment-078779`. Death reloads a save while you are in this realm. Your previous grave stays unchanged.

| Scope | Records |
|---|---|
| Worlds | `Vigilant.esm:078779` |
| Locations and descendants | `Vigilant.esm:07877A` |

| Entry route | Warning | Evidence |
|---|---|---|
| `Vigilant.esm:08220D` to `Vigilant.esm:07FA2D` (E0330) | Enter or Turn back | Pre-entry confirmation. CHHasaamaCorpseScript activation sets Vigilant.esm:080E91 stage 10 before QF_zzzCHMemoryQuest08_02080E91.Fragment_0 |
| `Vigilant.esm:366594` to `Vigilant.esm:366596` (E0331) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `QF_zzzCHMemoryQuest08_02080E91.Fragment_0` on `Vigilant.esm:080E91` to `Vigilant.esm:07FA2D` | Enter or Turn back | pre-entry. Native activation confirmation on Vigilant.esm:08220D precedes the quest stage and its teleport. |

### zCHColosseumWorld

Domain `vigilant-segment-0b2aee`. Death reloads a save while you are in this realm. Your previous grave stays unchanged.

| Scope | Records |
|---|---|
| Worlds | `Vigilant.esm:0B2AEE` |

| Entry route | Warning | Evidence |
|---|---|---|
| `Vigilant.esm:093F35` to `Vigilant.esm:0B2BD6` (E0320) | Enter or Turn back | Pre-entry confirmation. XTEL |

### zCHOldForestWorld

Domain `vigilant-segment-2c5db1`. Death reloads a save while you are in this realm. Your previous grave stays unchanged.

| Scope | Records |
|---|---|
| Worlds | `Vigilant.esm:2C5DB1` |
| Locations and descendants | `Vigilant.esm:2C6035` |

| Entry route | Warning | Evidence |
|---|---|---|
| `Vigilant.esm:2CC218` to `Vigilant.esm:2C9AF5` (E0332) | Enter or Turn back | Pre-entry confirmation. CHHasaamaCorpseScript starts memory09 stage10; its Bard scene reaches stage20 and moves the player to StartMarker. Confirm before starting that scene. |
| `QF_zzzCHMemoryQuest09_022CAE30.Fragment_5` on `Vigilant.esm:2CAE30` to `Vigilant.esm:2C9AF5` | Enter or Turn back | pre-entry. Native activation confirmation on corpse2C9AE8 precedes memory09 stage10 and its Bard scene; the stage20 move is already accepted. |

### zCHWhaleGraceyardWorld

Domain `vigilant-segment-2da92a`. Death reloads a save while you are in this realm. Your previous grave stays unchanged.

| Scope | Records |
|---|---|
| Worlds | `Vigilant.esm:2DA92A` |
| Locations and descendants | `Vigilant.esm:2DA92B` |

| Entry route | Warning | Evidence |
|---|---|---|
| `QF_zzzCHMemoryQuest09_022CAE30.Fragment_25` on `Vigilant.esm:2CAE30` to `Vigilant.esm:2DD383` | Already-warned internal travel | internal. This is a later memory repositioning or return to Coldharbour. Its owning memory first-entry interaction and the original Coldharbour entry already supply their domain warnings. |
| `QF_zzzCHMemoryQuest09_022CAE30.Fragment_17` on `Vigilant.esm:2CAE30` to `Vigilant.esm:2DAB55` | Already-warned internal travel | internal. This is a later memory repositioning or return to Coldharbour. Its owning memory first-entry interaction and the original Coldharbour entry already supply their domain warnings. |

### Unclassified detached Coldharbour cell

Domain `vigilant-unclassified-segment`. Death reloads a save while you are in this realm. Your previous grave stays unchanged.

| Scope | Records |
|---|---|
| Cells | `Vigilant.esm:025091` |

| Entry route | Warning | Evidence |
|---|---|---|
| `Vigilant.esm:025053` to `Vigilant.esm:0255F4` (E0321) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `Vigilant.esm:025055` to `Vigilant.esm:026806` (E0322) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `Vigilant.esm:13C06F` to `Vigilant.esm:13C072` (E0323) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `QF_zzzCOSubQ01_02324E7E.Fragment_0` on `Vigilant.esm:324E7E` to `Vigilant.esm:324E7F` | Enter or Turn back | pre-entry. The martyr-branch dialogue CO_TIF__01066A38 confirms before stage80 enables the martyr trigger, fire, horn removal, or the forced NewLife move. |

### zzzCHMemoryQuest01 The Grand Inquisitor

Domain `zzzchmemoryquest01`. Death reloads a save while you are in this realm. Your previous grave stays unchanged.

| Scope | Records |
|---|---|
| Cells | `Vigilant.esm:12BE8C` |

| Entry route | Warning | Evidence |
|---|---|---|
| `QF_zzzCHMemoryQuest01_0212C4F4.Fragment_0` on `Vigilant.esm:12C4F4` to `Vigilant.esm:12BF4C` | After-arrival notice | forced-on-entry. The Inquisitor/Mara alias OnDeath sets memory stage10. The killing hit has already happened, so no cancellable travel choice remains. Pausing the quest fragment would leave the resolved combat encounter half-executed. |

### zzzCHMemoryQuest02 The Mad King

Domain `zzzchmemoryquest02`. Death reloads a save while you are in this realm. Your previous grave stays unchanged.

| Scope | Records |
|---|---|
| Cells | `Vigilant.esm:136F82` |

| Entry route | Warning | Evidence |
|---|---|---|
| `Vigilant.esm:106679` to `Vigilant.esm:13712A` (E0324) | Enter or Turn back | Pre-entry confirmation. CHHasaamaCorpseScript activation sets Vigilant.esm:13712B stage 10 before QF_zzzCHMemoryQuest02_0213712B.Fragment_0 |
| `QF_zzzCHMemoryQuest02_0213712B.Fragment_0` on `Vigilant.esm:13712B` to `Vigilant.esm:13712A` | Enter or Turn back | pre-entry. Native activation confirmation on Vigilant.esm:106678 precedes the quest stage and its teleport. |

### zzzCHMemoryQuest03 The Knight of Hounds

Domain `zzzchmemoryquest03`. Death reloads a save while you are in this realm. Your previous grave stays unchanged.

| Scope | Records |
|---|---|
| Cells | `Vigilant.esm:137C97`, `Vigilant.esm:138F9A` |

| Entry route | Warning | Evidence |
|---|---|---|
| `Vigilant.esm:0E6A49` to `Vigilant.esm:137E61` (E0325) | Enter or Turn back | Pre-entry confirmation. Enola skull is created in Knight alias 6 (unique actor 0E6A48, placed 0E6A49); alias 7 defaultSetStageOnPlayerAcquire starts memory stage 10. Confirm before opening the corpse. |
| `QF_zzzCHMemoryQuest03_0213965A.Fragment_0` on `Vigilant.esm:13965A` to `Vigilant.esm:137E61` | Enter or Turn back | pre-entry. Native confirmation before opening the Knight corpse precedes acquisition of the created Enola skull and stage 10. |

### zzzCHMemoryQuest04 Johan the Fool

Domain `zzzchmemoryquest04`. Death reloads a save while you are in this realm. Your previous grave stays unchanged.

| Scope | Records |
|---|---|
| Cells | `Vigilant.esm:13F449` |

| Entry route | Warning | Evidence |
|---|---|---|
| `Vigilant.esm:0CAAAD` to `Vigilant.esm:13FC5D` (E0326) | Enter or Turn back | Pre-entry confirmation. CHJohanTombScript activation sets Vigilant.esm:140225 stage 10 before QF_zzzCHMemoryQuest04_02140225.Fragment_0 |
| `QF_zzzCHMemoryQuest04_02140225.Fragment_0` on `Vigilant.esm:140225` to `Vigilant.esm:13FC5D` | Enter or Turn back | pre-entry. Native activation confirmation on Vigilant.esm:0CAA73 precedes the quest stage and its teleport. |

### zzzCHMemoryQuest05 Ada Bal

Domain `zzzchmemoryquest05`. Death reloads a save while you are in this realm. Your previous grave stays unchanged.

| Scope | Records |
|---|---|
| Cells | `Vigilant.esm:05426A` |

| Entry route | Warning | Evidence |
|---|---|---|
| `Vigilant.esm:05AE06` to `Vigilant.esm:05ADFE` (E0327) | Enter or Turn back | Pre-entry confirmation. CHHasaamaCorpseScript activation sets Vigilant.esm:05AE03 stage 10 before QF_zzzCHMemoryQuest05_0205AE03.Fragment_2 |
| `QF_zzzCHMemoryQuest05_0205AE03.Fragment_2` on `Vigilant.esm:05AE03` to `Vigilant.esm:05ADFE` | Enter or Turn back | pre-entry. Native activation confirmation on Vigilant.esm:05AE05 precedes the quest stage and its teleport. |

### zzzCHMemoryQuest06 Remains of the Miracle

Domain `zzzchmemoryquest06`. Death reloads a save while you are in this realm. Your previous grave stays unchanged.

| Scope | Records |
|---|---|
| Cells | `Vigilant.esm:06A202` |

| Entry route | Warning | Evidence |
|---|---|---|
| `Vigilant.esm:06B546` to `Vigilant.esm:06B549` (E0328) | Enter or Turn back | Pre-entry confirmation. CHHasaamaCorpseScript activation sets Vigilant.esm:06A23B stage 10 before QF_zzzCHMemoryQuest06_0206A23B.Fragment_0 |
| `QF_zzzCHMemoryQuest06_0206A23B.Fragment_0` on `Vigilant.esm:06A23B` to `Vigilant.esm:06B549` | Enter or Turn back | pre-entry. Native activation confirmation on Vigilant.esm:06B546 precedes the quest stage and its teleport. |

### zzzCHMemoryQuest07 Temptation of Marukh

Domain `zzzchmemoryquest07`. Death reloads a save while you are in this realm. Your previous grave stays unchanged.

| Scope | Records |
|---|---|
| Worlds | `Vigilant.esm:06C8A8` |

| Entry route | Warning | Evidence |
|---|---|---|
| `Vigilant.esm:06F53A` to `Vigilant.esm:06CA17` (E0329) | Enter or Turn back | Pre-entry confirmation. CHHasaamaCorpseScript activation sets Vigilant.esm:06F53C stage 10 before QF_zzzCHMemoryQuest07_0206F53C.Fragment_0 |
| `QF_zzzCHMemoryQuest07_0206F53C.Fragment_0` on `Vigilant.esm:06F53C` to `Vigilant.esm:06CA17` | Enter or Turn back | pre-entry. Native activation confirmation on Vigilant.esm:06F53A precedes the quest stage and its teleport. |

### zzzCHMemoryQuest08 The Nameless Bard

Domain `zzzchmemoryquest08`. Death reloads a save while you are in this realm. Your previous grave stays unchanged.

| Scope | Records |
|---|---|
| Worlds | `Vigilant.esm:078779` |

| Entry route | Warning | Evidence |
|---|---|---|
| `Vigilant.esm:08220D` to `Vigilant.esm:07FA2D` (E0330) | Enter or Turn back | Pre-entry confirmation. CHHasaamaCorpseScript activation sets Vigilant.esm:080E91 stage 10 before QF_zzzCHMemoryQuest08_02080E91.Fragment_0 |
| `Vigilant.esm:366594` to `Vigilant.esm:366596` (E0331) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `QF_zzzCHMemoryQuest08_02080E91.Fragment_0` on `Vigilant.esm:080E91` to `Vigilant.esm:07FA2D` | Enter or Turn back | pre-entry. Native activation confirmation on Vigilant.esm:08220D precedes the quest stage and its teleport. |

### zzzCHMemoryQuest09 Beyond the Madness

Domain `zzzchmemoryquest09`. Death reloads a save while you are in this realm. Your previous grave stays unchanged.

| Scope | Records |
|---|---|
| Worlds | `Vigilant.esm:2C5DB1`, `Vigilant.esm:2DA92A` |

| Entry route | Warning | Evidence |
|---|---|---|
| `Vigilant.esm:2CC218` to `Vigilant.esm:2C9AF5` (E0332) | Enter or Turn back | Pre-entry confirmation. CHHasaamaCorpseScript starts memory09 stage10; its Bard scene reaches stage20 and moves the player to StartMarker. Confirm before starting that scene. |
| `QF_zzzCHMemoryQuest09_022CAE30.Fragment_5` on `Vigilant.esm:2CAE30` to `Vigilant.esm:2C9AF5` | Enter or Turn back | pre-entry. Native activation confirmation on corpse2C9AE8 precedes memory09 stage10 and its Bard scene; the stage20 move is already accepted. |

### zzzCHMemoryQuest10 Pelinal the Bloody

Domain `zzzchmemoryquest10`. Death reloads a save while you are in this realm. Your previous grave stays unchanged.

| Scope | Records |
|---|---|
| Cells | `Vigilant.esm:28A47A` |

| Entry route | Warning | Evidence |
|---|---|---|
| `Vigilant.esm:2A5332` to `Vigilant.esm:292EAB` (E0333) | Enter or Turn back | Pre-entry confirmation. CHPelinalMemoryTriggerScript confirms before quest start, stage change, and trigger disable. Trigger volumes may have no visible geometry. |
| `QF_zzzCHMemoryQuest10_022A532E.Fragment_6` on `Vigilant.esm:2A532E` to `Vigilant.esm:292EAB` | Enter or Turn back | pre-entry. The owning memory trigger confirms after the original Yes choice but before starting or advancing its quest or disabling itself. |

### zzzCHMemoryQuest11 After the Storm

Domain `zzzchmemoryquest11`. Death reloads a save while you are in this realm. Your previous grave stays unchanged.

| Scope | Records |
|---|---|
| Cells | `Vigilant.esm:2B8757` |

| Entry route | Warning | Evidence |
|---|---|---|
| `Vigilant.esm:2B9BB1` to `Vigilant.esm:2B8836` (E0334) | Enter or Turn back | Pre-entry confirmation. CHMorihausMemoryTriggerScript confirms before quest start, stage change, and trigger disable. Trigger volumes may have no visible geometry. |
| `QF_zzzCHMemoryQuest11_022B9BAB.Fragment_0` on `Vigilant.esm:2B9BAB` to `Vigilant.esm:2B8836` | Enter or Turn back | pre-entry. The owning memory trigger confirms after the original Yes choice but before starting or advancing its quest or disabling itself. |

### zzzCHMemoryQuest12 The Last Night

Domain `zzzchmemoryquest12`. Death reloads a save while you are in this realm. Your previous grave stays unchanged.

| Scope | Records |
|---|---|
| Cells | `Vigilant.esm:2BC266` |

| Entry route | Warning | Evidence |
|---|---|---|
| `Vigilant.esm:2BC399` to `Vigilant.esm:2BC385` (E0335) | Enter or Turn back | Pre-entry confirmation. CHPelinalMemoryTriggerScript confirms before quest start, stage change, and trigger disable. Trigger volumes may have no visible geometry. |
| `QF_zzzCHMemoryQuest12_022BC395.Fragment_2` on `Vigilant.esm:2BC395` to `Vigilant.esm:2BC385` | Enter or Turn back | pre-entry. The owning memory trigger confirms after the original Yes choice but before starting or advancing its quest or disabling itself. |

## Other pack rules

| Rule | Records |
|---|---|
| Prison cells that block ordinary respawn | `Vigilant.esm:02F172`, `Vigilant.esm:0F4D2F`, `Vigilant.esm:0F86C4`, `Vigilant.esm:0F9C21`, `Vigilant.esm:12BE8C`, `Vigilant.esm:4E7F2E` |
| Worlds exempt from the no-fast-travel-flag guard | `Vigilant.esm:166857` |

A world-flag exception removes only that flag's respawn veto. Other realm, jail, and fast-travel guards still apply. An unsafe-cell rule does not create an entry warning. Initialization gates delay startup, not travel.

## Sources

[tools/recreate/death/realm_policy.json](https://github.com/jdsmith2816/eldersouls/blob/main/tools/recreate/death/realm_policy.json)

[plugins/elder-souls-death/src/main.cpp](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/src/main.cpp)

[Decisions and runtime limitations in issue #228](https://github.com/jdsmith2816/eldersouls/issues/228).

</details>
