# Alternate Start - Live Another Life

[Elder Souls - Death guide](../index.html) · [Pack field reference](../packs.md)

Pack `lal`. Required plugins: `Alternate Start - Live Another Life.esp`.

[Mod on Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/272)

Enter or Turn back is a choice before travel. An acknowledgement offers Continue only before travel. An after-arrival notice offers Continue after travel and cannot cancel the journey. Warnings are remembered after actual arrival. An unrecognized scripted route into an unwarned guarded realm retains the after-arrival notice.

A safe start supplies the first checkpoint. An unsafe start defers that checkpoint until you reach safety.

## Realms and entry routes

This pack defines no named realms and adds no realm-entry choice, acknowledgement, or arrival notice of its own.

<details>
<summary>Spoilers and maintainer detail</summary>

## Integration records

[Shipped pack JSON](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/packs/lal.json) defines the installed rules. [Entry coverage](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/entry-coverage.md) records the reviewed routes. These inventories describe coverage, not proof that every route passed a runtime test.

### Special rules

A safe start supplies the first checkpoint. Jail, camp, and dungeon starts defer that checkpoint until you reach safety. Death reloads a save until a checkpoint exists. The Statue of Mara warns about deferred starts. The vanilla Helgen option waits until MQ101 completes.

The embassy start keeps its initial checkpoint inside the embassy domain. Death during the infiltration's guarded interval still reloads rather than returning to that checkpoint. An owned-bed checkpoint replaces the starting checkpoint.

## Other pack rules

| Rule | Records |
|---|---|
| Initialization gates | `{"quest": "Alternate Start - Live Another Life.esp:000DAF", "until_completed": true}` `{"end_quest": "Skyrim.esm:03372B", "end_until_completed": true, "quest": "Alternate Start - Live Another Life.esp:000DAF", "start_stages": [20]}` |

A world-flag exception removes only that flag's respawn veto. Other realm, jail, and fast-travel guards still apply. An unsafe-cell rule does not create an entry warning. Initialization gates delay startup, not travel.

## Sources

[tools/recreate/death/src/ElderSouls_DeathScript.psc](https://github.com/jdsmith2816/eldersouls/blob/main/tools/recreate/death/src/ElderSouls_DeathScript.psc)

[tools/recreate/death/guard_policy.json](https://github.com/jdsmith2816/eldersouls/blob/main/tools/recreate/death/guard_policy.json)

[Decisions and runtime limitations in issue #228](https://github.com/jdsmith2816/eldersouls/issues/228).

</details>
