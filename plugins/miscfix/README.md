# MiscFix

MiscFix prevents concurrent calls from changing the same active script-effect list at once. It preserves the original workaround for the Wonders of Weather crash without changing weather or spell mechanics.

## Origin

This is a recreation of [MiscFix](https://www.nexusmods.com/skyrimspecialedition/mods/43239) version 1 by AlotOfSoS, uploaded by nitpickerpp, for runtime 1.6.1170. The [version record](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml) pins Nexus file 174017 and version `1.0.0.0`. The original used .NET Script Framework. The recreation uses SKSE. Neither has a configuration file.

## Behavior

Every known direct caller of one `MagicTarget` script-effect update function enters the same recursive lock. A second thread waits until the current call finishes. A recursive call on the same thread remains allowed. This prevents simultaneous mutation through those callers. It does not remove weather effects, disable scripts, or change their values.

## Configuration

There are no settings and no config file. The lock applies whenever the DLL loads and all four call sites pass validation. Wonders of Weather is not required to install the native fix.

## Differences from the original and fixes

Mechanics match the original except where a registered fix below states otherwise.

- [`manifest-miscfix-recreation-miscfix`](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml): Recreate the unavailable runtime-specific DLL without adding configuration.
- [`miscfix-post-skse-relocation`](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml): Resolve the target after SKSE initializes, outside loader-lock initialization, while preserving the recursive lock and all four callers.

## Requirements and compatibility

Requires Skyrim runtime 1.6.1170, SKSE 2.2.8 with matching scripts, and the matching Address Library for SKSE Plugins data. The superbuild disables VR support. Do not load the old DLL alongside the recreation.

.NET Script Framework is not required by this DLL. Another DLL that redirects one of the four calls can prevent MiscFix from installing. MiscFix validates the opcode and destination at every site before changing any of them. On a mismatch, it logs that the fix was not installed and leaves every site untouched.

## Maintainer reference

[src/main.cpp](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/miscfix/src/main.cpp) contains the entire implementation. A constant-initialized relocation is resolved in `Install` after `SKSE::Init`. The wrapper holds one process-wide recursive mutex while it calls target Address Library ID `34527` on 1.6.1170.

| 1.6.1170 site | Patch |
|---|---|
| `34716 + 0x24` | Redirect a direct call to the locked wrapper. |
| `38785 + 0x168` | Redirect a direct call to the same wrapper. |
| `40485 + 0x15B` | Redirect a direct call to the same wrapper. |
| `40704 + 0x23` | Redirect a tail jump to the same wrapper. |

The wrapper executes on each caller's thread, including engine workers. It serializes the calls rather than moving them to the main loop. No SKSE tasks or new worker threads are created. The [Address Library audit](https://github.com/jdsmith2816/eldersouls/blob/main/tools/re/audit_ids.py) checks the listed direct calls and jumps for completeness against the reference executables.

### Build and install

Use an x64 Visual Studio 2022 developer command prompt with CMake, Ninja, and `VCPKG_ROOT` configured. Run from the repository root. Serialize native builds with `plugins/.build.lock`.

```bat
	cmake -S plugins --preset release
	cmake --build plugins/build --target miscfix
	cmake --install plugins/build/miscfix --prefix plugins/dist
```

Close the selected MO2 instance and its Skyrim before installation. Install only this manifest entry.

```text
	python tools/upgrade/apply.py --only "MiscFix (Recreation)"
```

The [upgrade manifest](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/manifest.toml) defines the package and retained original resources. The scoped CMake install stages the DLL and optional PDB, not the original mod's assets or configuration.

### Tests and verification

This plugin has no standalone C++ test target.

1. Launch a disposable test profile and check the MiscFix log for `Locked 4 call sites.` rather than a validation failure.
2. Exercise weather changes and active script effects, including the original Wonders of Weather scenario if that mod is installed. Confirm that effects still run.
3. Review any crash against the active-effect call stacks. A successful load alone does not prove that a concurrent workload is safe.

For address changes, run `python tools/re/audit_ids.py plugins/miscfix` with the local reference executables and Address Library databases configured. Run `python tools/re/ng_abi_lint.py plugins/miscfix` for native ABI checks and `python tools/check_paths.py` for repository path and wording checks. These checks do not replace the in-game steps.
