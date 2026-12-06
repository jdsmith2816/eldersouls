# Better Stealing

Better Stealing removes the stolen label from eligible, inexpensive items when nobody catches you taking them. Detected thefts stay stolen. The plugin also repairs Skyrim's stolen stack count.

## Origin

This is a recreation of [Better Stealing](https://www.nexusmods.com/skyrimspecialedition/mods/32295) version 2 by meh321 for runtime 1.6.1170. It reads the original `BetterStealing.config.txt`. The [version record](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml) pins Nexus file 122672 and records version `2.0.0.0`. The recreation uses SKSE instead of .NET Script Framework.

## Behavior

The plugin handles loose items, harvested items, container thefts, and pickpocket transfers. It waits for the engine's theft result before changing ownership. Pickpocket processing waits until the menu closes.

With the shipped settings, eligible items worth at most 500 gold lose their stolen label after an undetected theft. A detected eligible theft receives a permanent stolen owner. Gold, excluded forms, and items already marked permanently stolen are not converted. An item's current inventory value determines the price test.

Filters run in this order: excluded forms and optional enchantment exclusion, ignored keywords, always-eligible keywords, required keywords, and price. Always-eligible keywords bypass the required-keyword and price tests, not the earlier exclusions.

The separate count repair prevents a stolen stack from acting as though only one item was stolen. It can stay enabled when the ownership feature is disabled.

## Configuration

Edit `Data/NetScriptFramework/Plugins/BetterStealing.config.txt`, then restart Skyrim. Missing settings use the following source defaults. The shipped list uses those defaults. Keys are case-insensitive and require whitespace before `=`. Boolean values accept `true/t/1/yes/y` and `false/f/0/no/n`, without regard to case. Invalid values retain the previous value.

| Key | Type | Default and shipped value | Effect |
|---|---|---|---|
| `Enabled` | Boolean | `true` | Enable ownership changes. |
| `FixBadStolenItemCount` | Boolean | `true` | Apply the independent stolen-stack repair. |
| `IgnoreKeywords` | String | Empty | Exclude items with any listed keyword. |
| `AlwaysKeywords` | String | Empty | Accept matching items before required-keyword and price tests. |
| `RequireKeywords` | String | Empty | If nonempty, require a matching keyword unless an always keyword matched. |
| `MaxPrice` | Signed 32-bit integer | `500` | Highest eligible value. Zero or a negative number removes the price limit. |
| `ExcludeEnchantedItems` | Boolean | `false` | Exclude instances with an extra enchantment record. |
| `ExcludeFormIds` | String | The list below | Keep the original quest-item exclusions. |

Keyword strings contain semicolon-separated editor IDs, matched without regard to case. Form strings contain semicolon-separated hexadecimal local IDs and plugin names. The default and shipped `ExcludeFormIds` value is:

```text
	44E63:Skyrim.esm;44E6A:Skyrim.esm;44E67:Skyrim.esm;44E6C:Skyrim.esm;44E6E:Skyrim.esm;44E65:Skyrim.esm;19958:Skyrim.esm;19952:Skyrim.esm;60CC2:Skyrim.esm;6F266:Skyrim.esm;5598C:Skyrim.esm;19954:Skyrim.esm;1994F:Skyrim.esm
```

A malformed form entry disables the exclusion list and logs an error. A missing form is logged and skipped. Integer input accepts decimal numbers with commas, hexadecimal `0x` prefixes or `h` suffixes, and a leading minus sign. Decimal fractions are truncated after range checks.

## Differences from the original and fixes

Mechanics match the original except where a registered fix below states otherwise.

- [`manifest-better-stealing-recreation-better-stealing`](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml): Replace the unavailable runtime-specific DLL while keeping its original configuration and defaults.
- [`better-stealing-pending-load-state`](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml): Discard pending thefts and timers at game boundaries, block new records during loads, and clear saved transfer tags.
- [`better-stealing-normal-transfer-tags`](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml): Use normal finite float tags so engine zero comparisons do not erase transfer identities.
- [`better-stealing-empty-keyword-editor-id`](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml): Treat a missing keyword editor ID as empty rather than dereferencing a null string.

## Requirements and compatibility

Requires Skyrim runtime 1.6.1170, SKSE 2.2.8 with matching scripts, and the matching Address Library for SKSE Plugins data. The superbuild disables VR support. Do not load the old DLL alongside the recreation.

.NET Script Framework is not required by this DLL. Keep the original config path even though the DLL now lives under `Data/SKSE/Plugins`. The built-in defaults allow the manifest to replace the old mod without copying its config. Mods that replace the same theft or transfer hook instructions can cause installation refusal. The main-update call chains with Gameplay Tweaks and the shared update helper.

## Maintainer reference

[src/main.cpp](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/better-stealing/src/main.cpp) owns parsing, filter resolution, theft records, hooks, and lifecycle cleanup. [src/Tags.h](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/better-stealing/src/Tags.h) owns tag allocation and bit decoding. [tests/TagsTest.cpp](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/better-stealing/tests/TagsTest.cpp) checks normal tags, legacy tags, wraparound, and DAZ/FTZ modes.

The following Address Library IDs and offsets are for 1.6.1170. Theft callbacks run on the calling engine thread and protect pending records with a recursive mutex. Deferred inventory ownership changes run in the main update, not an SKSE task.

| Site | Purpose |
|---|---|
| `37422`, `37422 + 0x9E6` | Capture theft inputs and the alarm's detected result. |
| `51124 + 0x20` | Start container or pickpocket transfer tracking. |
| `37525`, `19708` | Track items taken and returned. |
| `36564 + 0x3E` | Chain the main-loop callback for deferred processing and cleanup. |
| `16059 + 0xFAE` | Repair the stolen transfer count using the full AE register value. |

Helpers `11919` and `11920` read and write the tag field. Caller ranges `51125`, `40533`, `37521`, and `14864` distinguish container, take, and harvest operations. Hook bytes are checked before installation. A count-patch mismatch skips only that repair. A theft-hook mismatch refuses the ownership feature.

### Build and install

Use an x64 Visual Studio 2022 developer command prompt with CMake, Ninja, and `VCPKG_ROOT` configured. Run from the repository root. Serialize native builds with `plugins/.build.lock`.

```bat
	cmake -S plugins --preset release
	cmake --build plugins/build --target better-stealing
	cmake --install plugins/build/better-stealing --prefix plugins/dist
```

Close the selected MO2 instance and its Skyrim before installation. Install only this manifest entry.

```text
	python tools/upgrade/apply.py --only "Better Stealing (Recreation)"
```

The [upgrade manifest](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/manifest.toml) defines the package and retained original resources. The scoped CMake install stages the DLL and optional PDB, not the original mod's assets or configuration.

### Tests and verification

The `better-stealing` target depends on `better-stealing-test`, which runs after it is built. To run the existing executable again, use `plugins/build/better-stealing/better-stealing-test.exe`.

1. Take an eligible cheap item unseen and confirm that its stolen label disappears after the deferred update.
2. Repeat while detected, with an item above 500 gold, and with an excluded item. Confirm that those labels remain.
3. Repeat through a container and pickpocket menu. Test a returned item and a multi-item stack. Drop one item and inspect the rest.
4. Load another save while a theft is pending. Confirm that the new inventory receives no old theft result.

For address changes, run `python tools/re/audit_ids.py plugins/better-stealing` with the local reference executables and Address Library databases configured. Run `python tools/re/ng_abi_lint.py plugins/better-stealing` for native ABI checks and `python tools/check_paths.py` for repository path and wording checks. These checks do not replace the in-game steps.
