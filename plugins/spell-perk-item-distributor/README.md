# Spell Perk Item Distributor 4.4

SPID distributes configured spells, perks, items, and other records to NPCs without adding individual NPC overrides to a plugin.

## Origin

This is the 1.6.1170 compatibility port of powerofthree's [Spell Perk Item Distributor](https://www.nexusmods.com/skyrimspecialedition/mods/36869) 4.4.0.0, not a clean-room recreation. It retains the original [MIT license](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/spell-perk-item-distributor/LICENSE) and derives from [revision 0307cfd8fb9c7a9f0931e58427fcfaa7b8bdfbef](https://github.com/powerof3/Spell-Perk-Item-Distributor/tree/0307cfd8fb9c7a9f0931e58427fcfaa7b8bdfbef). It reads the original distribution files. The port also retains 1.5.97 relocation pairs, but the list targets 1.6.1170.

## Behavior

At data load, SPID resolves the configured forms and applies distribution to non-player NPC bases. Supported records are keywords, spells, perks, shouts, leveled spells, outfits, items, death-item lists, and AI packages.

Leveled NPC initialization separately applies configured outfits and items after the original initialization call. Keyword matching includes the NPC's race. Filters and probability keep the 4.4 rules, not the timing and filters of 6.x or 7.x.

## Configuration

SPID scans files directly inside the game's `Data` folder. A filename must contain the case-sensitive `_DISTR` text and have the exact extension `.ini`. It does not scan subfolders. Repeated keys in the unnamed INI section are supported.

Every supported key takes the same seven pipe-separated fields:

```text
	Spell = form | strings | filter forms | level | gender | count | chance
```

Replace `Spell` with `Perk`, `Item`, `Shout`, `LevSpell`, `Package`, `Outfit`, `Keyword`, or `DeathItem` as appropriate.

| Field | Parsed type and default | Meaning |
|---|---|---|
| `form` | Local hexadecimal FormID and plugin string; parse failure uses `0` and `Skyrim.esm` | Use `0x123 - Example.esp`. A plain string is supported for keyword lookup or creation. |
| `strings` | Included and excluded string lists; empty | NPC names or keyword editor IDs. Separate entries with ` , ` and mark exclusions with `NOT`. |
| `filter forms` | Included and excluded hexadecimal FormID lists; empty | Faction, class, combat style, race, or outfit filters. Uses full loaded IDs. |
| `level` | Unsigned 16-bit actor bounds, default `65535/65535`; unsigned 32-bit skill index, default `4294967295`, with unsigned 8-bit bounds `255/255` | Actor minimum or `minimum/maximum`; skill form `(index minimum maximum)` or `(index minimum)`. Sentinel bounds mean no bound. |
| `gender` | Sex enum; default none | `M`, `F`, or a numeric enum value. |
| `count` | Signed 32-bit storage parsed through an unsigned 32-bit value; default `1` | Quantity for item distribution. |
| `chance` | Float; default `100` | Percentage chance. Values close to 100 use the original float-epsilon rule. |

Empty optional fields and `NONE` retain their defaults. When both level bounds are present, 4.4 uses strict interior comparisons. One-sided bounds include their endpoint. Preserve these rules when updating legacy files.

The port ships no global settings INI or replacement distribution preset. The list retains the original mods' winning `_DISTR.ini` files. The parser comparison expects 213 legacy entries in the selected instance's enabled profile. The runtime test fixture is not a shipped preset.

## Differences from the original and fixes

Mechanics match SPID 4.4 except where these entries specify otherwise.

- [manifest-spell-perk-item-distributor-1-6-1170-spell-perk-item-distributor](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml) selects the 4.4 compatibility port instead of newer distribution behavior.
- [spid-distribution-filename](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml) matches `_DISTR` in the filename rather than a parent directory, with case sensitivity and distribution order unchanged.

## Requirements and compatibility

The list requires Skyrim 1.6.1170, SKSE 2.2.8, and matching Address Library data. Keep only one `po3_SpellPerkItemDistributor.dll`. Distribution files written for later SPID syntax are not a compatibility promise for this 4.4 port. Each configured form still requires its owning mod.

## Maintainer reference

[src/main.cpp](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/spell-perk-item-distributor/src/main.cpp) owns discovery, form application, and the leveled-NPC hook. [src/parser.cpp](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/spell-perk-item-distributor/src/parser.cpp) parses fields. `src/main.h` defines the data tuples and filters. `src/config_path.h` and `src/chance.h` preserve discovery and random-roll rules.

Discovery runs during SKSE load. Form distribution runs in the SKSE `kDataLoaded` listener. Character vtable ID `207886`, slot `0x84`, wraps `SetObjectReference` on the engine's actor initialization thread. The plugin does not dispatch work through SKSE AddTask or start a worker.

From an x64 Visual Studio 2022 developer prompt at the repository root:

```bat
	cmake -S plugins --preset release
	cmake --build plugins/build --target spell-perk-item-distributor
	cmake --install plugins/build/spell-perk-item-distributor --prefix plugins/dist
```

Do not run `plugins/build.cmd`. Serialize builds with `plugins/.build.lock`. With MO2 closed, install through:

```text
	python tools/upgrade/apply.py --only "Spell Perk Item Distributor (1.6.1170)"
```

Build `spid-parser-check`, then run `python plugins/spell-perk-item-distributor/tests/check_parser.py` from the repository root. The check compares the built parser with the original enabled INIs and edge-case fixtures.

For the runtime row, copy `tests/SPIDReview_DISTR.ini` into a disposable dev lane's Data folder before launch. Load a cell, then run `python plugins/spell-perk-item-distributor/tests/check_distribution.py --port <port> --out <evidence-folder>`. The row places a fresh Lydia and checks her spell, perk, and seven iron ingots without saving. Close the game and remove the fixture. Review `po3_SpellPerkItemDistributor.log` for failed form lookups and distribution totals.
