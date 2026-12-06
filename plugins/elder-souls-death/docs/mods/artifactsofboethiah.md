# Artifacts - The Tournament of the Ten Bloods

[Elder Souls - Death guide](../index.html) · [Pack field reference](../packs.md)

Pack `artifactsofboethiah`. Required plugins: `ArtifactsOfBoethiah.esp`.

[Mod on Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/15264)

Enter or Turn back is a choice before travel. An acknowledgement offers Continue only before travel. An after-arrival notice offers Continue after travel and cannot cancel the journey. Warnings are remembered after actual arrival. An unrecognized scripted route into an unwarned guarded realm retains the after-arrival notice.

## Realms and entry routes

| Realm | How you enter | Warning |
|---|---|---|
| The tournament realm | A door or portal | Enter or Turn back |

Guarded deaths reload a save without changing your previous grave. Some realms are guarded only during a quest interval.

<details>
<summary>Spoilers and maintainer detail</summary>

## Integration records

[Shipped pack JSON](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/packs/artifactsofboethiah.json) defines the installed rules. [Entry coverage](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/entry-coverage.md) records the reviewed routes. These inventories describe coverage, not proof that every route passed a runtime test.

### Special rules

The TombPortal ArtifactsOfBoethiah.esp:0387F9 offers Enter or Turn back before entry from Tamriel, during quest ArtifactsOfBoethiah.esp:003DFB stages 30 through 39. Turn back leaves the tournament stage and position unchanged.

The later ArtifactsOfBoethiah.esp:0387FD stage-40 transition stays inside the same warned world. Its redundant stage confirmation is removed. It is not a second realm entry. A real run confirms that the stage-40 transition shows no second warning.

### Artifacts of Boethiah plane and arena

Domain `boethiah-plane`. Death reloads a save while you are in this realm. Your previous grave stays unchanged.

| Scope | Records |
|---|---|
| Worlds | `ArtifactsOfBoethiah.esp:004FC2` |
| Cells | `ArtifactsOfBoethiah.esp:007244` |

| Entry route | Warning | Evidence |
|---|---|---|
| `ArtifactsOfBoethiah.esp:0387F9` to `ArtifactsOfBoethiah.esp:0387FB` (E0194) | Enter or Turn back | Pre-entry confirmation. XTEL |
| `ArtifactsOfBoethiah.esp:0387F9` to `ArtifactsOfBoethiah.esp:00DD52` (E0195) | Enter or Turn back | Pre-entry confirmation. XTEL crosses from Tamriel to FFAOBBoethiahPlane through portal 0387F9. Intercept the activation before that first world entry. Stage trigger 0387FD is already inside the same guarded world and is not an entry guard. |
| `ArtifactsOfBoethiah.esp:03AFC0` to `ArtifactsOfBoethiah.esp:03AFBE` (E0196) | Enter or Turn back | Pre-entry confirmation. XTEL |

## Sources

[tools/upgrade/fixes.toml#L318-L332](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml#L318-L332)

[plugins/elder-souls-death/scripts/patches/fragments/coverage-b.json](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/elder-souls-death/scripts/patches/fragments/coverage-b.json)

[Decisions and runtime limitations in issue #228](https://github.com/jdsmith2816/eldersouls/issues/228).

</details>
