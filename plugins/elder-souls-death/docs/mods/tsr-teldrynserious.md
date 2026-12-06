# Teldryn Serious

[Elder Souls - Death guide](../index.html) · [Pack field reference](../packs.md)

Pack `tsr-teldrynserious`. Required plugins: `TSR_TeldrynSerious.esp`.

[Mod on Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/5541)

Enter or Turn back is a choice before travel. An acknowledgement offers Continue only before travel. An after-arrival notice offers Continue after travel and cannot cancel the journey. Warnings are remembered after actual arrival. An unrecognized scripted route into an unwarned guarded realm retains the after-arrival notice.

## Realms and entry routes

| Realm | How you enter | Warning |
|---|---|---|
| Pocket realms | A door or portal | Enter or Turn back |
| Pocket realms | A door, portal, or scripted interaction | Enter or Turn back |
| Pocket realms | Scripted travel | Enter or Turn back |

Guarded deaths reload a save without changing your previous grave. Some realms are guarded only during a quest interval.

<details>
<summary>Spoilers and maintainer detail</summary>

## Integration records

[Shipped pack JSON](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/packs/tsr-teldrynserious.json) defines the installed rules. [Entry coverage](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/entry-coverage.md) records the reviewed routes. These inventories describe coverage, not proof that every route passed a runtime test.

### Teldryn Serious ship, rest, and vampire pocket worlds

Domain `teldryn-realms`. Death reloads a save while you are in this realm. Your previous grave stays unchanged.

| Scope | Records |
|---|---|
| Worlds | `TSR_TeldrynSerious.esp:02C6EB`, `TSR_TeldrynSerious.esp:0D290F`, `TSR_TeldrynSerious.esp:939A2E` |

| Entry route | Warning | Evidence |
|---|---|---|
| `TSR_TeldrynSerious.esp:02F8C5` to `TSR_TeldrynSerious.esp:02F690` (E0292) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `TSR_TeldrynSerious.esp:0A4A70` to `TSR_TeldrynSerious.esp:09F96A` (E0293) | Enter or Turn back | Pre-entry confirmation. TSR_TeleBoatScript |
| `TSR_TeldrynSerious.esp:949579` to `TSR_TeldrynSerious.esp:94E6FF` (E0294) | Enter or Turn back | Pre-entry confirmation. TSRVampireBoxTeleportScript |
| `TSR_TeldrynSerious.esp:94E706` to `TSR_TeldrynSerious.esp:94955E` (E0295) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `TSR_TeleBoatScript.OnActivate` on `TSR_TeldrynSerious.esp:0A4A70` to `TSR_TeldrynSerious.esp:09F96A` | Enter or Turn back | pre-entry. Native player activation or the reviewed owning-script precursor confirms before this entry. |
| `TSRteleshipscript.OnActivate` on `TSR_TeldrynSerious.esp:08B366` to `TSR_TeldrynSerious.esp:076D4A` | Enter or Turn back | pre-entry. Native player activation or the reviewed owning-script precursor confirms before this entry. |
| `TSRVampireBoxTeleportScript.OnActivate` on `TSR_TeldrynSerious.esp:949579` to `TSR_TeldrynSerious.esp:94E6FF` | Enter or Turn back | pre-entry. Native player activation or the reviewed owning-script precursor confirms before this entry. |

## Sources

[Decisions and runtime limitations in issue #228](https://github.com/jdsmith2816/eldersouls/issues/228).

</details>
