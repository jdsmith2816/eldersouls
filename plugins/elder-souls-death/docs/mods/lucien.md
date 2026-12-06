# Lucien

[Elder Souls - Death guide](../index.html) · [Pack field reference](../packs.md)

Pack `lucien`. Required plugins: `Lucien.esp`.

[Mod on Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/20035)

Enter or Turn back is a choice before travel. An acknowledgement offers Continue only before travel. An after-arrival notice offers Continue after travel and cannot cancel the journey. Warnings are remembered after actual arrival. An unrecognized scripted route into an unwarned guarded realm retains the after-arrival notice.

## Realms and entry routes

| Realm | How you enter | Warning |
|---|---|---|
| A pocket realm | A door or portal | Enter or Turn back |

Guarded deaths reload a save without changing your previous grave. Some realms are guarded only during a quest interval.

<details>
<summary>Spoilers and maintainer detail</summary>

## Integration records

[Shipped pack JSON](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/packs/lucien.json) defines the installed rules. [Entry coverage](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/entry-coverage.md) records the reviewed routes. These inventories describe coverage, not proof that every route passed a runtime test.

### Lucien, Oblivion Engine pocket realm

Domain `lucien-oblivion`. Death reloads a save while you are in this realm. Your previous grave stays unchanged.

| Scope | Records |
|---|---|
| Worlds | `Lucien.esp:26D315` |

| Entry route | Warning | Evidence |
|---|---|---|
| `Lucien.esp:26D7C1` to `Lucien.esp:26D7C0` (E0231) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `Lucien.esp:29736D` to `Lucien.esp:297342` (E0232) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `Lucien.esp:2C0D6F` to `Lucien.esp:2972B0` (E0233) | Enter or Turn back | Pre-entry confirmation. XTEL |

## Other pack rules

| Rule | Records |
|---|---|
| Prison cells that block ordinary respawn | `Lucien.esp:2A6DA6` |

A world-flag exception removes only that flag's respawn veto. Other realm, jail, and fast-travel guards still apply. An unsafe-cell rule does not create an entry warning. Initialization gates delay startup, not travel.

## Sources

[Decisions and runtime limitations in issue #228](https://github.com/jdsmith2816/eldersouls/issues/228).

</details>
