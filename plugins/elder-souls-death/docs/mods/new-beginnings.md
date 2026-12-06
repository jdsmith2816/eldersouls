# Alternate Start - New Beginnings

[Elder Souls - Death guide](../index.html) · [Pack field reference](../packs.md)

Pack `new-beginnings`. Required plugins: `Alternate Start - Live Another Life.esp`, `Alternate Start - Live Another Life - New Beginnings.esp`.

[Mod on Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/4939)

Enter or Turn back is a choice before travel. An acknowledgement offers Continue only before travel. An after-arrival notice offers Continue after travel and cannot cancel the journey. Warnings are remembered after actual arrival. An unrecognized scripted route into an unwarned guarded realm retains the after-arrival notice.

Unsafe alternate starts defer the first checkpoint until you reach safety.

## Realms and entry routes

This pack defines no named realms and adds no realm-entry choice, acknowledgement, or arrival notice of its own.

<details>
<summary>Spoilers and maintainer detail</summary>

## Integration records

[Shipped pack JSON](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/packs/new-beginnings.json) defines the installed rules. [Entry coverage](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/entry-coverage.md) records the reviewed routes. These inventories describe coverage, not proof that every route passed a runtime test.

### Special rules

The additional dungeon-tagged starts defer the first checkpoint until you reach a safe, idle place. These include the warlock's thrall, cell escape, skooma addict, Dwemer ruin, and Statue to Meridia starts. This pack adds no named realm. Its Statue of Mara warning records accompany the integration.

The JSON has no additional runtime policy rows. See the special rules for the accompanying integration records.

## Sources

[tools/recreate/death/guard_policy.json](https://github.com/jdsmith2816/eldersouls/blob/main/tools/recreate/death/guard_policy.json)

[Decisions and runtime limitations in issue #228](https://github.com/jdsmith2816/eldersouls/issues/228).

</details>
