# Obscure's College of Winterhold

[Elder Souls - Death guide](../index.html) · [Pack field reference](../packs.md)

Pack `college`. Required plugins: `OCW_Obscure's_CollegeofWinterhold.esp`.

[Mod on Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/20514)

Enter or Turn back is a choice before travel. An acknowledgement offers Continue only before travel. An after-arrival notice offers Continue after travel and cannot cancel the journey. Warnings are remembered after actual arrival. An unrecognized scripted route into an unwarned guarded realm retains the after-arrival notice.

Training keeps the College quest's recovery rather than returning you to an outside bed.

## Realms and entry routes

This pack defines no named realms and adds no realm-entry choice, acknowledgement, or arrival notice of its own.

<details>
<summary>Spoilers and maintainer detail</summary>

## Integration records

[Shipped pack JSON](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/packs/college.json) defines the installed rules. [Entry coverage](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/entry-coverage.md) records the reviewed routes. These inventories describe coverage, not proof that every route passed a runtime test.

### Special rules

Training retains the College quest's recovery instead of an outside-bed respawn. Its script patches keep the player essential during training. This pack does not define a guarded realm or an entry warning.

## Other pack rules

| Rule | Records |
|---|---|
| Quest recovery owners | `{"alias": 1, "index": 3, "key": "college-training", "quest": "OCW_Obscure's_CollegeofWinterhold.esp:AED390"}` |

A world-flag exception removes only that flag's respawn veto. Other realm, jail, and fast-travel guards still apply. An unsafe-cell rule does not create an entry warning. Initialization gates delay startup, not travel.

## Sources

[plugins/elder-souls-death/scripts/patches/fragments/ocw.json](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/scripts/patches/fragments/ocw.json)

[Decisions and runtime limitations in issue #228](https://github.com/jdsmith2816/eldersouls/issues/228).

</details>
