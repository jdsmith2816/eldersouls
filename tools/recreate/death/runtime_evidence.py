"""Record real DevBench calls, snapshots, log cursors, and frame captures for issue #228.

The log cursor, the failure snapshot, and the stall and hang handling in runtime_tests.py adapt
patterns from bryantmh/tes4skyrim (https://github.com/bryantmh/tes4skyrim) at commit
63c938e5fed1637d14099a5b1688178cfd25d271: tools/live/tes4_cases.py (PapyrusLog),
tools/script/papyrus_tail.py, tools/live/fail_snapshot.py, tools/live/test_instance.py and
tools/live/repeat_case.py. That project's own code is released under the MIT License:

    Copyright (c) bryantmh

    Permission is hereby granted, free of charge, to any person obtaining a copy of this software
    and associated documentation files (the "Software"), to deal in the Software without
    restriction, including without limitation the rights to use, copy, modify, merge, publish,
    distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the
    Software is furnished to do so, subject to the following conditions:

    The above copyright notice and this permission notice shall be included in all copies or
    substantial portions of the Software.

    THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING
    BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND
    NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM,
    DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
    OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import shutil
import sys
import time
import urllib.error
import urllib.request


ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools" / "reconstruct"))
from game_guard import refuse_under_tests  # noqa: E402
from paths import MAIN, game_logs  # noqa: E402

CONTROLLER = "ElderSouls_DeathScript"
QUEST = {"form": "ElderSouls_Death_MainQuest"}
PLAYER = {"form": "0x14"}
PLAYER_BASE = {"form": "0x00000007"}
# The runtime keeps no editor IDs for MISC and REFR records, so these resolve by form ID.
GOLD = {"form": "0x0000000F"}
CONTROLS = ("IsMovementControlsEnabled", "IsFightingControlsEnabled", "IsCamSwitchControlsEnabled",
            "IsLookingControlsEnabled", "IsSneakingControlsEnabled", "IsMenuControlsEnabled",
            "IsActivateControlsEnabled", "IsJournalControlsEnabled")
CONTROLLER_STATE = ("IsInitialized", "GetRespawnPhase", "GetGraveReference", "GetCheckpointReference",
                    "GetCheckpointSource", "GetCheckpointKind", "GetCheckpointDomain", "GetDomainDepth",
                    "GetSleepStartCount", "GetSleepStopCount", "WasLastSleepInterrupted")
NATIVE_STATE = ("IsPlayerRagdollSettled", "IsPlayerTransformationActive", "IsPlayerTransformationReverted",
                "IsGoldOnKillEnabled", "IsSkillTrainingEnabled", "IsGraveGoldEnabled")


GAME_LOGS = game_logs(MAIN)  # Rows run after lane.py launched main, so its selected profile is the running one.
PAPYRUS_LOG = GAME_LOGS / "Logs/Script/Papyrus.0.log"
NATIVE_LOG = GAME_LOGS / "SKSE/ElderSoulsDeath.log"
CRASH_LOGS = GAME_LOGS / "SKSE"  # Crash Logger SSE writes crash-<time>.log here.


def vm(script: str, function: str, target: dict | None = None, args=()) -> tuple[str, dict]:
    request = {"action": "call", "script": script, "function": function, "args": list(args), "timeoutMs": 10000}
    if target is not None:
        request["self"] = target
    return "papyrus", request


# Every read is a query; none changes game state.
SNAPSHOT = {
    "health": ("inspect", {"kind": "health"}),
    "engine": ("inspect", {"kind": "state"}),
    "menus": ("menu", {"action": "list"}),
    "message_box": ("menu", {"action": "describe"}),
    "scene": ("inspect", {"kind": "scene"}),
    "player": ("inspect", {"kind": "player"}),
    "essential": vm("ActorBase", "IsEssential", PLAYER_BASE),
    "bleeding_out": vm("Actor", "IsBleedingOut", PLAYER),
    "swimming": vm("Actor", "IsSwimming", PLAYER),
    "dead": vm("Actor", "IsDead", PLAYER),
    "in_killmove": vm("Actor", "IsInKillMove", PLAYER),
    **{"controls." + name: vm("Game", name) for name in CONTROLS + ("IsFastTravelControlsEnabled",)},
    "quest_stage": vm("Quest", "GetStage", QUEST),
    **{"controller." + name: vm(CONTROLLER, name, QUEST) for name in CONTROLLER_STATE},
    "quest_variables": ("console", {"command": "sqv ElderSouls_Death_MainQuest", "capture": True, "maxLines": 20000}),
    "carried_gold": vm("ObjectReference", "GetItemCount", PLAYER, [GOLD]),
    "ledger": vm("GlobalVariable", "GetValue", {"form": "ElderSouls_Death_PlayerGold"}),
    "killmove": vm("GlobalVariable", "GetValue", {"form": "KillMove"}),
    **{"native." + name: vm("ESDeathNative", name) for name in NATIVE_STATE},
}


def call(tool: str, args: dict, out: Path, label: str, port: int, timeout: float = 90):
    refuse_under_tests(f"DevBench {tool} on port {port}", port)
    request = urllib.request.Request(f"http://127.0.0.1:{port}/api/tool/{tool}",
        data=json.dumps(args).encode(), headers={"Content-Type": "application/json"})
    status = 200
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            result = json.loads(response.read())
    except urllib.error.HTTPError as error:
        with error:
            status, result = error.code, json.loads(error.read())
    out.mkdir(parents=True, exist_ok=True)
    row = {"at": datetime.now(timezone.utc).isoformat(), "label": label,
           "tool": tool, "args": args, "http_status": status, "response": result}
    with (out / "runtime.jsonl").open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(row) + "\n")
    if status != 200:
        raise RuntimeError(json.dumps(result, indent=2))
    return result


def health(port: int, timeout: float = 5) -> dict:
    """DevBench answers this off the main thread, so it reports a starved task queue instead of hanging."""
    refuse_under_tests(f"DevBench health on port {port}", port)
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=timeout) as response:
        return json.loads(response.read())


def retain(result: dict, directory: Path) -> Path:
    """Copy a capture into the evidence directory; DevBench may report a path redirected by the VFS."""
    path = result.get("realPath") or result.get("path")
    if not path or not Path(path).is_file():
        raise ValueError(f"Capture did not produce a file: {result!r}")
    destination = directory / Path(path).name
    directory.mkdir(parents=True, exist_ok=True)
    if Path(path).resolve() != destination.resolve():
        shutil.copyfile(path, destination)
    return destination


def capture_args(label: str, directory: Path, native: bool) -> dict:
    # Evidence frames, never goldens: the effective time scale dips below 1 for seconds after a load or moveto
    # (0.8 at a row's first capture, 0.941 after a fixture moveto, both measured 2026-12-04), and DevBench refuses
    # a capture at any scale but 1 unless told.
    return {"kind": "native" if native else "auto", "excludeUi": False, "checkpointId": label,
            "outDir": str(directory.resolve()), "resolveRealPath": True, "allowTimeScale": True}


def snapshot(out: Path, label: str, port: int, timeout: float = 90, budget: float | None = None) -> dict:
    """Read every SNAPSHOT entry. A failed read is recorded, not raised; reads past the budget are skipped."""
    deadline = None if budget is None else time.monotonic() + budget
    state = {"values": {}, "errors": {}, "skipped": []}
    for name, (tool, args) in SNAPSHOT.items():
        if deadline is not None and time.monotonic() >= deadline:
            state["skipped"].append(name)
            continue
        try:
            response = call(tool, args, out, label + "-" + name, port, timeout)
            state["values"][name] = response.get("returned") if tool == "papyrus" else response
        except Exception as error:
            state["errors"][name] = f"{type(error).__name__}: {error}"
    (out / (label + ".json")).write_text(json.dumps(state, indent=2), encoding="utf-8")
    return state


ALERT = re.compile(r"error|warning", re.IGNORECASE)
NOTEWORTHY = re.compile(r"error|warning|eldersouls", re.IGNORECASE)


def excerpt(lines: list[str]) -> list[str]:
    """Error and warning lines with the stack lines that follow them, plus every ElderSouls line."""
    kept, follow = [], False
    for line in lines:
        if NOTEWORTHY.search(line):
            kept.append(line)
            follow = bool(ALERT.search(line))
        elif follow and (line[:1].isspace() or line.strip() == "stack:"):
            kept.append(line)
        else:
            follow = False
    return kept


class LogCursor:
    """Read only what a game log gains after the cursor opens, restarting when the file shrinks."""

    LIMIT = 2000

    def __init__(self, path: Path, copy: Path, keep_all: bool = False):
        self.path, self.copy, self.keep_all = path, copy, keep_all
        self.offset = path.stat().st_size if path.is_file() else 0
        self.restarts = 0
        self.lines: list[str] = []

    def poll(self) -> bool:
        """Append complete new lines to the copy and the excerpt; True when the log grew."""
        if not self.path.is_file():
            return False
        size = self.path.stat().st_size
        if size < self.offset:
            self.offset, self.restarts = 0, self.restarts + 1
        if size == self.offset:
            return False
        with self.path.open("rb") as stream:
            stream.seek(self.offset)
            data = stream.read(size - self.offset)
        data = data[:data.rfind(b"\n") + 1]  # A partial last line waits for the next poll.
        if not data:
            return False
        self.offset += len(data)
        self.copy.parent.mkdir(parents=True, exist_ok=True)
        with self.copy.open("ab") as stream:
            stream.write(data)
        lines = data.decode("utf-8", "replace").splitlines()
        self.lines += lines if self.keep_all else excerpt(lines)
        return True

    def report(self) -> dict:
        return {"path": str(self.path), "copy": self.copy.name, "restarts": self.restarts,
                "omitted": max(0, len(self.lines) - self.LIMIT), "lines": self.lines[-self.LIMIT:]}


def crash_logs(since: float) -> list[Path]:
    """Crash Logger reports written at or after `since` (a time.time() value)."""
    if not CRASH_LOGS.is_dir():
        return []
    return sorted(path for path in CRASH_LOGS.glob("crash-*.log") if path.stat().st_mtime >= since)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("action", choices=("snapshot", "capture", "call"))
    parser.add_argument("label")
    parser.add_argument("--tool", help="call: DevBench tool name")
    parser.add_argument("--args", default="{}", help="call: exact JSON arguments")
    parser.add_argument("--native", action="store_true", help="capture: explicitly use the vanilla fallback")
    parser.add_argument("--port", type=int, default=8921)
    parser.add_argument("--out", type=Path, default=ROOT / ".scratch/death-fix/runtime")
    args = parser.parse_args()
    if any(character not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_" for character in args.label):
        parser.error("label must contain only letters, numbers, hyphens, or underscores")
    out = args.out.resolve()
    if args.action == "snapshot":
        result = snapshot(out, args.label, args.port)
    elif args.action == "capture":
        result = str(retain(call("capture", capture_args(args.label, out / "screenshots", args.native),
                                 out, args.label, args.port), out / "screenshots"))
    else:
        if not args.tool:
            parser.error("call requires --tool")
        result = call(args.tool, json.loads(args.args), out, args.label, args.port)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
