# G.R.I.M

[Elder Souls - Death guide](../index.html) · [Pack field reference](../packs.md)

Pack `grimmerreaper`. Required plugins: `GrimmerReaper.esp`.

[Mod on Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/41816)

Enter or Turn back is a choice before travel. An acknowledgement offers Continue only before travel. An after-arrival notice offers Continue after travel and cannot cancel the journey. Warnings are remembered after actual arrival. An unrecognized scripted route into an unwarned guarded realm retains the after-arrival notice.

## Realms and entry routes

| Realm | How you enter | Warning |
|---|---|---|
| A pocket realm | A door or portal | Enter or Turn back |
| A pocket realm | A forced transition | After-arrival notice |

Guarded deaths reload a save without changing your previous grave. Some realms are guarded only during a quest interval.

<details>
<summary>Spoilers and maintainer detail</summary>

## Integration records

[Shipped pack JSON](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/packs/grimmerreaper.json) defines the installed rules. [Entry coverage](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/entry-coverage.md) records the reviewed routes. These inventories describe coverage, not proof that every route passed a runtime test.

### Special rules

The Reaper's lethal encounter transition has no cancellable travel interaction. Its after-arrival Continue notice does not interrupt the resolved combat event. The reviewed portal back to the Soul Cairn is a separate route into the core pack's realm.

### G.R.I.M, Reaper world

Domain `grim-reaper-realm`. Death reloads a save while you are in this realm. Your previous grave stays unchanged.

| Scope | Records |
|---|---|
| Worlds | `GrimmerReaper.esp:02E13A` |

| Entry route | Warning | Evidence |
|---|---|---|
| `GrimmerReaper.esp:1DE65B` to `GrimmerReaper.esp:1DE65E` (E0221) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `_Reaper_DeathTeleport.ondying` on `GrimmerReaper.esp:127057` to `GrimmerReaper.esp:06B399` | After-arrival notice | forced-on-entry. An OnDying combat event transports the player after the Reaper encounter death. There is no cancellable travel interaction before this event; stopping it would strand the encounter after its lethal hit. |
| `_Reaper_DeathTeleport.ondying` on `GrimmerReaper.esp:16DF98` to `GrimmerReaper.esp:06B399` | After-arrival notice | forced-on-entry. An OnDying combat event transports the player after the Reaper encounter death. There is no cancellable travel interaction before this event; stopping it would strand the encounter after its lethal hit. |
| `_Reaper_DeathTeleport.ondying` on `GrimmerReaper.esp:06B36D` to `GrimmerReaper.esp:06B399` | After-arrival notice | forced-on-entry. An OnDying combat event transports the player after the Reaper encounter death. There is no cancellable travel interaction before this event; stopping it would strand the encounter after its lethal hit. |

## Sources

[plugins/elder-souls-death/entry-scripted.md](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/entry-scripted.md)

[Decisions and runtime limitations in issue #228](https://github.com/jdsmith2816/eldersouls/issues/228).

</details>
