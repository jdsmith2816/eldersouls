# Native plugins

These plugins provide runtime 1.6.1170 compatibility, the list's own features, and development diagnostics. Each README separates player behavior from build and hook details.

## Plugin index

"Shipped" identifies a release-manifest payload. It does not include diagnostic probes or development-only profile mods.

| Plugin | Purpose | Origin | Status | Reference |
|---|---|---|---|---|
| Better Stealing | Apply the original ownership rules to stolen items. | Recreation | Shipped | [README](better-stealing/README.md) |
| Elder Souls - Death | Return the player to a checkpoint and support gold recovery and training. | Own | Shipped | [README](elder-souls-death/README.md) |
| Elder Souls UI | Feed mount stamina and underwater breath to the HUD. | Own, with credited MIT adaptation | Shipped as part of the UI package | [README](elder-souls-ui/README.md) |
| Gameplay Tweaks | Reproduce the six features enabled by the original preset. | Recreation | Shipped | [README](gameplay-tweaks/README.md) |
| Menu camera | Expand MistMenu horizontally for wide-screen diorama tests. | Own | Dev-only | [README](menu-camera/README.md) |
| MiscFix | Serialize ScriptEffect-list updates to prevent the original concurrent-update crash. | Recreation | Shipped | [README](miscfix/README.md) |
| Simple Lock-On | Lock the camera onto a target with the original marker and settings. | Recreation | Shipped | [README](simple-lockon/README.md) |
| Spell Perk Item Distributor 4.4 | Distribute configured records to NPCs using the legacy 4.4 rules. | Compatibility port of powerofthree's MIT source | Shipped | [README](spell-perk-item-distributor/README.md) |
| Stagger Direction Fix | Correct stagger direction without changing stagger magnitude. | Recreation | Shipped | [README](stagger-direction-fix/README.md) |
| VM Watch | Detect damaged Papyrus variables and record diagnostic evidence. | Own | Dev-only | [README](vm-watch/README.md) |
| Water material fix | Retain water materials until their normals and reflections holders finish destruction. | Own | Shipped | [README](water-material-fix/README.md) |
| zxlice BackStab and Parry | Reproduce the original backstab and parry behavior. | Recreation | Shipped | [README](zxlice-backstab-parry/README.md) |
| zxlice hitStop | Reproduce configured hit-stop and camera-shake effects. | Recreation | Shipped | [README](zxlice-hitstop/README.md) |

[Common headers](common/README.md) are maintainer support, not another player mod. Their two `es-queue-probe` DLL targets are dev-only and excluded from the default build. Mannequins Stay Put and Miscellaneous Quests outputs can appear in `dist`, but they are generated record mods, not native plugin targets in this tree.

The [upgrade manifest](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/manifest.toml) defines installation names, source folders, and profile selection. The [fix registry](https://github.com/jdsmith2816/eldersouls/blob/main/tools/upgrade/fixes.toml) records deliberate differences and repairs. A recreation preserves the original mechanics and configuration except where a registered fix states otherwise. A compatibility port retains upstream source rather than reimplementing it.

## Build tree

| Path | Contents |
|---|---|
| `plugins/<plugin>/src` | A native target's implementation. Its adjacent `CMakeLists.txt`, tests, and README define its local contract. |
| `plugins/common` | Shared headers and opt-in main-loop queue probes. |
| `plugins/build` | Generated Ninja build tree, compiler outputs, per-target directories, and installed vcpkg dependencies. Not source or an MO2 mod. |
| `plugins/cmake` | `ElderSoulsPlugin.cmake`, which defines `es_add_plugin`, shared compiler options, include paths, metadata, and DLL/PDB install destinations. |
| `plugins/extern` | CommonLibSSE-NG source used by the superbuild. |
| `plugins/dist` | Staged mod-shaped install payloads. The upgrade manifest or the owning generator installs them into MO2. This directory can also hold generated non-native mods. |

The [top-level CMake project](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/CMakeLists.txt) adds child directories that contain a `CMakeLists.txt`. The [release preset](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/CMakePresets.json) uses Ninja, `RelWithDebInfo`, and the `x64-windows-static-md` vcpkg triplet. The runtime DLLs require SKSE 2.2.8 and the Address Library data for 1.6.1170. Individual READMEs list additional dependencies and runtime guards.

## Build and install only the intended target

Never run `plugins/build.cmd`, even with `--target`. Its final install command processes the entire build tree and can stage unrelated DLLs. Use an x64 Visual Studio 2022 developer prompt with CMake, Ninja, and `VCPKG_ROOT` configured. From the repository root:

```bat
	cmake -S plugins --preset release
	cmake --build plugins/build --target <target>
	cmake --install plugins/build/<target-directory> --prefix plugins/dist
```

Use the exact target and subdirectory in the plugin's README. Serialize access to the shared build tree with `plugins/.build.lock`. Read the [Address Library guide](https://github.com/jdsmith2816/eldersouls/blob/main/docs/agents/addrlib.md) before building native code or changing hook IDs.

With the selected MO2 instance closed, install a release-manifest payload with:

```text
	python tools/upgrade/apply.py --only "<manifest mod name>"
```

A scoped apply does not execute every global disable or pin. Follow the full migration instructions when a package such as UI requires them. VM Watch and the queue probes have no release-manifest payload. Keep diagnostic DLLs out of the release profile and package.

Run only the affected target's checks and its documented in-game rows. Use `python tools/check_paths.py` for repository path and wording checks. Documentation changes alone do not require native rebuilds.
