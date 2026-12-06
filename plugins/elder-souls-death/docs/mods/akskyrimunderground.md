# Skyrim Underground

[Elder Souls - Death guide](../index.html) · [Pack field reference](../packs.md)

Pack `akskyrimunderground`. Required plugins: `AKSkyrimUnderground.esm`.

[Mod on Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/131)

Enter or Turn back is a choice before travel. An acknowledgement offers Continue only before travel. An after-arrival notice offers Continue after travel and cannot cancel the journey. Warnings are remembered after actual arrival. An unrecognized scripted route into an unwarned guarded realm retains the after-arrival notice.

## Realms and entry routes

This pack defines no named realms and adds no realm-entry choice, acknowledgement, or arrival notice of its own.

<details>
<summary>Spoilers and maintainer detail</summary>

## Integration records

[Shipped pack JSON](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/packs/akskyrimunderground.json) defines the installed rules. [Entry coverage](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/entry-coverage.md) records the reviewed routes. These inventories describe coverage, not proof that every route passed a runtime test.

## Other pack rules

| Rule | Records |
|---|---|
| Prison cells that block ordinary respawn | `AKSkyrimUnderground.esm:319F82`, `AKSkyrimUnderground.esm:319F90`, `AKSkyrimUnderground.esm:915B7A` |

A world-flag exception removes only that flag's respawn veto. Other realm, jail, and fast-travel guards still apply. An unsafe-cell rule does not create an entry warning. Initialization gates delay startup, not travel.

## Sources

[Decisions and runtime limitations in issue #228](https://github.com/jdsmith2816/eldersouls/issues/228).

</details>
