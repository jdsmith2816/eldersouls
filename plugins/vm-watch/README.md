# VM Watch

VM Watch is a dev-only diagnostic plugin for Papyrus memory corruption. It identifies damaged script-variable slots near the time of the overwrite and can record process dumps. It is not a player fix and must not ship in the release profile.

## Origin

This Elder Souls tool investigates the save corruption described in issue [#229](https://github.com/jdsmith2816/eldersouls/issues/229). It repeats the reads used by the save's Papyrus string pass. Optional writer and water probes help locate the code that damaged memory.

## Behavior

After data load, a background thread scans attached scripts every two seconds. It takes the VM's attached-script lock in slices of 256 table slots. Suspicious bytes are checked again after 100 milliseconds. Changed bytes count as transient. A repeated finding is logged with the script, attached object, variable, and raw bytes.

The first confirmed finding writes a small dump with thread stacks and nearby memory. If the output drive has at least 64 GiB free, it also attempts a full process dump. Dumps can contain private process data. Keep them outside release artifacts and review them before sharing.

Optional writer breakpoints watch selected trap-script allocations and record writes. Optional WaterWatch tracks water material creation, destruction, holders, and stale normals updates. Neither option repairs the affected memory. The separate [water material fix](../water-material-fix/README.md) supplies ownership repair.

When DevBench is available, `inspect kind=vmwatch` exposes `status`, `scan`, `selftest`, and `waterselftest` actions. The script self-test uses a copy of a live object. The water self-test deliberately frees a real material under a stand-in holder to test stale-update detection. Use it only in a disposable dev session.

## Configuration

The plugin reads `Data/SKSE/Plugins/ElderSoulsVMWatch.ini` once when the `kDataLoaded` message starts the watch.

| Section and key | Type and parsed default | Effect |
|---|---|---|
| `[Watch] DumpDirectory` | String, empty | Empty uses the SKSE log directory, or the process temporary directory if no log directory exists. |
| `[Watch] WriterBreakpoints` | Boolean, `false` | Enable allocation interception and hardware writer tracking. |
| `[Watch] WaterWatch` | Boolean, `false` | Enable the water lifetime and stale-write hooks. |

The [dev profile builder](https://github.com/jdsmith2816/eldersouls/blob/main/tools/dev/dev_profiles.py#L63) creates the separate `Elder Souls VM Watch (dev)` mod. It sets `DumpDirectory` to the repository's `.scratch/vm-watch/dumps` directory and leaves both optional probes absent, therefore false. There is no shipped release configuration.

## Differences and fixes

This is an original diagnostic tool, not a recreation. No registry entry treats it as a player-facing repair. Detection does not establish that a save is safe or undo a confirmed overwrite.

## Requirements and compatibility

Requires Skyrim 1.6.1170, SKSE 2.2.8, and matching Address Library data. Unsupported runtimes leave the watch inactive because the VM layouts are runtime-specific. Windows DbgHelp writes the dumps.

DevBench is optional for background scanning. Tool extensions need DevBench build 10500 or newer, and notices need build 13400 or newer. DevBench belongs only in development profiles.

WaterWatch and the water material fix support either load order through checked peer hooks. Unrecognized water update or destructor targets refuse WaterWatch installation. Hardware writer breakpoints and synchronous dump writes can disturb timing. Do not use this plugin to judge release performance.

## Maintainer reference

| Source | Responsibility |
|---|---|
| [src/main.cpp](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/vm-watch/src/main.cpp) | Lifecycle, scan scheduling, confirmation, reports, DevBench extension, and writer target selection. |
| [src/Scan.h](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/vm-watch/src/Scan.h) | Runtime-specific VM layouts and checked memory reads. |
| [src/Dump.h](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/vm-watch/src/Dump.h) | Small and full process dumps. |
| [src/WriterWatch.cpp](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/vm-watch/src/WriterWatch.cpp) | Hardware breakpoint enrollment and writer capture. |
| [src/WaterWatch.cpp](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/vm-watch/src/WaterWatch.cpp) | Water lifetime hooks and stale-write reporting. |
| [src/WaterTrack.h](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/vm-watch/src/WaterTrack.h) | Water lifetime bookkeeping. |

The scan runs on its own worker under the VM lock. Writer target selection runs on a separate worker. The constructor callback and water hooks execute inline on the engine caller's thread. Hardware exception capture runs on the thread that writes the watched bytes. DevBench requests execute on the invoking tool path under the diagnostic mutex. This plugin does not use SKSE AddTask to marshal engine work.

| Address Library site on 1.6.1170 | Purpose |
|---|---|
| `104255 + 0x79` | Checked script-object constructor context hook for trap writer targets. |
| `32179 + 0xA04`, `32174 + 0xCFE`, calling `32170` | Observe initial and periodic normals updates. |
| `32210 + 0x10`, `32230 + 0x39`, calling `32182` | Observe LOD and cell water removal. |
| `36601 + 0x56C`, calling `32214` | Observe water-system disable during reset. |
| `32170 + 0x426` | Validate and resolve the water clock read. |
| `TESWaterNormals` vtable slot 0, expected `32254` | Track normals destruction and chain the ownership fix when present. |
| `BSWaterShaderMaterial` vtable slots 0 and 1 | Track material destruction and creation. |
| `TESWaterObject` vtable slot 0 | Track water-object destruction. |

`verify_layout.py` checks the layout constants against save-pass IDs `104882`, `104248`, `104292`, and `104317`, plus lock `13663` and string operation `104677`. These are audit inputs, not additional installed hooks.

From an x64 Visual Studio 2022 developer prompt at the repository root:

```bat
	cmake -S plugins --preset release
	cmake --build plugins/build --target vm-watch
	cmake --install plugins/build/vm-watch --prefix plugins/dist
```

Do not run `plugins/build.cmd`. Serialize builds with `plugins/.build.lock`. There is no release upgrade-manifest entry for VM Watch. Use the [dev profile tooling](https://github.com/jdsmith2816/eldersouls/blob/main/docs/agents/dev-profiles.md) with MO2 closed to install its separate diagnostic mod. Do not invent an `apply.py --only` release target for it.

Build `vm-watch-test`, `vm-watch-writer-test`, and `vm-watch-water-test`. Run the matching executables under `plugins/build/vm-watch`. Run `python plugins/vm-watch/verify_layout.py` against the configured local 1.6.1170 image.

In a disposable session, inspect status, request a scan, and run the copy-based self-test. Confirm its report and dump in `ElderSoulsVMWatch.log` and the configured dump directory. Test WaterWatch separately with both ownership-fix load orders. Keep test dumps and deliberate self-test notices distinct from real findings.
