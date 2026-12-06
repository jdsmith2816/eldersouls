# Faction - Pit Fighter and Travels

[Elder Souls - Death guide](../index.html) · [Pack field reference](../packs.md)

Pack `pit-fighter`. Required plugins: `quest_pitfighter.esp`.

[Mod on Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/22513)

Enter or Turn back is a choice before travel. An acknowledgement offers Continue only before travel. An after-arrival notice offers Continue after travel and cannot cancel the journey. Warnings are remembered after actual arrival. An unrecognized scripted route into an unwarned guarded realm retains the after-arrival notice.

## Realms and entry routes

| Realm | How you enter | Warning |
|---|---|---|
| Tournament arenas | A door, portal, or scripted interaction | Enter or Turn back |
| Tournament arenas | Scripted travel | Enter or Turn back |

Guarded deaths reload a save without changing your previous grave. Some realms are guarded only during a quest interval.

<details>
<summary>Spoilers and maintainer detail</summary>

## Integration records

[Shipped pack JSON](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/packs/pit-fighter.json) defines the installed rules. [Entry coverage](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/entry-coverage.md) records the reviewed routes. These inventories describe coverage, not proof that every route passed a runtime test.

Optional plugins recorded by the pack: `quest_pitfighter_dlc01.esp`.

### Pit Fighter and Travels arenas

Domain `pit-fighter-arenas`. Death reloads a save while you are in this realm. Your previous grave stays unchanged.

| Scope | Records |
|---|---|
| Worlds | `quest_pitfighter.esp:001426`, `quest_pitfighter.esp:002D16`, `quest_pitfighter.esp:00F20D`, `quest_pitfighter.esp:014CA9`, `quest_pitfighter_dlc01.esp:00D1B8`, `quest_pitfighter_dlc01.esp:00FB2D`, `quest_pitfighter_dlc01.esp:050D5A` |
| Cells | `quest_pitfighter.esp:00130A`, `quest_pitfighter.esp:00147B`, `quest_pitfighter.esp:00278C`, `quest_pitfighter.esp:002D7F`, `quest_pitfighter.esp:0057CE`, `quest_pitfighter.esp:0068E4`, `quest_pitfighter.esp:0069B3`, `quest_pitfighter.esp:007BE5`, `quest_pitfighter.esp:00F20E`, `quest_pitfighter.esp:00F300`, `quest_pitfighter_dlc01.esp:002FB0`, `quest_pitfighter_dlc01.esp:00D1B9`, `quest_pitfighter_dlc01.esp:00FB2E`, `quest_pitfighter_dlc01.esp:014BC5`, `quest_pitfighter_dlc01.esp:028B28`, `quest_pitfighter_dlc01.esp:030531`, `quest_pitfighter_dlc01.esp:050D5C`, `quest_pitfighter_dlc01.esp:055F8A` |

| Entry route | Warning | Evidence |
|---|---|---|
| `quest_pitfighter.esp:0088BA` to `quest_pitfighter.esp:001519` (E0255) | Enter or Turn back | Pre-entry confirmation. Gerich, base 007005 with voice 00945D, supplies the five base-game arena travel topics. Each topic confirms before starting its arena quest. The shared domain representative is used only for warning policy, never travel. |
| `quest_pitfighter.esp:0197A0` to `quest_pitfighter.esp:001519` (E0256) | Enter or Turn back | Pre-entry confirmation. Windhelm Doorman, base 018CA5 with voice 018CA6, supplies wager topics 019229/01922B/01922D. Confirm before the wager global, spectator quest startup, or gold debit. |
| `tos_ArenaQuestScript.TravelToArena` on `quest_pitfighter.esp:00E6B4` to `None` | Enter or Turn back | pre-entry. Every installed caller that starts these quests confirms before Quest.Start: five base travel topics and the base champion topic TIF__02010418. The stage-zero fragment and TravelToArena run only after acceptance. |
| `tos_ArenaQuestScript.TravelToArena` on `quest_pitfighter.esp:00E12D` to `None` | Enter or Turn back | pre-entry. Every installed caller that starts these quests confirms before Quest.Start: five base travel topics and the base champion topic TIF__02010418. The stage-zero fragment and TravelToArena run only after acceptance. |
| `tos_ArenaQuestScript.TravelToArena` on `quest_pitfighter.esp:0114CF` to `None` | Enter or Turn back | pre-entry. Every installed caller that starts these quests confirms before Quest.Start: five base travel topics and the base champion topic TIF__02010418. The stage-zero fragment and TravelToArena run only after acceptance. |
| `tos_ArenaQuestScript.TravelToArena` on `quest_pitfighter.esp:00945C` to `None` | Enter or Turn back | pre-entry. Every installed caller that starts these quests confirms before Quest.Start: five base travel topics and the base champion topic TIF__02010418. The stage-zero fragment and TravelToArena run only after acceptance. |
| `tos_ArenaQuestScript.TravelToArena` on `quest_pitfighter.esp:00E6AD` to `None` | Enter or Turn back | pre-entry. Every installed caller that starts these quests confirms before Quest.Start: five base travel topics and the base champion topic TIF__02010418. The stage-zero fragment and TravelToArena run only after acceptance. |
| `tos_DLC_ArenaQuestScript.TravelToArena` on `quest_pitfighter_dlc01.esp:0627B5` to `None` | Enter or Turn back | pre-entry. Every installed caller that starts these quests confirms before Quest.Start: four Travels topics and the Travels champion topic TIF__0403CDB7. The stage-zero fragment and TravelToArena run only after acceptance. |
| `tos_DLC_ArenaQuestScript.TravelToArena` on `quest_pitfighter_dlc01.esp:03CDB8` to `None` | Enter or Turn back | pre-entry. Every installed caller that starts these quests confirms before Quest.Start: four Travels topics and the Travels champion topic TIF__0403CDB7. The stage-zero fragment and TravelToArena run only after acceptance. |
| `tos_DLC_ArenaQuestScript.TravelToArena` on `quest_pitfighter_dlc01.esp:049604` to `None` | Enter or Turn back | pre-entry. Every installed caller that starts these quests confirms before Quest.Start: four Travels topics and the Travels champion topic TIF__0403CDB7. The stage-zero fragment and TravelToArena run only after acceptance. |
| `tos_DLC_ArenaQuestScript.TravelToArena` on `quest_pitfighter_dlc01.esp:049605` to `None` | Enter or Turn back | pre-entry. Every installed caller that starts these quests confirms before Quest.Start: four Travels topics and the Travels champion topic TIF__0403CDB7. The stage-zero fragment and TravelToArena run only after acceptance. |

## Sources

[Decisions and runtime limitations in issue #228](https://github.com/jdsmith2816/eldersouls/issues/228).

</details>
