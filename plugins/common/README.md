# Shared native headers

This directory provides headers used by Elder Souls native plugins. It is not an installable player mod and produces no shared runtime DLL.

## Origin

These helpers keep the native plugins' include setup, main-loop dispatch, and water-hook checks consistent.

## Behavior and source layout

| Header | Provides | Consumers |
|---|---|---|
| [include/PCH.h](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/common/include/PCH.h) | CommonLib Skyrim and SKSE includes, basic standard types, string literals, and the `logger` alias. | Every target created with `es_add_plugin`, plus explicit test and probe targets that select this precompiled header. |
| [include/MainThreadQueue.h](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/common/include/MainThreadQueue.h) | `ES::MainThreadQueue<T>` and `ES::InstallMainUpdate`. | [Death](../elder-souls-death/README.md), [Simple Lock-On](../simple-lockon/README.md), [BackStab and Parry](../zxlice-backstab-parry/README.md), [hitStop](../zxlice-hitstop/README.md), and the queue probes. |
| [include/WaterHookTarget.h](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/common/include/WaterHookTarget.h) | Loaded-module bounds, checked process-memory reads, direct-call decoding, and validation of engine or known-peer targets. | [Water material fix](../water-material-fix/README.md), [VM Watch](../vm-watch/README.md), and the ownership test. |

## Configuration

The headers read no configuration files. Each consuming plugin owns its own settings, trampoline allocation, lifecycle, and install policy.

## Requirements and compatibility

The plugins target Skyrim 1.6.1170 with SKSE 2.2.8 and matching Address Library data. The helpers use CommonLibSSE-NG. `WaterHookTarget.h` uses Windows memory and module APIs. `MainThreadQueue.h` uses Xbyak and an SKSE trampoline.

## Maintainer reference

### Main-loop queue and thread ownership

SKSE `AddTask` is not proof of main-thread execution. Engine work queued there can run on job threads. Plugins that require main-thread engine access push a value into `MainThreadQueue` and drain it from the main-loop callback instead.

`Push` locks the pending vector and moves the request into it. `Drain` swaps pending requests into a batch under the lock, then invokes the consumer without the lock. Requests pushed during consumption remain pending for the next drain. `Discard` removes pending requests without consuming them. It does not cancel an already draining batch.

Only the owning main-loop consumer should call `Drain`. The batch is not protected against concurrent drains. Keep queued values safe to transfer across threads. A queue does not make captured engine pointers safe across unloads. The consuming plugin must reject stale requests and apply its own pause or lifecycle rules.

`InstallMainUpdate` patches Address Library ID `36564 + 0x3E` on 1.6.1170. The retained 1.5.97 pair is `35565 + 0x1E`. It requires a five-byte call opcode, saves volatile registers and flags, calls the supplied callback, and chains the previous call destination. The callback runs in the main update path. Multiple DLLs can therefore chain this same site without treating an earlier trampoline as the original engine address. Each consumer must allocate enough trampoline space before installation and handle a false return.

### Water hook validation

`CallTarget` decodes an `E8` relative call. `FunctionTarget` accepts the exact expected engine target, or a committed executable address inside the explicitly named peer module. `CheckedTarget` also recognizes SKSE's fourteen-byte `FF 25` relay to that peer. It does not accept arbitrary hooks or arbitrary executable modules.

These helpers inspect memory on the caller's thread. They install no hook and create no worker themselves. The water plugins supply their audited call sites and peer DLL names.

### Build and verification

From an x64 Visual Studio 2022 developer prompt at the repository root:

```bat
	cmake -S plugins --preset release
	cmake --build plugins/build --target es-queue-probe-a es-queue-probe-b
```

The two [probe targets](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/common/CMakeLists.txt) are excluded from the default build. Their [source](https://github.com/jdsmith2816/eldersouls/blob/main/plugins/common/tests/MainThreadQueueProbe.cpp) pushes a request from a worker and logs producer and consumer thread IDs when the main update drains it.

In a disposable development profile, load both probe DLLs and verify that both log value `42` on the same main-loop consumer thread, distinct from their producers. Reverse load order when changing the chain stub. Never ship either probe.

For water-target validation, build `water-material-fix-test` and run `plugins/build/water-material-fix/water-material-fix-test.exe`. Rebuild affected consumers after a header change and use their README verification rows.

Do not run `plugins/build.cmd`. Serialize builds with `plugins/.build.lock`. There is no common-header distribution folder or `apply.py --only` manifest target. Install only the rebuilt consuming plugin with MO2 closed, through that plugin's documented installer.
