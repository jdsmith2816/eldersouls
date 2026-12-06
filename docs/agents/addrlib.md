# Native plugins and the Address Library

Read this guide before you build a plugin in `plugins\`, change an Address Library ID, or disassemble the game. `AGENTS.md` holds the rules that apply to every task.

## Build

- Check NG runtime-dependent base calls and upcasts before plugin builds: `python tools\re\ng_abi_lint.py [plugin-dir ...]` (exit 1 on a hit; use the suggested `As...()` accessor). The lint also rejects null VM arguments to relocated Papyrus natives; pass `RE::BSScript::Internal::VirtualMachine::GetSingleton()` and stack ID `0` when the caller has no Papyrus stack. Run the lint fixtures with `python tools\re\ng_abi_lint.py --self-test`; print the header-derived base/accessor list with `--list-bases`.
- Build every SKSE plugin: `plugins\build.cmd [--target <name>]` (configures, builds, installs to `plugins\dist\<plugin>\SKSE\Plugins`). Concurrent builds serialize with `flock plugins\.build.lock`.

## Address Library

- Audit every Address Library pair, patch byte row and call-site table in `plugins\*\src`: `python tools\re\audit_ids.py [plugin-dir ...]` (exit 1 on a mismatch; run after any address change). Every run also scans `plugins\common\include` and `plugins\common\src`, even when selecting one plugin. AE-only `REL::ID` relocations require an `es-audit: ae-only <id>+<offset> calls <target-id>` annotation; the audit checks the call opcode and target in the 1.6.1170 image. Run its fixtures with `--self-test`.
- Map one 1.5.97 Address Library ID to 1.6.1170: `python tools\re\addrlib.py <seId>[+offset] ...`. Both tools read `.scratch\re`: local copies of both executables (the 1.6.1170 exe is the Steam 1.7.104 exe patched with Runtime Swapper's `0032_SkyrimSE.exe_forward.hdiff` via `hpatchz`) and the 1.6.1170 Address Library database `runtime1170\versionlib-1-6-1170-0.bin`.
