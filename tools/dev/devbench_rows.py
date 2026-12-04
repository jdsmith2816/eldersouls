"""Shared pieces for scripted in-game rows driven through DevBench's REST API.

Each row logs every call to `runtime.jsonl`, waits only with bounded predicates, tells a slow game from a
hung or crashed one, and writes a failure bundle while the game is still in its failed state. A batch runs
each row in its own process, keeps going after a failure, relaunches the game after a hang, a crash or a load
that never began, and stops when two consecutive rows fail the same way.

The log cursor, the failure snapshot, and the stall and hang handling follow the death runner
(`tools/recreate/death/runtime_tests.py`), which adapts bryantmh/tes4skyrim (MIT; see
`tools/recreate/death/runtime_evidence.py` for the notice and the pinned commit).
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import traceback
from typing import Callable, Iterable
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/reconstruct"))
from paths import MAIN, game_logs, instance_processes  # noqa: E402
from lane import game_queue, game_slot, record as record_timing  # noqa: E402

GAME_LOGS = game_logs(MAIN)  # Rows run after lane.py launched main, so its selected profile is the running one.
PAPYRUS_LOG = GAME_LOGS / "Logs/Script/Papyrus.0.log"
CRASH_LOGS = GAME_LOGS / "SKSE"  # Crash Logger SSE writes crash-<time>.log here.
LANE = [sys.executable, str(ROOT / "tools/dev/lane.py")]
PORT = 8921
STALL_SECONDS = 30  # Quiet time before a stall is reported and the game is probed; a responsive row keeps waiting.
HANG_SECONDS = 60  # How long the main thread may stay unanswered before the row ends as a hang.
PROBE_TIMEOUT = 15
PROBE_INTERVAL = 2
UNSTARTED_RETRIES = 30  # Resends of a call DevBench never started because a load screen held the main thread.
LOAD_BEGIN_SECONDS = 30  # Seconds before a requested load that has not begun is classified as stuck.
PASSING = {"pass", "manual", "not-applicable"}
LOST = {"hang", "crash"}
RELAUNCH = LOST | {"stuck"}  # Verdicts after which the session cannot run another row.
LOADING = re.compile(r"\] Loading game\.\.\.$")  # Papyrus.0.log lines that open and close every save load.
THAWED = re.compile(r"\] VM is thawing\.\.\.$")


def call(tool: str, args: dict, out: Path, label: str, port: int = PORT, timeout: float = 90):
    """One DevBench tool call, appended to out/runtime.jsonl with its HTTP status and response."""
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


def health(port: int = PORT, timeout: float = 5) -> dict:
    """DevBench answers this off the main thread, so it reports a starved task queue instead of hanging."""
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
    return {"kind": "native" if native else "auto", "excludeUi": False, "checkpointId": label,
            "outDir": str(directory.resolve()), "resolveRealPath": True}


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


def reference(value) -> dict:
    """A VM form value, FormID integer or hex string as a DevBench form argument."""
    if isinstance(value, dict):
        for key in ("formId", "form"):
            if key in value:
                return reference(value[key])
    if isinstance(value, int) and not isinstance(value, bool) and value > 0:
        return {"form": f"0x{value:08X}"}
    if isinstance(value, str) and re.fullmatch(r"(?:0x)?[0-9A-Fa-f]{1,8}", value) and int(value, 16):
        return {"form": "0x" + value.removeprefix("0x")}
    raise ValueError(f"Expected a real reference FormID, got {value!r}")


def same(actual, expected) -> bool:
    """Strict equality, except that two VM form values are the same form when their FormIDs match."""
    if isinstance(actual, dict) and isinstance(expected, dict) and "formId" in actual and "formId" in expected:
        return actual["formId"].casefold() == expected["formId"].casefold()
    return type(actual) is type(expected) and actual == expected


class RowTimeout(Exception):
    """A bounded wait expired while the game still answered."""


class LoadStuck(RowTimeout):
    """A save load did not begin within LOAD_BEGIN_SECONDS. The shared runner stops on two identical failures;
    otherwise it calls the supplied restart callback before the next item, or stops if none was supplied."""


class NotApplicable(Exception):
    """The list cannot produce the row's state."""


class GameLost(Exception):
    """The game's main thread stopped answering (hang) or its process exited (crash)."""

    def __init__(self, verdict, probe):
        super().__init__(f"{verdict}: " + "; ".join(probe["attempts"][-1:]))
        self.verdict, self.probe = verdict, probe


class Row:
    """One row's DevBench session: logged calls, bounded waits, and hang or crash verdicts."""

    def __init__(self, name: str, out: Path, port: int = PORT, native: bool = False,
                 logs: Iterable[tuple[Path, bool]] = ((PAPYRUS_LOG, False),)):
        self.name, self.out, self.port, self.native = name, out, port, native
        self.assertions, self.stalls, self.samples = [], [], []
        self.capture_index = 0
        self.admitted = False
        self.last_step = None
        self.out.mkdir(parents=True, exist_ok=False)
        self.started = time.time()
        self.cursors = [LogCursor(path, out / ("log-" + path.name), keep_all) for path, keep_all in logs]

    def poll_logs(self) -> bool:
        return any([cursor.poll() for cursor in self.cursors])

    def game_running(self) -> bool:
        return any(process["Name"].casefold() == "skyrimse.exe" for process in instance_processes(ROOT / "MO2"))

    def probe(self):
        """Tell a slow row from a lost game: 'responsive', 'hang', or 'crash', with the evidence."""
        result = {"at": datetime.now(timezone.utc).isoformat(), "attempts": []}
        deadline = time.monotonic() + HANG_SECONDS
        while True:
            try:
                result["frame"] = call("inspect", {"kind": "state"}, self.out, "probe", self.port, PROBE_TIMEOUT).get("frame")
                return "responsive", result
            except Exception as error:
                result["attempts"].append(f"{type(error).__name__}: {error}"[:500])
            if not self.game_running():
                return "crash", result
            if time.monotonic() >= deadline:
                try:
                    result["health"] = health(self.port)
                except Exception as error:
                    result["health"] = f"{type(error).__name__}: {error}"
                return "hang", result
            time.sleep(PROBE_INTERVAL)

    def invoke(self, tool: str, args: dict, label: str) -> dict:
        for attempt in range(UNSTARTED_RETRIES + 1):
            try:
                result = call(tool, args, self.out, label, self.port)
                break
            except Exception as error:
                verdict, probe = self.probe()
                if verdict != "responsive":
                    raise GameLost(verdict, probe) from error
                # DevBench abandons a main-thread task that a load screen kept from starting; it never ran, so resend it.
                if "abandoned before entry" not in str(error) or attempt == UNSTARTED_RETRIES:
                    raise
        if not isinstance(result, dict) or result.get("ok") is False or result.get("error"):
            raise RuntimeError(f"{tool} failed: {result!r}")
        self.admitted = True
        self.last_step = {"label": label, "tool": tool, "at": datetime.now(timezone.utc).isoformat()}
        return result

    def papyrus(self, script: str, function: str, args=(), target: dict | None = None):
        request = {"action": "call", "script": script, "function": function, "args": list(args), "timeoutMs": 10000}
        if target is not None:
            request["self"] = target
        result = self.invoke("papyrus", request, script + "." + function)
        if not result.get("called") or "returned" not in result or "returnedType" not in result:
            raise RuntimeError(f"Incomplete VM response: {result!r}")
        return result["returned"]

    def gfx(self, op: str, path: str, menu: str = "HUD Menu", **fields):
        """One Scaleform read, write or call; returns the value."""
        return self.invoke("gfx", {"op": op, "menu": menu, "path": path, **fields}, f"gfx-{op} {path}").get("value")

    def check(self, name: str, actual, expected):
        passed = same(actual, expected)
        self.assertions.append({"name": name, "actual": actual, "expected": expected, "passed": passed})
        if not passed:
            raise AssertionError(f"{name}: expected {expected!r}, got {actual!r}")

    def until(self, name: str, predicate: Callable, timeout: float = 90, interval: float = 0.1):
        deadline = time.monotonic() + timeout
        quiet_since = time.monotonic()
        while time.monotonic() < deadline:
            result = predicate()
            if result:
                return result
            if self.poll_logs():
                quiet_since = time.monotonic()
            elif time.monotonic() - quiet_since >= STALL_SECONDS:
                verdict, probe = self.probe()
                self.stalls.append(dict(probe, step=name, quiet_seconds=round(time.monotonic() - quiet_since, 1), verdict=verdict))
                print(f"ROW STALLED in {name!r}: quiet for {STALL_SECONDS} s; game {verdict}", file=sys.stderr, flush=True)
                if verdict != "responsive":
                    raise GameLost(verdict, probe)
                quiet_since = time.monotonic()
            time.sleep(interval)
        raise RowTimeout(name)

    def menus(self) -> list[str]:
        result = self.invoke("menu", {"action": "list"}, "menus")
        if not isinstance(result.get("openMenus"), list):
            raise ValueError(result)
        return result["openMenus"]

    def loaded(self) -> bool:
        return self.invoke("inspect", {"kind": "state"}, "load-state").get("playerLoaded") is True \
            and not {"Loading Menu", "Main Menu"} & set(self.menus())

    def load_save(self, save: str, instance: Path = MAIN, timeout: float = 180) -> float:
        """Load `save` through DevBench and wait until the player is loaded in it; returns the seconds from the
        request. In a session, first wait for the load to begin: the loading menu opens, or, for a load into the cell
        the player already stands in, Papyrus logs "Loading game...". That load can finish inside the fade with no
        loading menu and playerLoaded never false, so it ends at "VM is thawing...". A load that has not begun after
        LOAD_BEGIN_SECONDS raises LoadStuck. Records the load for `lane.py timings` under `instance`'s latest launch."""
        from_menu = "Main Menu" in self.menus()
        log = LogCursor(game_logs(instance) / "Logs/Script/Papyrus.0.log", self.out / f"log-load-{save}.log", keep_all=True)
        unloaded = from_menu

        def logged(pattern: re.Pattern) -> bool:
            log.poll()
            return any(pattern.search(line) for line in log.lines)

        def began() -> bool:
            nonlocal unloaded
            unloaded = unloaded or not self.loaded()
            return unloaded or logged(LOADING)

        started = time.time()
        self.invoke("game", {"action": "load", "name": save}, "load " + save)
        if not from_menu:
            try:
                self.until(f"The load of {save} did not begin", began, timeout=LOAD_BEGIN_SECONDS)
            except RowTimeout as error:
                raise LoadStuck(str(error)) from None
        self.until(f"{save} did not load", lambda: self.loaded() and (unloaded or logged(THAWED)), timeout=timeout, interval=0.25)
        seconds = round(time.time() - started, 1)
        record_timing(instance, "load", started, save=save, seconds=seconds, from_menu=from_menu, row=self.name)
        return seconds

    def capture(self, label: str) -> Path:
        self.capture_index += 1
        label = f"{self.capture_index:04d}-{label}"
        directory = self.out / "screenshots"
        return retain(self.invoke("capture", capture_args(label, directory, self.native), label), directory)

    def resolve(self, identity: str) -> dict:
        """'Plugin.esp:LOCALID' as a runtime form, independent of the plugin's load-order index."""
        plugin, local = identity.rsplit(":", 1)
        return reference(self.papyrus("Game", "GetFormFromFile", [int(local, 16), plugin]))

    def snapshot(self, path: Path) -> dict:
        """Generic state for a failure bundle; a failed read is recorded, not raised."""
        state = {"values": {}, "errors": {}}
        for name, (tool, args) in {"health": ("inspect", {"kind": "health"}), "engine": ("inspect", {"kind": "state"}),
                                   "menus": ("menu", {"action": "list"}), "message_box": ("menu", {"action": "describe"}),
                                   "player": ("inspect", {"kind": "player"})}.items():
            try:
                state["values"][name] = call(tool, args, path, "state-" + name, self.port, PROBE_TIMEOUT)
            except Exception as error:
                state["errors"][name] = f"{type(error).__name__}: {error}"
        return state

    def bundle(self, result: dict, root: Path) -> Path:
        """Write the failure evidence while the game is still in its failed state, before teardown."""
        path = root / f"{self.name}-{self.out.name}"
        path.mkdir(parents=True, exist_ok=False)
        bundle = {key: result.get(key) for key in ("row", "status", "error", "traceback", "probe")}
        bundle.update(row_output=str(self.out), last_step=self.last_step, stalls=self.stalls,
                      last_passed_assertion=next((item for item in reversed(self.assertions) if item["passed"]), None),
                      failed_assertion=next((item for item in reversed(self.assertions) if not item["passed"]), None))
        if self.admitted and result["status"] not in LOST:
            try:
                capture = call("capture", capture_args("failure", path, self.native), path, "failure-screenshot", self.port, PROBE_TIMEOUT)
                bundle["screenshot"] = retain(capture, path).name
            except Exception as error:
                bundle["screenshot"] = f"{type(error).__name__}: {error}"
            bundle["state"] = self.snapshot(path)
        else:
            bundle["state"] = "not read: " + ("the game no longer answers" if result["status"] in LOST else "the game was not admitted")
        for cursor in self.cursors:
            if cursor.copy.is_file():
                (path / "logs").mkdir(exist_ok=True)
                shutil.copyfile(cursor.copy, path / "logs" / cursor.copy.name)
        bundle["logs"] = [cursor.report() for cursor in self.cursors]
        crashes = crash_logs(self.started)
        for crash in crashes:
            (path / "crash").mkdir(exist_ok=True)
            shutil.copyfile(crash, path / "crash" / crash.name)
        bundle["crash_logs"] = [crash.name for crash in crashes]
        (path / "bundle.json").write_text(json.dumps(bundle, indent=2), encoding="utf-8")
        return path


def run_row(row: Row, execute: Callable[[Row], dict | None], failures: Path) -> dict:
    """Run `execute(row)`, classify the outcome, bundle a failure, and write result.json.

    `execute` may return fields to merge into the result, such as {"status": "manual", "reason": ...}."""
    clock = time.monotonic()
    result = {"row": row.name, "status": "fail", "started": datetime.now(timezone.utc).isoformat()}
    try:
        result.update(status="pass")
        result.update(execute(row) or {})
    except NotApplicable as error:
        result.update(status="not-applicable", reason=str(error))
    except GameLost as error:
        result.update(status=error.verdict, error=str(error), probe=error.probe, traceback=traceback.format_exc())
    except LoadStuck as error:
        result.update(status="stuck", error=f"Load stuck: {error}", traceback=traceback.format_exc())
    except RowTimeout as error:
        result.update(status="timeout", error=f"Timed out: {error}", traceback=traceback.format_exc())
    except Exception as error:
        result.update(status="fail", error=str(error), traceback=traceback.format_exc())
    row.poll_logs()
    if result["status"] not in PASSING:
        result["bundle"] = str(row.bundle(result, failures))
    if row.admitted and result["status"] not in LOST:
        try:
            row.invoke("input", {"action": "releaseAll"}, "row-cleanup")
        except Exception as error:
            result["cleanup_error"] = str(error)
            if result["status"] in PASSING:
                result["status"] = error.verdict if isinstance(error, GameLost) else "fail"
                result["bundle"] = str(row.bundle(result, failures))
    row.poll_logs()
    result.update(assertions=row.assertions, samples=row.samples, stalls=row.stalls, last_step=row.last_step,
                  logs=[cursor.report() for cursor in row.cursors],
                  crash_logs=[str(path) for path in crash_logs(row.started)])
    result["finished"] = datetime.now(timezone.utc).isoformat()
    result["duration_seconds"] = round(time.monotonic() - clock, 1)
    result["result"] = str(row.out / "result.json")
    (row.out / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def lane(*arguments: str, timeout: float = 900) -> subprocess.CompletedProcess:
    """Run tools/dev/lane.py; raise with its output when it fails."""
    process = subprocess.run(LANE + list(arguments), capture_output=True, text=True, timeout=timeout)
    if process.returncode:
        raise RuntimeError(f"lane.py {subprocess.list2cmdline(arguments)} exited {process.returncode}: {process.stdout}{process.stderr}")
    return process


def close_game() -> None:
    lane("launch", "main", "--close")


def require_slot(who: str, target: Path = MAIN) -> None:
    """Refuse unless `who` holds `target`'s game slot. lane.py launches through an empty queue without a claim, and a
    batch that launched that way would hold the game outside the queue."""
    slot = game_slot(target)
    with game_queue() as entries:
        held = any(entry["who"] == who and entry["slot"] == slot and entry["held"] for entry in entries)
    if not held:
        raise RuntimeError(f"{who} does not hold the {slot} game slot; claim it first: python tools\\dev\\lane.py claim "
                           f"{'main' if target == MAIN else target.name} --who {who} --wait")


def launch(profile: str, who: str, doing: str = "DevBench rows", wait: str = "menu", timeout: float = 600) -> None:
    """Start the game through MO2 as `who`, which must hold the slot, and wait for `wait` (menu, loaded or ready)
    with lane.py's verdicts."""
    require_slot(who)
    lane("launch", "main", "--profile", profile, "--exe", "SKSE", "--who", who, "--doing", doing,
         "--wait", wait, "--timeout", str(timeout), timeout=timeout + 120)


def relaunch(profile: str, who: str) -> None:
    """Close the lost game and its MO2, keeping `who`'s slot, start them again, and wait for the main menu."""
    close_game()
    launch(profile, who, "DevBench rows: fresh launch after a lost session")


def write_summary(folder: Path, rows: list[dict], stopped: str | None) -> None:
    (folder / "summary.json").write_text(json.dumps({"rows": rows, "stopped": stopped}, indent=2), encoding="utf-8")
    lines = ["| Row | Verdict | Duration (s) | Bundle |", "|---|---|---|---|"]
    lines += [f"| {row['item']} | {row['verdict']} | {row['duration_seconds']} | {row['bundle'] or ''} |" for row in rows]
    if stopped:
        lines += ["", stopped]
    (folder / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def failure_signature(record: dict) -> str | None:
    """What a failed item ended on, with numbers masked, so one harness fault matches across rows; None when it
    passed. The rule is the death runner's (tools/recreate/death/runtime_tests.py)."""
    if record["verdict"] in PASSING:
        return None
    path = Path(record["result"]) if record.get("result") else None
    result = json.loads(path.read_text(encoding="utf-8")) if path and path.is_file() else {}
    text = f"{result.get('error') or record.get('note') or ''} at {(result.get('last_step') or {}).get('label')}"
    return record["verdict"] + ": " + re.sub(r"0x[0-9A-Fa-f]+|\d+(?:\.\d+)?", "#", text)[:300]


def run_batch(items: list[str], command: Callable[[str], list[str]], folder: Path, row_timeout: float,
              restart: Callable[[], None] | None, prepare: Callable[[str], None] | None = None) -> bool:
    """Run each item in its own process; the process prints its result JSON with `status`, `bundle` and `result`.

    Continues after failures, except that two consecutive items failing the same way stop the batch: a shared fault
    (harness, session, fixture) would fail every later item too. After a hang, a crash or a load that never began it
    calls `restart` (None stops the batch instead). `prepare(item)` runs before each item, for example to change the
    game's resolution."""
    folder.mkdir(parents=True)
    rows, stopped, last = [], None, None
    for index, item in enumerate(items):
        clock = time.monotonic()
        record = {"item": item, "verdict": "fail", "bundle": None, "result": None}
        process = None
        try:
            if prepare:
                prepare(item)
            process = subprocess.run(command(item), capture_output=True, text=True, timeout=row_timeout)
            report = json.loads(process.stdout)
            record.update(verdict=report["status"], bundle=report.get("bundle"), result=report["result"])
        except subprocess.TimeoutExpired:
            record.update(verdict="timeout", note=f"The row process exceeded {row_timeout:g} s and was stopped")
        except (ValueError, KeyError) as error:
            record["note"] = f"The row process reported no result ({error}): {process.stderr[-2000:] if process else ''}"
        except RuntimeError as error:
            record.update(verdict="setup", note=str(error)[-2000:])
        record["duration_seconds"] = round(time.monotonic() - clock, 1)
        rows.append(record)
        print(f"{item}: {record['verdict']} ({record['duration_seconds']} s)", flush=True)
        signature = failure_signature(record)
        if record["verdict"] == "setup":
            stopped = f"Setup failed before {item}; resume with --from {item}"
        elif signature and signature == last:
            stopped = f"{items[index - 1]} and {item} failed the same way ({signature}); resume with --from {item}"
        elif record["verdict"] in RELAUNCH and index + 1 < len(items):
            if restart is None:
                stopped = f"Stopped after a {record['verdict']}; resume with --from {items[index + 1]}"
            else:
                try:
                    restart()
                except Exception as error:
                    stopped = f"Relaunch failed ({error}); resume with --from {items[index + 1]}"
        last = signature
        write_summary(folder, rows, stopped)
        if stopped:
            break
    write_summary(folder, rows, stopped)
    print(f"Summary: {folder / 'summary.md'}", flush=True)
    return all(row["verdict"] in PASSING for row in rows) and not stopped
