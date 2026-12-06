# The Tools of Kagrenac

[Elder Souls - Death guide](../index.html) · [Pack field reference](../packs.md)

Pack `tools-of-kagrenac`. Required plugins: `Tools of Kagrenac.esp`.

[Mod on Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/14168)

Enter or Turn back is a choice before travel. An acknowledgement offers Continue only before travel. An after-arrival notice offers Continue after travel and cannot cancel the journey. Warnings are remembered after actual arrival. An unrecognized scripted route into an unwarned guarded realm retains the after-arrival notice.

## Realms and entry routes

| Realm | How you enter | Warning |
|---|---|---|
| A guarded interior | A door or portal | Enter or Turn back |
| A mountain pass | A door or portal | Enter or Turn back |

Guarded deaths reload a save without changing your previous grave. Some realms are guarded only during a quest interval.

<details>
<summary>Spoilers and maintainer detail</summary>

## Integration records

[Shipped pack JSON](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/packs/tools-of-kagrenac.json) defines the installed rules. [Entry coverage](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/entry-coverage.md) records the reviewed routes. These inventories describe coverage, not proof that every route passed a runtime test.

### Tools of Kagrenac, Silent Chamber

Domain `kagrenac-chamber`. Death reloads a save while a listed quest or locked-door window is active. Your previous grave stays unchanged.

| Scope | Records |
|---|---|
| Locations and descendants | `Tools of Kagrenac.esp:21A11B` |
| Cells | `Tools of Kagrenac.esp:2144CA` |

| Guard windows. Fields follow the pack reference. |
|---|
| `{"door": "Tools of Kagrenac.esp:2144CD", "end_quest": "Tools of Kagrenac.esp:21F221", "ends": [], "quest": "Tools of Kagrenac.esp:21F221", "require_running": false, "residence_release": false, "start_stages": [75]}` |

| Entry route | Warning | Evidence |
|---|---|---|
| `Tools of Kagrenac.esp:32BC0A` to `Tools of Kagrenac.esp:330D0E` (E0225) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `Tools of Kagrenac.esp:8A59ED` to `Tools of Kagrenac.esp:8AAC36` (E0226) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `Tools of Kagrenac.esp:8A5A14` to `Tools of Kagrenac.esp:8A5A16` (E0227) | Enter or Turn back | Pre-entry confirmation. XTEL |

### Tools of Kagrenac mountain pass

Domain `kagrenac-pass`. Death reloads a save while you are in this realm. Your previous grave stays unchanged.

| Scope | Records |
|---|---|
| Worlds | `Tools of Kagrenac.esp:7F0C70` |

| Entry route | Warning | Evidence |
|---|---|---|
| `Tools of Kagrenac.esp:32BC01` to `Tools of Kagrenac.esp:83ED9A` (E0228) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `Tools of Kagrenac.esp:8A5A16` to `Tools of Kagrenac.esp:8A5A14` (E0229) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `Tools of Kagrenac.esp:8AAC36` to `Tools of Kagrenac.esp:8A59ED` (E0230) | Enter or Turn back | Pre-entry confirmation. XTEL |

## Sources

[Decisions and runtime limitations in issue #228](https://github.com/jdsmith2816/eldersouls/issues/228).

</details>
