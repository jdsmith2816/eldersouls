# UNSLAAD

[Elder Souls - Death guide](../index.html) · [Pack field reference](../packs.md)

Pack `unslaad`. Required plugins: `Unslaad.esm`.

[Mod on Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/11789)

Enter or Turn back is a choice before travel. An acknowledgement offers Continue only before travel. An after-arrival notice offers Continue after travel and cannot cancel the journey. Warnings are remembered after actual arrival. An unrecognized scripted route into an unwarned guarded realm retains the after-arrival notice.

## Realms and entry routes

| Realm | How you enter | Warning |
|---|---|---|
| Quest regions | A door or portal | Enter or Turn back |

Guarded deaths reload a save without changing your previous grave. Some realms are guarded only during a quest interval.

<details>
<summary>Spoilers and maintainer detail</summary>

## Integration records

[Shipped pack JSON](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/packs/unslaad.json) defines the installed rules. [Entry coverage](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/entry-coverage.md) records the reviewed routes. These inventories describe coverage, not proof that every route passed a runtime test.

### Unslaad main, Lost Unslaad, Northern Sanctuary, Dragon Peak

Domain `unslaad`. Death reloads a save while a listed quest or locked-door window is active. Your previous grave stays unchanged.

| Scope | Records |
|---|---|
| Worlds | `Unslaad.esm:004E70`, `Unslaad.esm:064266`, `Unslaad.esm:0A750C`, `Unslaad.esm:32F628` |
| Locations and descendants | `Unslaad.esm:004E72`, `Unslaad.esm:064268`, `Unslaad.esm:0A750E`, `Unslaad.esm:32F629` |

| Guard windows. Fields follow the pack reference. |
|---|
| `{"door": null, "end_quest": "Unslaad.esm:02299D", "ends": [50], "quest": "Unslaad.esm:02299D", "require_running": false, "residence_release": false, "start_stages": [30]}` |
| `{"door": null, "end_quest": "Unslaad.esm:02299D", "ends": [320], "quest": "Unslaad.esm:02299D", "require_running": false, "residence_release": false, "start_stages": [310]}` |
| `{"door": null, "end_quest": "Unslaad.esm:117B3F", "ends": [110], "quest": "Unslaad.esm:117B3F", "require_running": false, "residence_release": false, "start_stages": [80]}` |
| `{"door": null, "end_quest": "Unslaad.esm:117B3F", "ends": [210], "quest": "Unslaad.esm:117B3F", "require_running": false, "residence_release": false, "start_stages": [150]}` |

| Entry route | Warning | Evidence |
|---|---|---|
| `Unslaad.esm:020129` to `Unslaad.esm:020128` (E0305) | Enter or Turn back | Pre-entry confirmation. XTEL; CrbMq01 stage15 enables entrance marker020131. Exterior XTEL020129 enters020128 before the stage30 locked interval. |

## Sources

[Decisions and runtime limitations in issue #228](https://github.com/jdsmith2816/eldersouls/issues/228).

</details>
