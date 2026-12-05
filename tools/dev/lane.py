"""Full-copy portable MO2 lanes with isolated, non-activating Explorer launches."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import socket
import stat
import subprocess
import sys
import time
import tomllib
import urllib.error
import urllib.request
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "reconstruct"))
sys.path.append(str(Path(__file__).resolve().parents[1] / "upgrade"))  # creation_kit, imported when an instance moves
from paths import ROOT, game_logs, instance_path, instance_processes, selected_profile  # noqa: E402
from game_guard import refuse_under_tests  # noqa: E402
import game_guard  # noqa: E402
import flat  # noqa: E402
from dev_profiles import WINDOW_MOD  # noqa: E402

LANES = ROOT / "lanes"
MAIN = ROOT / "MO2"
SHARED = MAIN / "downloads"
EXCLUDED = {"downloads", "crashdumps", "logs", "webcache"}
CONFIG = Path("mods/DevBench (dev only)/SKSE/Plugins/devbench/config.json")
POLL = 1.0  # seconds between process-list and DevBench checks
STARTUP = 30.0  # seconds for MO2 or Skyrim to appear after Explorer runs the launch script
STATUS = ROOT / ".scratch" / "ingame-status.txt"
IDLE = "idle: no agent in game"
TIMINGS = ROOT / ".scratch" / "launch-timings.jsonl"
QUEUE = SHARED_QUEUE = ROOT / ".scratch" / "game-queue.json"
QUEUE_LOG = ROOT / ".scratch" / "game-queue.log"
SYNC_LOG = ROOT / ".scratch" / "lane-sync.log"
DEFAULT_ROLE = "classic"  # the list an instance holds when lane.toml records no `role`; the 1.5.3 list is "original"
STALE = 15 * 60  # seconds without a heartbeat before `claim --force` may take a claim whose game is gone
MENU_IDLE = 5 * 60  # seconds of observed main-menu state before queue flags a game
GAME_IDLE = 3 * 60  # seconds of observed loaded state with no main-thread tool before queue flags a game
CLAIM_POLL = 5.0  # seconds between `claim --wait` checks
CLAIM_CODES = """exit codes:
  0  WHO holds the instance's game slot
  1  bad instance, or --force found nothing it may take ahead of WHO
  3  queued: another agent holds the slot or is ahead of WHO, or a game runs there unclaimed"""
YIELD_CODES = """exit codes:
  0  keep: WHO holds the slot and need not give way
  1  bad instance, or WHO does not hold the slot
  3  yield: WHO holds at idle priority and a normal claim waits for the same slot; release at the next batch boundary"""
PHASES = ("mo2", "game", "devbench", "menu", "loaded")  # what `wait` sees arrive after a launch, in order
GOALS = {
    "ready": lambda loaded, menus: True,
    "menu": lambda loaded, menus: "Main Menu" in menus,
    "loaded": lambda loaded, menus: loaded and not menus & {"Loading Menu", "Main Menu"},
}
WAIT_CODES = """exit codes:
  0  the game reached the requested state
  1  bad instance or DevBench config
  2  timeout: Skyrim is not running yet, or DevBench answers but the state was not reached
  3  crashed or exited: the game process ended; prints the newest crash log written since the launch
  4  unresponsive: SkyrimSE.exe is alive but DevBench did not answer at the timeout"""


def lane_path(name: str) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", name) or name.upper() in {
        "CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))
    }:
        raise ValueError("Lane names must contain only letters, digits, underscores and hyphens.")
    return LANES / name


def instance(value: str) -> Path:
    path = Path(value)
    if value.casefold() == "mo2":
        return MAIN
    if len(path.parts) == 1 and not path.is_absolute():
        candidate = ROOT / path
        if (candidate / "ModOrganizer.ini").is_file():
            return candidate.resolve()
        return lane_path(value)
    return (ROOT / path).resolve()


def require_instance(path: Path) -> None:
    if not (path / "ModOrganizer.ini").is_file() or not (path / "ModOrganizer.exe").is_file():
        raise ValueError(f"Not a portable MO2 instance: {path}")
    if path.is_symlink() or path.stat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError(f"Instance cannot be a junction or symlink: {path}")


def require_closed(*instances: Path) -> None:
    for target in instances:
        if instance_processes(target):
            raise ValueError(f"Close ModOrganizer.exe and SkyrimSE.exe in {target} first (or run with permission to read their paths).")


def metadata(path: Path) -> dict:
    return tomllib.loads((path / "lane.toml").read_text(encoding="utf-8"))


def role(target: Path) -> str:
    """The list an instance holds, from its lane.toml; MO2 records none and holds Classic."""
    return metadata(target).get("role", DEFAULT_ROLE) if (target / "lane.toml").is_file() else DEFAULT_ROLE


def game_folder(target: Path) -> Path:
    return target / flat.GAME if flat.is_flat(target) else instance_path(target, "gamePath", target / "Stock Game")


def game_processes(target: Path, processes: list[dict], since: float | None) -> list[dict]:
    """Resolve live Skyrim processes by the instance's executable and launch time, newest first."""
    executable = (game_folder(target) / "SkyrimSE.exe").resolve()
    if not executable.is_relative_to(target.resolve()):
        return []
    games = []
    for process in processes:
        path = process.get("ExecutablePath")
        if (process["Name"].casefold() != "skyrimse.exe" or not path
                or Path(path).resolve() != executable):
            continue
        created = process_created(process["ProcessId"])
        if created is not None and (since is None or created >= since):
            games.append((created, process))
    return [process for _, process in sorted(games, key=lambda item: item[0], reverse=True)]


def runtime(target: Path) -> str | None:
    """The game version an instance runs, such as 1.6.1170, from its SkyrimSE.exe's FileVersion string (1.5.97's
    fixed version block reads 1.0.0); None when it has none."""
    import ctypes
    version = ctypes.windll.version
    exe = str(game_folder(target) / "SkyrimSE.exe")
    size = version.GetFileVersionInfoSizeW(exe, None)
    block = ctypes.create_string_buffer(size)
    if not size or not version.GetFileVersionInfoW(exe, 0, size, block):
        return None
    pointer, length = ctypes.c_void_p(), ctypes.c_uint()
    if not version.VerQueryValueW(block, r"\VarFileInfo\Translation", ctypes.byref(pointer), ctypes.byref(length)):
        return None
    language, codepage = ctypes.cast(pointer, ctypes.POINTER(ctypes.c_uint16))[:2]
    if not version.VerQueryValueW(block, rf"\StringFileInfo\{language:04x}{codepage:04x}\FileVersion",
                                  ctypes.byref(pointer), ctypes.byref(length)):
        return None
    text = ctypes.wstring_at(pointer, length.value).rstrip("\0")
    match = re.match(r"\s*(\d+)[.,]\s*(\d+)[.,]\s*(\d+)", text)
    return ".".join(match.groups()) if match else None


def sync_refusal(target: Path, data: dict, source: Path) -> str | None:
    """Why mirroring `source` over the lane would destroy something, or None: the lane is a reference, or it holds
    another list or runtime than the source."""
    if data.get("reference"):
        return f"{target.name} is a reference lane"
    if role(source) != data.get("role", DEFAULT_ROLE):
        return f"{target.name} holds the {data.get('role', DEFAULT_ROLE)} list and {source} the {role(source)} list"
    have, want = runtime(target), runtime(source)
    if have and want and have != want:
        return f"{target.name} runs {have} and {source} runs {want}"
    return None


def save_metadata(path: Path, data: dict) -> None:
    text = "".join(f"{key} = {json.dumps(value, ensure_ascii=False)}\n" for key, value in data.items())
    pending = path / "lane.toml.tmp"
    pending.write_text(text, encoding="utf-8")
    pending.replace(path / "lane.toml")


@contextmanager
def file_lock(path: Path):
    import msvcrt
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as lock:
        lock.write(b"\0")
        lock.flush()
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        try:
            yield
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


def reserve_port(path: Path, source: Path, wanted: int | None = None, extra: dict | None = None) -> dict:
    with file_lock(LANES / ".port.lock"):
        used = set()
        for other in [MAIN, *sorted(LANES.iterdir())]:
            if (other / "lane.toml").is_file():
                used.add(metadata(other)["port"])
            if (other / CONFIG).is_file():
                used.add(json.loads((other / CONFIG).read_text(encoding="utf-8-sig")).get("port", 8920))
        for port in (range(wanted, wanted + 1) if wanted else range(8920, 65536)):
            if port in used:
                continue
            with socket.socket() as probe:
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                try:
                    probe.bind(("127.0.0.1", port))
                except OSError:
                    continue
            data = {"source": str(source), "port": port, "last_sync": "", "size_bytes": 0, **(extra or {})}
            path.mkdir()
            save_metadata(path, data)
            return data
    raise ValueError(f"DevBench port {wanted} is in use or reserved." if wanted else "No free DevBench port at or above 8920.")


def files(path: Path):
    for folder, dirs, names in os.walk(path, followlinks=False):
        dirs[:] = [name for name in dirs if name.casefold() not in EXCLUDED
                   and not (Path(folder) / name).stat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT]
        for name in names:
            file = Path(folder) / name
            if not file.is_symlink():
                yield file


def path_pattern(path: Path) -> re.Pattern:
    parts = re.split(r"[/\\]+", str(path).rstrip("/\\"))
    return re.compile(r"(?<![\w])" + r"[/\\]+".join(re.escape(part) for part in parts)
                      + r"(?=$|[/\\\s\"')},;])", re.IGNORECASE)


def replace_path(text: str, source: Path, destination: Path) -> str:
    def replacement(match: re.Match) -> str:
        old = match.group()
        separator = "\\\\" if "\\\\" in old else "\\" if "\\" in old else "/"
        return str(destination).replace("\\", separator).replace("/", separator)
    return path_pattern(source).sub(replacement, text)


def read_text(path: Path) -> tuple[str, str]:
    raw = path.read_bytes()
    encoding = "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-8"
    try:
        return raw.decode(encoding), encoding
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="surrogateescape"), "cp1252"


def rewrite(target: Path, source: Path, downloads: Path) -> tuple[int, int]:
    count = size = 0
    for path in files(target):
        if path.suffix.casefold() in {".ini", ".json", ".toml", ".txt"} and path.name != "lane.toml":
            text, encoding = read_text(path)
            # Protect downloads before replacing the instance prefix, including references outside MO2's ini.
            token = "__ES_SHARED_DOWNLOADS_" + uuid.uuid4().hex + "__"
            new = path_pattern(source / "downloads").sub(token, text)
            new = replace_path(new, source, target)
            escaped = json.dumps(str(downloads), ensure_ascii=False)[1:-1] if path.suffix.casefold() == ".json" else downloads.as_posix()
            new = new.replace(token, escaped)
            replacement = json.dumps(str(target), ensure_ascii=False)[1:-1] if path.suffix.casefold() == ".json" else target.as_posix()
            new = new.replace("{MO2}", replacement)
            if path == target / "ModOrganizer.ini":
                value = downloads.as_posix()
                if re.search(r"^download_directory=", new, re.MULTILINE):
                    new = re.sub(r"^download_directory=[^\r\n]*", lambda _: f"download_directory={value}", new, flags=re.MULTILINE)
                else:
                    new = new.replace("[Settings]", f"[Settings]\ndownload_directory={value}", 1)
                    if "[Settings]" not in new:
                        new += f"\n[Settings]\ndownload_directory={value}\n"
            if new != text:
                path.write_bytes(new.encode(encoding, errors="surrogateescape"))
                count += 1
                print(f"rewrite   {path.relative_to(target)}", flush=True)
        size += path.stat().st_size
    return count, size


def mirror(target: Path, data: dict) -> None:
    source = Path(data["source"])
    require_instance(source)
    if target == source or target.is_relative_to(source) or source.is_relative_to(target):
        raise ValueError("Source and destination must be separate instance folders.")
    require_closed(target)
    downloads = instance_path(source, "download_directory", SHARED)
    data["last_sync"] = ""
    save_metadata(target, data)
    start = time.perf_counter()
    command = ["robocopy.exe", str(source), str(target), "/MIR", "/MT:32", "/R:1", "/W:1", "/NFL", "/NDL", "/XJ",
               "/XD", "downloads", "crashDumps", "logs", "webcache",
               "/XF", "lane.toml", "lane.toml.tmp"]
    result = subprocess.run(command, check=False)
    if result.returncode >= 8:
        raise ValueError(f"Robocopy failed with exit code {result.returncode}; lane is incomplete. Retry sync.")
    changed, size = rewrite(target, source, downloads)
    for relative in (CONFIG, Path("overwrite/SKSE/Plugins/devbench/runtime.json")):
        config = target / relative
        if relative != CONFIG and not config.exists():
            continue
        settings = json.loads(config.read_text(encoding="utf-8-sig"))
        settings["port"] = data["port"]
        config.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
    data.update(last_sync=datetime.now(timezone.utc).isoformat(), size_bytes=size)
    save_metadata(target, data)
    print(f"Synced {target.name}: {time.perf_counter() - start:.2f} s, {size:,} bytes, "
          f"{changed} rewritten files, DevBench port {data['port']}", flush=True)


def relocate(moves: dict[Path, Path]) -> None:
    """After instance folders move, repoint recorded sources, editor deployment records and GPU preferences."""
    for path in [MAIN, *LANES.iterdir()]:
        if (path / "lane.toml").is_file():
            data = metadata(path)
            if data["source"] and Path(data["source"]) in moves:
                data["source"] = str(moves[Path(data["source"])])
                save_metadata(path, data)
    from creation_kit import move_editor_deployments, move_gpu_preferences
    move_editor_deployments(moves)
    for name in move_gpu_preferences(moves):
        print(f"GPU preference now keyed by {name}.")


def swap(a: Path, b: Path) -> None:
    if a == b or a.is_relative_to(b) or b.is_relative_to(a):
        raise ValueError("Swap needs two separate instances.")
    if any(path != MAIN and path.parent != LANES for path in (a, b)):
        raise ValueError("Swap accepts MO2 or a lane name.")
    for path in (a, b):
        require_instance(path)
    require_closed(a, b)
    downloads = {a: instance_path(a, "download_directory", SHARED), b: instance_path(b, "download_directory", SHARED)}
    roles = {a: role(a), b: role(b)}
    temp = LANES / (".swap-" + uuid.uuid4().hex)
    # Keep the shared archive directory at its stable main-instance path during promotion.
    shared_hold = LANES / (".downloads-" + uuid.uuid4().hex)
    hold_downloads = MAIN in (a, b) and SHARED.exists()
    if hold_downloads:
        SHARED.rename(shared_hold)
    try:
        a.rename(temp)
        try:
            b.rename(a)
        except OSError:
            temp.rename(a)
            raise
        try:
            temp.rename(b)
        except OSError:
            a.rename(b)
            temp.rename(a)
            raise
    finally:
        if hold_downloads:
            shared_hold.rename(SHARED)
    for old, new in ((b, a), (a, b)):
        rewrite(new, old, downloads[old])
        if not (new / "lane.toml").is_file() and new.parent == LANES:
            # MO2 is no copy of another instance, so the lane now holding it records no source and sync refuses it.
            config = json.loads((new / CONFIG).read_text(encoding="utf-8-sig"))
            save_metadata(new, {"source": "", "port": config["port"], "last_sync": "", "size_bytes": 0,
                                "role": roles[old]})
    relocate({a: b, b: a})
    print(f"Swapped {a} and {b}; shared downloads remain at {SHARED}.")


def rename(old: Path, new: Path) -> None:
    if old.parent != LANES or new.parent != LANES:
        raise ValueError("Rename accepts lane names.")
    require_instance(old)
    require_closed(old)
    if new.exists():
        raise ValueError(f"Already exists: {new}")
    downloads = instance_path(old, "download_directory", SHARED)
    old.rename(new)
    rewrite(new, old, downloads)
    relocate({old: new})
    print(f"Renamed {old} to {new}.")


def close_processes(target: Path, name: str, known: dict[int, str] | None = None) -> list[dict]:
    """Return owned processes and pathless exit candidates. Pathless rows are wait-only."""
    processes = instance_processes(target)
    if name.casefold() == "skyrimse.exe":
        launch = latest_launch(target)
        games = {process["ProcessId"] for process in game_processes(target, processes, launch[1] if launch else None)}
        processes = [process for process in processes
                     if process["Name"].casefold() != "skyrimse.exe" or not process.get("ExecutablePath")
                     or process["ProcessId"] in games]
    if known is None:
        known = {}
    for process in processes:
        if process.get("ExecutablePath"):
            known[process["ProcessId"]] = process["Name"].casefold()
    unknown = [process["ProcessId"] for process in processes
               if not process.get("ExecutablePath")
               and known.get(process["ProcessId"]) != process["Name"].casefold()]
    exiting = set()
    if unknown:
        pids = ",".join(str(int(pid)) for pid in unknown)
        command = (
            "$ErrorActionPreference='Stop'; @("
            f"Get-Process -Id {pids} -ErrorAction SilentlyContinue | ForEach-Object {{ "
            "$p=$_; try { if ($p.Handle -eq [IntPtr]::Zero -or $p.HasExited) { $p.Id } } "
            "catch { $p.Id } finally { $p.Dispose() } "
            "}) | ConvertTo-Json -Compress"
        )
        result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                                capture_output=True, text=True, check=True,
                                creationflags=subprocess.CREATE_NO_WINDOW)
        exiting = json.loads(result.stdout.strip() or "[]")
        exiting = {exiting} if isinstance(exiting, int) else set(exiting)
        for process in processes:
            if process["ProcessId"] in exiting:
                known[process["ProcessId"]] = process["Name"].casefold()
    return [process for process in processes if process["Name"].casefold() == name.casefold()
            and (process.get("ExecutablePath") or process["ProcessId"] in exiting
                 or known.get(process["ProcessId"]) == process["Name"].casefold())]


def wait_closed(target: Path, name: str, timeout: float, known: dict[int, str] | None = None) -> bool:
    if known is None:
        known = {}
    deadline = time.monotonic() + timeout
    while close_processes(target, name, known):
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.25)
    return True


def process_action(target: Path, name: str, action: str) -> None:
    for process in close_processes(target, name):
        if not process.get("ExecutablePath"):
            continue
        pid = process["ProcessId"]
        if action == "window":
            post_close(pid)
        else:
            command = (
                "$ErrorActionPreference='Stop'; "
                f"$p=Get-Process -Id {pid} -ErrorAction SilentlyContinue; "
                "if ($p) { "
                + ("$null=$p.CloseMainWindow()" if action == "close" else "$p.Kill()")
                + " }"
            )
            subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                           capture_output=True, text=True, check=True,
                           creationflags=subprocess.CREATE_NO_WINDOW)


def answer_exit_dialog(pid: int) -> None:
    # Qt buttons need not have child HWNDs; use UIA only to locate the button.
    command = r'''
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
Add-Type @'
using System;
using System.Runtime.InteropServices;
public class LaneWindow {
    [StructLayout(LayoutKind.Sequential)] public struct Point { public int X, Y; }
    [DllImport("user32.dll")] public static extern bool ScreenToClient(IntPtr h, ref Point p);
    [DllImport("user32.dll")] public static extern bool PostMessage(IntPtr h, uint m, IntPtr w, IntPtr l);
}
'@
$root = [System.Windows.Automation.AutomationElement]::RootElement
$condition = New-Object System.Windows.Automation.PropertyCondition(
    [System.Windows.Automation.AutomationElement]::ProcessIdProperty, PROCESS_ID)
$windows = $root.FindAll([System.Windows.Automation.TreeScope]::Children, $condition)
foreach ($window in $windows) {
    $elements = $window.FindAll([System.Windows.Automation.TreeScope]::Descendants,
        [System.Windows.Automation.Condition]::TrueCondition)
    $labels = @($window.Current.Name) + @($elements | ForEach-Object { $_.Current.Name })
    if (($labels -join ' ') -notmatch 'waiting on an application') { continue }
    foreach ($button in $elements) {
        if ($button.Current.ControlType -ne [System.Windows.Automation.ControlType]::Button -or
            $button.Current.Name.Replace('&', '').Trim() -ne 'Exit Now') { continue }
        $h = [IntPtr]$button.Current.NativeWindowHandle
        if ($h -ne [IntPtr]::Zero) {
            $null = [LaneWindow]::PostMessage($h, 0x00F5, [IntPtr]::Zero, [IntPtr]::Zero)
        } else {
            $h = [IntPtr]$window.Current.NativeWindowHandle
            if ($h -eq [IntPtr]::Zero) { continue }
            $r = $button.Current.BoundingRectangle
            $point = New-Object LaneWindow+Point
            $point.X = [int]($r.Left + $r.Width / 2)
            $point.Y = [int]($r.Top + $r.Height / 2)
            if (![LaneWindow]::ScreenToClient($h, [ref]$point)) { continue }
            $position = [IntPtr](($point.Y -shl 16) -bor ($point.X -band 0xffff))
            $null = [LaneWindow]::PostMessage($h, 0x0201, [IntPtr]1, $position)
            $null = [LaneWindow]::PostMessage($h, 0x0202, [IntPtr]::Zero, $position)
        }
    }
}
'''.replace("PROCESS_ID", str(pid))
    subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                   capture_output=True, text=True, check=True,
                   creationflags=subprocess.CREATE_NO_WINDOW)


def post_close(pid: int) -> None:
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetWindow.restype = wintypes.HWND

    @callback_type
    def visit(hwnd, _):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value != pid:
            return True
        if user32.IsWindowVisible(hwnd) and not user32.GetWindow(hwnd, 4):  # GW_OWNER
            user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE
        return True

    user32.EnumWindows(visit, 0)


def devbench_config(target: Path) -> Path:
    return target / (flat.DEVBENCH_CONFIG if flat.is_flat(target) else CONFIG)


def devbench_port(target: Path) -> int:
    config = devbench_config(target)
    port = int(json.loads(config.read_text(encoding="utf-8-sig")).get("port", 8920))
    if not 1 <= port <= 65535:
        raise ValueError(f"Invalid DevBench port in {config}")
    return port


def devbench_quit(target: Path) -> None:
    if not devbench_config(target).is_file():
        return
    port = devbench_port(target)
    games = {process["ProcessId"] for process in close_processes(target, "SkyrimSE.exe")
             if process.get("ExecutablePath")}
    command = (
        f"@(Get-NetTCPConnection -LocalPort {port} -State Listen -ErrorAction SilentlyContinue | "
        "Select-Object -ExpandProperty OwningProcess -Unique) | ConvertTo-Json -Compress"
    )
    result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                            capture_output=True, text=True, check=True,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    owners = json.loads(result.stdout.strip() or "[]")
    if isinstance(owners, int):
        owners = [owners]
    if not owners or not set(owners).issubset(games):
        print(f"DevBench port {port} is not owned by this instance's Skyrim; using window close.")
        return

    def call(tool: str, args: dict) -> dict:
        request = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/tool/{tool}",
            data=json.dumps(args).encode(), headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=2) as response:
                return json.loads(response.read())
        except urllib.error.HTTPError as error:
            return json.loads(error.read())

    def close_menus(menus):
        for menu in menus:
            name = menu["name"] if isinstance(menu, dict) else menu
            if name not in {"HUD Menu", "Cursor Menu", "Fader Menu"}:
                call("menu", {"action": "close", "name": name})

    try:
        menus = call("menu", {"action": "list"})
        close_menus(menus.get("openMenus", []))
        response = call("console", {"action": "exec", "command": "qqq", "capture": False})
        if response.get("blockedBy"):
            close_menus(response["blockedBy"])
            response = call("console", {"action": "exec", "command": "qqq", "capture": False})
        print(f"DevBench quit requested on port {port}: {response}")
    except (OSError, ValueError) as error:
        print(f"DevBench quit unavailable ({error}); using window close.")


def tool_processes(target: Path) -> list[dict]:
    command = (
        "$ErrorActionPreference='Stop'; @("
        "Get-CimInstance Win32_Process | "
        "Select-Object Name,ProcessId,ExecutablePath) | ConvertTo-Json -Compress"
    )
    result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                            capture_output=True, text=True, check=True,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    processes = json.loads(result.stdout.strip() or "[]")
    if isinstance(processes, dict):
        processes = [processes]
    return [process for process in processes
            if process.get("ExecutablePath")
            and process["Name"].casefold() not in {"modorganizer.exe", "skyrimse.exe"}
            and Path(process["ExecutablePath"]).resolve().is_relative_to(target.resolve())]


def close_tools(target: Path, timeout: float = 60) -> None:
    tools = tool_processes(target)
    for process in tools:
        post_close(process["ProcessId"])
    deadline = time.monotonic() + timeout
    while tools:
        tools = tool_processes(target)
        if not tools:
            return
        if time.monotonic() >= deadline:
            descriptions = ", ".join(f"{p['Name']} (PID {p['ProcessId']}): {p['ExecutablePath']}" for p in tools)
            raise ValueError(f"Lane tools did not exit within {timeout:g} seconds; leaving them, Skyrim, and MO2 running: {descriptions}")
        time.sleep(0.25)


def close_instance(target: Path) -> None:
    known: dict[int, str] = {}
    close_processes(target, "SkyrimSE.exe", known)
    close_tools(target)
    launch = latest_launch(target)
    while True:
        if close_processes(target, "SkyrimSE.exe", known):
            devbench_quit(target)
            if not wait_closed(target, "SkyrimSE.exe", 5, known):
                process_action(target, "SkyrimSE.exe", "window")
                if not wait_closed(target, "SkyrimSE.exe", 5, known):
                    process_action(target, "SkyrimSE.exe", "terminate")
                    if not wait_closed(target, "SkyrimSE.exe", 5, known):
                        raise ValueError("Skyrim did not exit; leaving MO2 running.")
        if close_processes(target, "SkyrimSE.exe", known):
            raise ValueError("Skyrim is still running; leaving MO2 running.")
        if launch is None or time.time() >= launch[1] + STARTUP:
            break
        time.sleep(0.25)
    process_action(target, "ModOrganizer.exe", "close")
    deadline = time.monotonic() + 15
    while organizers := close_processes(target, "ModOrganizer.exe", known):
        if close_processes(target, "SkyrimSE.exe", known):
            raise ValueError("Skyrim is still running; refusing to answer MO2's exit dialog.")
        for process in organizers:
            if process.get("ExecutablePath"):
                answer_exit_dialog(process["ProcessId"])
        if time.monotonic() >= deadline:
            raise ValueError("MO2 did not exit within 15 seconds; leaving it running.")
        time.sleep(0.25)
    print(f"Skyrim and MO2 closed in {target}.")


def flat_game(process: dict) -> bool:
    """A SkyrimSE.exe started from a flat lane's Game folder, which runs without MO2 or usvfs."""
    path = process.get("ExecutablePath")
    return process["Name"].casefold() == "skyrimse.exe" and bool(path) and any(
        parent.name.casefold() == flat.GAME.casefold() and flat.is_flat(parent.parent) for parent in Path(path).parents)


def launch(target: Path, profile: str | None, executable: str | None, close: bool, fast_load: bool = False) -> None:
    require_instance(target)
    if close:
        close_instance(target)
        return
    all_processes = [process for process in instance_processes() if not flat_game(process)]
    if all_processes:
        blockers = "\n".join(
            f"  {process['Name']} (PID {process['ProcessId']}): "
            f"{process.get('ExecutablePath') or '<unreadable path>'}"
            for process in all_processes
        )
        raise ValueError(
            "Only one MO2 instance may run at a time. MO2 shares its usvfs instance across lanes; "
            "a second MO2 can crash a running game. Flat-lane games run without MO2 and do not count. "
            "Close these processes before launching:\n" + blockers
        )
    for value in (profile, executable):
        if value is not None and (not value or any(char in value for char in '"\r\n')):
            raise ValueError("Profile and executable titles must be nonempty and cannot contain quotes or newlines.")
    if profile is not None and not (target / "profiles" / profile).is_dir():
        raise ValueError(f"Profile does not exist: {target / 'profiles' / profile}")
    refuse_shared_logs(target, session_logs(target, profile))
    if fast_load and not (profile and f"+{WINDOW_MOD}" in
                          read_text(target / "profiles" / profile / "modlist.txt")[0].splitlines()):
        raise ValueError(f"--fast-load needs --profile naming a profile that enables {WINDOW_MOD} (a Dev - * profile).")
    ini = target / "ModOrganizer.ini"
    text, encoding = read_text(ini)
    settings = re.search(r"(?ms)^\[Settings\]\r?\n.*?(?=^\[|\Z)", text)
    if settings is None:
        text += "\n[Settings]\nuse_splash=false\n"
    else:
        section = settings.group()
        if re.search(r"(?m)^use_splash=", section):
            section = re.sub(r"(?m)^use_splash=[^\r\n]*", "use_splash=false", section)
        else:
            section = section.replace("\n", "\nuse_splash=false\n", 1)
        text = text[:settings.start()] + section + text[settings.end():]
    ini.write_text(text, encoding=encoding, newline="")
    mods = instance_path(target, "mod_directory", target / "mods")
    custom = mods / WINDOW_MOD / Path(flat.DISPLAY_TWEAKS_CUSTOM).relative_to("data")
    custom.unlink(missing_ok=True)
    if fast_load:
        custom.write_text(flat.display_overrides(None, True), encoding="utf-8")
    arguments = [str(target / "ModOrganizer.exe")]
    if profile is not None:
        arguments.extend(["-p", profile])
    if executable is not None:
        arguments.append(f"moshortcut://:{executable}")
    run_minimized(target, arguments, target)


def run_minimized(target: Path, arguments: list[str], folder: Path) -> None:
    """Run a command through Explorer and a VBScript, minimized without activation; `latest_launch` reads the script."""
    command = subprocess.list2cmdline(arguments).replace('"', '""')
    scripts = ROOT / ".scratch" / "launch"
    scripts.mkdir(parents=True, exist_ok=True)
    script = scripts / f"{target.name}-{uuid.uuid4().hex}.vbs"
    script.write_text(
        'Set shell = CreateObject("WScript.Shell")\r\n'
        f'shell.CurrentDirectory = "{folder}"\r\n'
        f'shell.Run "{command}", 7, True\r\n',
        encoding="utf-16", newline="",
    )
    write_launch_fingerprint(target, script.stem, arguments)
    subprocess.Popen(["explorer.exe", str(script)], creationflags=subprocess.CREATE_NO_WINDOW)
    print(f"Launch requested for {target} via {script}.")


def launch_flat(target: Path, close: bool, enb: bool = True, fast_load: bool = False) -> None:
    """Start the lane's skse64_loader.exe without MO2, after installing the lane's INIs and plugin lists;
    or close the lane's game and restore what it replaced. `enb` and `fast_load` are flat.set_switches'."""
    if not flat.is_flat(target):
        raise ValueError(f"Not a flat lane: {target}; build one with `lane.py deploy`.")
    if close:
        close_instance(target)
        flat.restore_documents(target)
        return
    if instance_processes(target):
        raise ValueError(f"This lane's game is already running: {target}")
    refuse_shared_logs(target, game_logs())
    flat.own_documents(target)
    flat.set_switches(target, enb, fast_load)
    game = target / flat.GAME
    run_minimized(target, [str(game / "skse64_loader.exe")], game)


def deploy(target: Path, source: Path, profile: str | None, port: int | None, resolution: str | None) -> None:
    """Create or refresh a flat lane from `source`'s profile; refuses while the lane's game runs. The lane gets the
    dev window at `resolution`, or at the dev 1280x720 when None, whatever size MO2's copies were left at."""
    require_instance(source)
    if target.exists():
        if not flat.is_flat(target):
            raise ValueError(f"{target} is an MO2 lane, not a flat lane.")
        data = metadata(target)
        if port is not None and port != data["port"]:
            raise ValueError(f"{target.name} uses DevBench port {data['port']}; delete the lane to change it.")
        data.update(source=str(source), profile=profile or data["profile"])
    elif profile is None:
        raise ValueError("A new flat lane needs --profile.")
    else:
        data = reserve_port(target, source, port, {"kind": "flat", "profile": profile})
    require_closed(target)
    data.update(last_sync="", resolution=resolution or flat.DEV_RESOLUTION)
    save_metadata(target, data)
    counts = flat.deploy(target, source, data["profile"], data["port"], data["resolution"])
    data.update(last_sync=datetime.now(timezone.utc).isoformat(), size_bytes=counts["copy_bytes"])
    save_metadata(target, data)
    print(f"Deployed {source.name} profile '{data['profile']}' to {target / flat.GAME}, DevBench port {data['port']}, "
          f"window {data['resolution']}: "
          + ", ".join(f"{key} {value:,}" if isinstance(value, int) else f"{key} {value}" for key, value in counts.items()))


def resolution_arg(value: str) -> str:
    if not re.fullmatch(r"[1-9][0-9]{2,4}x[1-9][0-9]{2,4}", value):
        raise argparse.ArgumentTypeError(f"expected WIDTHxHEIGHT such as 1920x540, not {value!r}")
    return value


def set_status(instance: str, entry: str | None) -> None:
    """Record in the curator's status file what `instance`'s game is doing, or with None that it closed.
    One `HH:MM [instance] who: doing` line per running instance; when none remain, the file says IDLE.
    Untagged lines (a tool's narration of the screen) describe a session that just ended or started, so they go."""
    tag = f"[{instance}]"
    lines = STATUS.read_text(encoding="utf-8").splitlines() if STATUS.is_file() else []
    lines = [line for line in lines
             if re.fullmatch(r"[0-9]{2}:[0-9]{2} \[[^\]]+\] .*", line) and line.split(" ", 2)[1] != tag]
    if entry is not None:
        lines.append(f"{datetime.now():%H:%M} {tag} {entry}")
    STATUS.parent.mkdir(parents=True, exist_ok=True)
    STATUS.write_text("\n".join(lines or [IDLE]) + "\n", encoding="utf-8")


def game_slot(target: Path) -> str:
    """The game slot a launch of `target` takes. Every MO2 instance shares one, because MO2's usvfs is machine-wide;
    each flat lane runs without MO2 and has its own."""
    return f"flat lane {target.name}" if flat.is_flat(target) else "MO2"


def slot_processes(target: Path) -> list[dict]:
    """The games and MO2s that run in `target`'s slot, claimed or not."""
    if flat.is_flat(target):
        return instance_processes(target)
    return [process for process in instance_processes() if not flat_game(process)]


def cli_name(target: Path) -> str:
    """The name lane.py's commands take for an instance."""
    return "main" if target == MAIN else target.name


def process_instance(process: dict) -> Path | None:
    """The MO2 instance or flat lane a running process belongs to; None when its path is unreadable or outside all."""
    path = process.get("ExecutablePath")
    return next((parent for parent in Path(path).parents
                 if (parent / "ModOrganizer.ini").is_file() or flat.is_flat(parent)), None) if path else None


def named(processes: list[dict]) -> str:
    names = []
    for process in processes:
        instance = process_instance(process)
        names.append(f"{process['Name']} PID {process['ProcessId']} in {instance.name if instance else 'an unknown folder'}")
    return ", ".join(names)


def process_created(pid: int) -> float | None:
    """Process creation time, None for an exited PID, or OSError when its state cannot be read."""
    import ctypes
    from ctypes import wintypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    kernel32.GetProcessTimes.argtypes = (wintypes.HANDLE, *[ctypes.POINTER(wintypes.FILETIME)] * 4)
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    handle = kernel32.OpenProcess(0x1000 | 0x100000, False, pid)
    if not handle:
        error = ctypes.get_last_error()
        if error == 87:  # ERROR_INVALID_PARAMETER: no process has this PID
            return None
        raise ctypes.WinError(error)
    try:
        state = kernel32.WaitForSingleObject(handle, 0)
        if state == 0:
            return None
        if state != 258:  # WAIT_TIMEOUT: still running
            raise ctypes.WinError(ctypes.get_last_error())
        times = [wintypes.FILETIME() for _ in range(4)]
        if not kernel32.GetProcessTimes(handle, *map(ctypes.byref, times)):
            raise ctypes.WinError(ctypes.get_last_error())
        return ((times[0].dwHighDateTime << 32 | times[0].dwLowDateTime) - 116444736000000000) / 1e7
    finally:
        kernel32.CloseHandle(handle)


def owner_exit_reason(entry: dict) -> str | None:
    owner = entry.get("owner")
    if owner is not None:
        try:
            created = process_created(owner["pid"])
        except OSError:
            return None
        if created != owner["created"]:
            return f"owner PID {owner['pid']} exited or was reused"
    return None


def is_idle_claim(entry: dict) -> bool:
    return entry.get("priority") == "idle"


@contextmanager
def game_queue():
    """The claim queue, a FIFO list of {who, instance, slot, held, since, heartbeat}, with `priority` "idle" on an
    idle claim and an optional owner {pid, created}, locked for the block and written back when the block completes.
    A slot's holder is its `held` entry; the others wait in list order."""
    if QUEUE == SHARED_QUEUE:
        # Through the module: tests that stub lane.refuse_under_tests to reach fake games still get a private queue.
        game_guard.refuse_under_tests("lane.py's shared game queue")
    with file_lock(QUEUE.with_suffix(".lock")):
        entries = json.loads(QUEUE.read_text(encoding="utf-8")) if QUEUE.is_file() else []
        yield entries
        pending = QUEUE.with_suffix(".tmp")
        pending.write_text(json.dumps(entries, indent=1) + "\n", encoding="utf-8")
        pending.replace(QUEUE)


def log_queue(line: str) -> None:
    QUEUE_LOG.parent.mkdir(parents=True, exist_ok=True)
    with QUEUE_LOG.open("a", encoding="utf-8") as log:
        log.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {line}\n")


def describe(entry: dict, now: float) -> str:
    return (f"{entry['who']} on {entry['instance']}, {'holding' if entry['held'] else 'queued'}"
            f"{' at idle priority' if is_idle_claim(entry) else ''} since "
            f"{datetime.fromtimestamp(entry['since']):%H:%M}, heartbeat {(now - entry['heartbeat']) / 60:.0f} min ago")


def drop_abandoned(entries: list[dict], now: float, keep: dict | None = None) -> None:
    """Release dead owners without a running slot process. Never take a running game from its holder."""
    for entry in list(entries):
        why = None if entry is keep else owner_exit_reason(entry)
        target = MAIN if entry["instance"] == MAIN.name else LANES / entry["instance"]
        if why and not (entry["held"] and slot_processes(target)):
            entries.remove(entry)
            line = f"{describe(entry, now)} from the {entry['slot']} slot automatically: {why}"
            log_queue(f"released {line}")
            print(f"Released {line}.", file=sys.stderr, flush=True)


def claim(target: Path, who: str, force: str | None = None, priority: str | None = None,
          owner_pid: int | None = None) -> tuple[bool, str]:
    """Grant a claim under the queue lock only when no process or higher-priority claim blocks it.
    Idle claims wait behind normal claims across every slot. An explicit owner_pid names a long-lived driver,
    not the finite claim CLI. Its creation time guards PID reuse. Otherwise retain heartbeat/force semantics."""
    if not flat.is_flat(target):
        require_instance(target)
    owner = None
    if owner_pid is not None:
        if owner_pid <= 0:
            raise ValueError("--owner-pid must name a running long-lived driver.")
        created = process_created(owner_pid)
        if created is None:
            raise ValueError(f"Owner PID {owner_pid} is not running.")
        owner = {"pid": owner_pid, "created": created}
    slot, now = game_slot(target), time.time()
    force_line = f"python tools\\dev\\lane.py claim {cli_name(target)} --who {who} --force REASON"
    with game_queue() as entries:
        mine = next((entry for entry in entries if entry["who"] == who and entry["slot"] == slot), None)
        if mine is None:
            mine = {"who": who, "instance": target.name, "slot": slot, "held": False, "since": now}
            entries.append(mine)
            if priority != "idle":
                for holder in entries:
                    if holder["held"] and is_idle_claim(holder):
                        log_queue(f"{who} queued for the {slot} slot: idle holder {holder['who']} is to yield")
        mine.update(instance=target.name, heartbeat=now)
        if owner is not None:
            mine["owner"] = owner
        if priority == "idle":
            mine["priority"] = "idle"
        elif priority is not None:
            mine.pop("priority", None)
        if is_idle_claim(mine) and force is not None:
            raise ValueError("--force does not apply to an idle claim, which never passes another claim.")
        entries.sort(key=lambda entry: is_idle_claim(entry) and not entry["held"])
        drop_abandoned(entries, now, mine)
        holding = f"{who} holds the {slot} slot{' at idle priority' if is_idle_claim(mine) else ''}."
        if mine["held"]:
            return True, holding
        normal = [entry for entry in entries
                  if entry is not mine and entry["slot"] == slot and not is_idle_claim(entry)]
        if is_idle_claim(mine) and normal:
            return False, (f"{who} is queued at idle priority until the normal claims on the {slot} slot release: "
                           + "; ".join(describe(entry, now) for entry in normal) + ".")
        place = entries.index(mine)
        ahead = [entry for index, entry in enumerate(entries)
                 if entry["slot"] == slot and entry is not mine and (entry["held"] or index < place)]
        running = None
        if force is not None:
            running = slot_processes(target)
            gone = [entry for entry in ahead
                    if now - entry["heartbeat"] > STALE and not (entry["held"] and running)]
            if not gone:
                raise ValueError(f"--force takes only a claim with no heartbeat for {STALE // 60} minutes whose "
                                 f"game is gone; ahead of {who}: "
                                 + ("; ".join(describe(e, now) for e in ahead) or "nobody")
                                 + ("; a game runs in the slot" if running else ""))
            for entry in gone:
                entries.remove(entry)
                log_queue(f"{who} forced out {describe(entry, now)} from the {slot} slot: {force}")
            ahead = [entry for entry in ahead if entry not in gone]
        if ahead:
            stale = [entry["who"] for entry in ahead if now - entry["heartbeat"] > STALE]
            message = f"{who} is queued for the {slot} slot behind " + "; ".join(describe(e, now) for e in ahead) + "."
            if stale:
                message += (f" No heartbeat from {', '.join(stale)} for {STALE // 60} minutes: if its game is gone, "
                            f"`{force_line}` takes the slot.")
            for entry in ahead:
                if entry["held"] and is_idle_claim(entry) and not is_idle_claim(mine):
                    message += f" {entry['who']} holds at idle priority and gives way at its next batch boundary."
            return False, message
        if running is None:
            running = slot_processes(target)
        if running:
            return False, (f"{who} is first for the {slot} slot, but an unclaimed game or MO2 runs there "
                           f"({named(running)}); waiting for it to close.")
        mine.update(held=True, since=now)
        return True, holding


def claim_wait(target: Path, who: str, force: str | None, priority: str | None = None,
               owner_pid: int | None = None) -> None:
    """Claim until `who` holds the slot, printing each change in its place."""
    last = None
    while True:
        holding, message = claim(target, who, force, priority, owner_pid)
        force = None
        if message != last:
            print(message, flush=True)
            last = message
        if holding:
            return
        time.sleep(CLAIM_POLL)


def release(target: Path, who: str, only_held: bool = False) -> str | None:
    """Drop `who`'s place in `target`'s slot queue (with `only_held`, only a held slot); the message, or None."""
    slot = game_slot(target)
    with game_queue() as entries:
        mine = next((entry for entry in entries if entry["who"] == who and entry["slot"] == slot), None)
        if mine is None or only_held and not mine["held"]:
            return None
        entries.remove(mine)
    return f"{who} released the {slot} slot."


def should_yield(target: Path, who: str) -> list[str]:
    """Normal claimants for this slot that require this idle holder to yield at its next batch boundary.
    Returns [] for a normal holder. Refreshes the heartbeat and raises ValueError without a held claim."""
    slot, now = game_slot(target), time.time()
    with game_queue() as entries:
        mine = next((entry for entry in entries if entry["who"] == who and entry["slot"] == slot), None)
        drop_abandoned(entries, now, mine)
        line = [entry for entry in entries if entry["slot"] == slot]
        mine = next((entry for entry in line if entry["who"] == who and entry["held"]), None)
        if mine is None:
            raise ValueError(f"{who} does not hold the {slot} slot.")
        mine["heartbeat"] = now
        return list(dict.fromkeys(entry["who"] for entry in line
                                  if entry is not mine and is_idle_claim(mine) and not is_idle_claim(entry)))


def require_claim(target: Path, who: str) -> None:
    """Refuse a launch unless `who` holds `target`'s slot; refresh its heartbeat without changing its owner."""
    slot, now = game_slot(target), time.time()
    with game_queue() as entries:
        line = [entry for entry in entries if entry["slot"] == slot]
        mine = next((entry for entry in line if entry["who"] == who), None)
        if mine is not None and mine["held"]:
            mine.update(instance=target.name, heartbeat=now)
            return
    holder = next((entry for entry in line if entry["held"]), None)
    wait_line = f"python tools\\dev\\lane.py claim {cli_name(target)} --who {who} --wait"
    if holder is not None:
        raise ValueError(f"{target.name} is claimed by {holder['who']} ({describe(holder, now)}). "
                         f"Queue for it with `{wait_line}`.")
    raise ValueError(f"{who} does not hold the {slot} slot, and a launch needs its claim"
                     + (f" ({'; '.join(describe(e, now) for e in line)})" if line else "")
                     + f". Claim it first: `{wait_line}`.")


def load_activity(path: Path) -> dict[str, dict]:
    """{pid@created: {task, since}} from the activity file, or {} when it is missing or unreadable.
    A value that is not an int frame and a number clock is dropped, so unknown stays unknown."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}
    clean = {}
    for key, value in raw.items():
        if not isinstance(value, dict):
            continue
        task, since = value.get("task"), value.get("since")
        if type(task) is int and type(since) in (int, float):
            clean[str(key)] = {"task": task, "since": float(since)}
    return clean


def observe_games(now: float, seen: dict[str, float], activity: dict[str, dict]) -> tuple[list[dict], dict[str, float], dict[str, dict]]:
    processes = instance_processes()
    menus, quiet, games = {}, {}, []
    for process in processes:
        lane = process_instance(process)
        try:
            created = process_created(process["ProcessId"])
        except OSError:
            created = None
        game = {"process": process, "lane": lane, "slot": game_slot(lane) if flat_game(process) else "MO2",
                "age": None if created is None else now - created, "state": "menu idle not applicable", "idle": False}
        games.append(game)
        if process["Name"].casefold() != "skyrimse.exe":
            continue
        view = before = after = None
        if lane is not None and sum(other["Name"] == process["Name"] and process_instance(other) == lane
                                    for other in processes) == 1:
            try:
                port = devbench_port(lane)
                before = devbench_task_frame(port)
                view = devbench_view(port)
                if type(before) is int:
                    after = devbench_task_frame(port)
            except (OSError, ValueError):
                view = before = after = None
        if view is None:
            game["state"] = "game state unknown"
        elif created is not None and not view[0] and "Main Menu" in view[1] and "Loading Menu" not in view[1]:
            key = f"{process['ProcessId']}@{created}"
            menus[key] = seen.get(key, now)
            game.update(state=f"main menu for {(now - menus[key]) / 60:.0f} min", idle=now - menus[key] > MENU_IDLE)
        else:
            game["state"] = ("main menu, duration unknown" if not view[0] and "Main Menu" in view[1]
                             and "Loading Menu" not in view[1] else "in game" if GOALS["loaded"](*view) else "loading")
        if (view is not None and created is not None and GOALS["loaded"](*view)
                and type(before) is int and type(after) is int):
            key = f"{process['ProcessId']}@{created}"
            prior = activity.get(key)
            since = prior["since"] if prior and prior.get("task") == before else now
            quiet[key] = {"task": after, "since": since}
            if now - since > GAME_IDLE:
                game["quiet"] = f"{(now - since) / 60:.0f}"
    return games, menus, quiet


def show_queue(front: str | None) -> None:
    """Print each slot's claims in order, then every game that runs in it with its lane, holder, age and state, and
    a closing alert for each game that no agent answers for."""
    now = time.time()
    with game_queue() as entries:
        if front is not None:
            moved = [entry for entry in entries if entry["who"] == front]
            if not moved:
                raise ValueError(f"{front} has no place in the queue.")
            entries[:] = moved + [entry for entry in entries if entry["who"] != front]
            log_queue(f"moved {front} to the front of the queue")
        entries.sort(key=lambda entry: is_idle_claim(entry) and not entry["held"])
        drop_abandoned(entries, now)
        record = QUEUE.with_name(QUEUE.stem + "-menu.json")
        activity_record = QUEUE.with_name(QUEUE.stem + "-activity.json")
        seen = json.loads(record.read_text(encoding="utf-8")) if record.is_file() else {}
        activity = load_activity(activity_record)
        games, menus, quiet = observe_games(now, seen, activity)
        if menus != seen:
            record.write_text(json.dumps(menus), encoding="utf-8")
        if quiet != activity:
            activity_record.write_text(json.dumps(quiet), encoding="utf-8")
        rows = list(entries)
    if not rows and not games:
        print("No claims.")
    alerts = []
    for slot in dict.fromkeys([entry["slot"] for entry in rows] + [game["slot"] for game in games]):
        print(f"{slot} slot:")
        line = [entry for entry in rows if entry["slot"] == slot]
        holder = next((entry for entry in line if entry["held"]), None)
        gone = owner_exit_reason(holder) if holder else None
        waiting = [entry for entry in line if not is_idle_claim(entry)]
        for entry in line:
            flags = f" [no heartbeat for {STALE // 60}+ min]" if now - entry["heartbeat"] > STALE else ""
            if entry is holder and gone:
                flags += f" [GONE: {gone}]"
            if entry is holder and is_idle_claim(entry) and waiting:
                flags += " [YIELD: a normal claim exists]"
            place = "holder" if entry["held"] else [e for e in line if not e["held"] and is_idle_claim(e) == is_idle_claim(entry)].index(entry) + 1
            print(f"  {'idle ' if is_idle_claim(entry) else ''}{place}: {describe(entry, now)}{flags}")
        running = [game for game in games if game["slot"] == slot]
        for game in running:
            print(f"  game: {named([game['process']])}, " + ", ".join(filter(None, (
                f"held by {holder['who']}" if holder else "UNCLAIMED",
                "age unknown" if game["age"] is None else f"up {game['age'] / 60:.0f} min", game["state"])))
                + (" [IDLE: main menu, no loaded save for 5+ min]" if game["idle"] else
                   f" [IDLE: in game, no tool activity for {game['quiet']} min]" if game.get("quiet") else ""))
        if running and holder is None:
            alerts.append(f"!!! UNCLAIMED GAME in the {slot} slot: {named([game['process'] for game in running])}. "
                          "Find its owner before taking any action; claims wait until it closes.")
        elif running and gone:
            alerts.append(f"!!! ABANDONED GAME in the {slot} slot: holder {holder['who']} is gone: {gone}. "
                          "Coordinate recovery; no automatic takeover while a slot process runs.")
    for alert in alerts:
        print(alert)


def latest_launch(target: Path) -> tuple[str, float] | None:
    """The session lane.py last launched for this instance: its launch script's name and modification time."""
    pattern = re.compile(re.escape(target.name) + r"-[0-9a-f]{32}\.vbs")
    scripts = [(script.stat().st_mtime, script.stem) for script in (ROOT / ".scratch" / "launch").glob("*.vbs")
               if pattern.fullmatch(script.name)]
    if not scripts:
        return None
    mtime, stem = max(scripts)
    return stem, mtime


def launch_fingerprint(target: Path, profile: str | None, who: str | None) -> dict:
    """Hash the launch's winning native and enabled game plugins without scanning unrelated assets."""
    started = time.perf_counter()
    result = {"instance": str(target), "profile": profile, "who": who, "method": "filesystem",
              "captured_at": datetime.now(timezone.utc).isoformat(), "skse_plugins": [],
              "game_plugins": [], "profile_files": {}, "errors": []}

    def hashed(path: Path, **fields) -> dict:
        entry = {"path": str(path), **fields}
        try:
            with path.open("rb") as stream:
                entry["sha256"] = hashlib.file_digest(stream, "sha256").hexdigest()
            entry["size_bytes"] = path.stat().st_size
        except Exception as error:
            entry["error"] = f"{type(error).__name__}: {error}"
            result["errors"].append(f"{path}: {entry['error']}")
        return entry

    try:
        is_flat = flat.is_flat(target)
        profile = metadata(target)["profile"] if is_flat else profile or selected_profile(target)
        result["profile"] = profile
        folder = target / "Profile" if is_flat else target / "profiles" / profile
        for name in ("plugins.txt", "loadorder.txt", "modlist.txt"):
            result["profile_files"][name] = hashed(folder / name)
        enabled = [line[1:].strip() for line in read_text(folder / "plugins.txt")[0].splitlines()
                   if line.startswith("*")]
        implicit = ["Skyrim.esm", "Update.esm", "Dawnguard.esm", "HearthFires.esm", "Dragonborn.esm"]
        game = game_folder(target)
        ccc = game / "Skyrim.ccc"
        if ccc.is_file():
            implicit.extend(line.strip() for line in read_text(ccc)[0].splitlines()
                            if line.strip() and not line.startswith("#"))
            result["creation_club_list"] = hashed(ccc)
        active = {name.casefold() for name in enabled + implicit}
        order = [line.strip() for line in read_text(folder / "loadorder.txt")[0].splitlines()
                 if line.strip() and not line.startswith("#")]
        ordered = list(dict.fromkeys(name.casefold() for name in implicit + order + enabled
                                    if name.casefold() in active))
        names = {name.casefold(): name for name in implicit + order + enabled}
        origins = [(str(game / "Data"), game / "Data")] if is_flat else flat.data_origins(target, profile)
        plugins = {}
        dlls = {}
        for origin, data in origins:
            if not data.is_dir():
                continue
            for path in data.iterdir():
                if path.is_file() and path.name.casefold() in active:
                    plugins[path.name.casefold()] = (path, origin)
            native = data / "SKSE" / "Plugins"
            if native.is_dir():
                for path in native.iterdir():
                    if path.is_file() and path.suffix.casefold() == ".dll":
                        dlls[path.name.casefold()] = (path, origin)
        for key in sorted(dlls):
            path, origin = dlls[key]
            result["skse_plugins"].append(hashed(path, name=path.name, origin=origin))
        for key in ordered:
            if key in plugins:
                path, origin = plugins[key]
                result["game_plugins"].append(hashed(path, name=path.name, origin=origin))
            elif key not in {name.casefold() for name in implicit}:
                error = f"Enabled plugin has no provider: {names[key]}"
                result["game_plugins"].append({"name": names[key], "error": error})
                result["errors"].append(error)
    except Exception as error:
        result["errors"].append(f"{type(error).__name__}: {error}")
    result["seconds"] = round(time.perf_counter() - started, 6)
    return result


def write_launch_fingerprint(target: Path, session: str, arguments: list[str]) -> None:
    """Keep provenance failures out of the launch path, including failures writing the record itself."""
    path = ROOT / ".scratch" / "launch-fingerprints" / f"{session}.json"
    result = {"instance": str(target), "profile": None, "who": None, "method": "filesystem", "errors": []}
    try:
        entries = json.loads(QUEUE.read_text(encoding="utf-8")) if QUEUE.is_file() else []
        result["who"] = next((entry["who"] for entry in entries
                              if entry["held"] and entry["instance"] == target.name), None)
        if "-p" in arguments:
            result["profile"] = arguments[arguments.index("-p") + 1]
        result = launch_fingerprint(target, result["profile"], result["who"])
    except Exception as error:
        result["errors"].append(f"{type(error).__name__}: {error}")
    result["session"] = session
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    except Exception as error:
        print(f"Launch fingerprint could not be written to {path}: {error}", file=sys.stderr)


def enb_on(target: Path) -> bool:
    """Whether the instance's game loads ENB, whose d3d11.dll sits beside SkyrimSE.exe."""
    return (game_folder(target) / flat.ENB).is_file()


def record(target: Path, event: str, at: float, **fields) -> None:
    """Append one event of the instance's latest launch to TIMINGS, for `lane.py timings`."""
    launch = latest_launch(target)
    if launch is None:
        return
    if event == "launch":
        fields["fingerprint"] = str(ROOT / ".scratch" / "launch-fingerprints" / f"{launch[0]}.json")
    TIMINGS.parent.mkdir(parents=True, exist_ok=True)
    with TIMINGS.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps({"session": launch[0], "instance": target.name, "event": event,
                                 "at": round(at, 2), **fields}) + "\n")


def sessions(events: list[dict]) -> list[dict]:
    """Fold TIMINGS events into one summary per launch: its settings, the seconds from the launch request to each
    phase's first arrival (± the poll gap that bounds it), each save load, and the close."""
    folded: dict[str, dict] = {}
    for event in events:
        session = folded.setdefault(event["session"], {"phases": {}, "loads": []})
        if event["event"] == "launch":
            session["launch"] = event
        elif event["event"] in PHASES:
            session["phases"].setdefault(event["event"], event)
        elif event["event"] == "load":
            session["loads"].append(event)
        elif event["event"] == "close":
            session["close"] = event
    summaries = []
    for name, session in folded.items():
        launch = session.get("launch")
        if launch is None:
            continue
        phases = session["phases"]
        summaries.append({
            **{key: value for key, value in launch.items() if key not in {"event", "at"}},
            "started": launch["at"],
            "phases": {phase: round(phases[phase]["at"] - launch["at"], 1) for phase in PHASES if phase in phases},
            "poll_gap": round(max((event["at"] - event["after"] for event in phases.values()), default=0), 1),
            "loads": [{key: load[key] for key in ("save", "seconds", "from_menu")} for load in session["loads"]],
            "close": session["close"]["seconds"] if "close" in session else None,
        })
    return sorted(summaries, key=lambda summary: summary["started"])


def print_timings(last: int) -> None:
    events = [json.loads(line) for line in TIMINGS.read_text(encoding="utf-8").splitlines()] if TIMINGS.is_file() else []
    print("started\tinstance\tmode\tprofile\tenb\tfast load\t" + "\t".join(PHASES) + "\tpoll gap\tloads\tclose")
    for summary in sessions(events)[-last:]:
        loads = "; ".join(f"{load['save']} {load['seconds']}s{' from menu' if load['from_menu'] else ''}"
                          for load in summary["loads"])
        print("\t".join(str(value) for value in (
            datetime.fromtimestamp(summary["started"]).strftime("%Y-%m-%d %H:%M"), summary["instance"], summary["mode"],
            summary["profile"], summary["enb"], summary["fast_load"],
            *(summary["phases"].get(phase, "") for phase in PHASES), summary["poll_gap"], loads or "",
            "" if summary["close"] is None else summary["close"])))


def session_logs(target: Path, profile: str | None = None) -> Path:
    """The log root of the game this instance runs; a flat lane writes Documents."""
    return game_logs() if flat.is_flat(target) else game_logs(target, profile)


def process_logs(process: dict) -> Path | None:
    """The log root of a running SkyrimSE.exe, or None when its path is unreadable."""
    if not process.get("ExecutablePath"):
        return None
    instance = process_instance(process)
    return game_logs() if instance is None else session_logs(instance)


def log_sharers(target: Path, logs: Path) -> list[dict]:
    """Running SkyrimSE.exe outside `target` whose logs also go to `logs`. A process with an unreadable path
    counts as the target's own, as in instance_processes."""
    return [process for process in instance_processes() if process["Name"].casefold() == "skyrimse.exe"
            and process.get("ExecutablePath")
            and not Path(process["ExecutablePath"]).resolve().is_relative_to(target.resolve())
            and process_logs(process) == logs]


def refuse_shared_logs(target: Path, logs: Path) -> None:
    """Refuse a launch whose game would write its logs into the folder another running game writes: an SKSE plugin
    log lets a second game truncate it and write into it, and the running game holds Papyrus.0.log against the
    second game's rotation and writes."""
    for process in log_sharers(target, logs):
        raise ValueError(
            f"SkyrimSE.exe (PID {process['ProcessId']}, {process['ExecutablePath']}) writes its logs to {logs}, "
            "where this game would write too. A `Dev - *` profile of an MO2 instance with plugins\\es_profile_logs.py "
            "writes them into the profile (tools\\dev\\dev_profiles.py installs the plugin); otherwise close that game.")


def devbench_task_frame(port: int) -> int | None:
    """The engine frame of the last completed main-thread task, or None when DevBench does not say.
    inspect kind=health answers off the main thread and does not itself complete a task."""
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}/api/tool/inspect",
        data=json.dumps({"kind": "health"}).encode(), headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=1) as response:
            frame = json.loads(response.read()).get("lastTaskFrame")
    except (OSError, ValueError):
        return None
    return frame if type(frame) is int else None


def devbench_view(port: int) -> tuple[bool, set[str]] | None:
    """(player loaded, open menu names) from DevBench, or None on unknown state; each call has a one-second timeout."""
    def call(tool: str, args: dict) -> dict:
        request = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/tool/{tool}",
            data=json.dumps(args).encode(), headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=1) as response:
            return json.loads(response.read())

    try:
        loaded = call("inspect", {"kind": "state"}).get("playerLoaded")
        if type(loaded) is not bool:
            return None
        menus = call("menu", {"action": "list"}).get("openMenus", [])
    except (OSError, ValueError):
        return None
    return loaded, {menu["name"] if isinstance(menu, dict) else menu for menu in menus}


def wait(target: Path, goal: str, timeout: float, logs: Path) -> int:
    """Poll the instance's processes and DevBench until `goal`, a crash or exit, or the timeout; see WAIT_CODES.
    `logs` is the session's log root (session_logs), whose SKSE folder receives Crash Logger reports.
    Records each of PHASES that arrives during the wait, bounded by the last poll that saw it absent; a wait that
    starts within STARTUP of its launch bounds phases already present by the launch, before which none ran."""
    port = devbench_port(target)
    crash_dir = logs / "SKSE"
    launch = latest_launch(target)
    since = launch[1] if launch else time.time()
    started = time.monotonic()
    seen = False
    game = view = None
    absent = dict.fromkeys(PHASES, since) if time.time() - since < STARTUP else {}
    while True:
        tick = time.monotonic()
        processes = instance_processes(target)
        games = game_processes(target, processes, launch[1] if launch else None)
        crashes = [] if games else sorted(
            (log for log in crash_dir.glob("crash-*.log") if log.stat().st_mtime >= since),
            key=lambda log: log.stat().st_mtime)
        seen = seen or bool(processes)
        if (time.time() >= since + STARTUP
                and (not games and (game or crashes)
                     or not processes and (seen or tick - started >= min(timeout, STARTUP)))):
            others = log_sharers(target, logs)
            contention = (f" Log contention: {len(others)} other SkyrimSE.exe running with the same log folder, so "
                          "the crash log, skse64.log and Papyrus.0.log may belong to another game.") if others else ""
            if game:
                what = f"SkyrimSE.exe (PID {game['ProcessId']}) exited after {tick - started:.0f}s"
            elif processes or seen or crashes:
                what = "SkyrimSE.exe is not running"
            else:
                what = f"no ModOrganizer.exe or SkyrimSE.exe started within {tick - started:.0f}s"
            if crashes:
                print(f"crashed: {what}; crash log: {crashes[-1]}{contention}")
            else:
                print(f"exited: {what}; no crash log in {crash_dir} since the launch.{contention}")
            return 3
        if games:
            game = games[0]
            view = devbench_view(port)
        answered = view if games else None
        now = time.time()
        for phase, present in {"mo2": any(process["Name"].casefold() == "modorganizer.exe" for process in processes),
                               "game": bool(games), "devbench": answered is not None,
                               "menu": answered is not None and GOALS["menu"](*answered),
                               "loaded": answered is not None and GOALS["loaded"](*answered)}.items():
            if not present:
                absent[phase] = now
            elif phase in absent:
                record(target, phase, now, after=round(absent.pop(phase), 2))
        if answered is not None and GOALS[goal](*answered):
            print(f"{goal}: reached after {time.monotonic() - started:.0f}s (DevBench port {port}).")
            return 0
        if time.monotonic() - started >= timeout:
            if not games:
                print(f"timeout: SkyrimSE.exe did not start within {timeout:.0f}s.")
                return 2
            if view is None:
                print(f"unresponsive: SkyrimSE.exe (PID {game['ProcessId']}) is alive but DevBench "
                      f"on port {port} did not answer at the {timeout:.0f}s timeout.")
                return 4
            print(f"timeout: DevBench on port {port} answers, but '{goal}' was not reached within {timeout:.0f}s "
                  f"(player loaded: {view[0]}; open menus: {', '.join(sorted(view[1])) or 'none'}).")
            return 2
        time.sleep(max(0.0, min(tick + POLL, started + timeout) - time.monotonic()))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create", help="full-copy an instance into a new lane")
    create.add_argument("name")
    create.add_argument("--from", dest="source", default="MO2", help="source instance path or lane name (default: MO2)")
    for name in ("sync", "delete"):
        command = commands.add_parser(name, help="re-mirror the recorded source" if name == "sync" else "delete a closed lane")
        command.add_argument("name")
    commands.choices["sync"].add_argument(
        "--force", metavar="REASON",
        help=r"sync a reference lane, or one whose list or runtime differs from its source; REASON goes to "
             r".scratch\lane-sync.log")
    commands.add_parser("list", help="show source, size, DevBench port and last sync")
    put = commands.add_parser("deploy", help="create or refresh a flat lane: a profile's file tree as hardlinks, run without MO2")
    put.add_argument("name")
    put.add_argument("--from", dest="source", default="MO2", help="source instance path or lane name (default: MO2)")
    put.add_argument("--profile", help="MO2 profile (required for a new lane; default: the lane's recorded profile)")
    put.add_argument("--port", type=int, help="DevBench port for a new lane (default: the first free port from 8920)")
    put.add_argument("--resolution", type=resolution_arg,
                     help=f"window WxH for aspect tests (default: the dev window {flat.DEV_RESOLUTION}); not remembered")
    verify = commands.add_parser("check", help="verify a flat lane's Game folder against MO2's view of its profile")
    verify.add_argument("name")
    exchange = commands.add_parser("swap", help="exchange two closed instance folders; accepts MO2 or lane names")
    exchange.add_argument("a")
    exchange.add_argument("b")
    move = commands.add_parser("rename", help="rename a closed lane and rewrite its own paths")
    move.add_argument("old")
    move.add_argument("new")
    start = commands.add_parser("launch", help="launch through Explorer, minimized without activation; or close this instance")
    start.add_argument("instance", help="lane name or main")
    start.add_argument("--profile", help="MO2 profile (default: the instance's selected profile)")
    start.add_argument("--exe", help="MO2 executable title (default: open MO2 only)")
    start.add_argument("--close", action="store_true", help="close this instance's Skyrim first, then MO2, and wait for exit")
    start.add_argument("--keep-claim", action="store_true",
                       help="with --close --who: keep the held claim and refresh its heartbeat for file restoration")
    start.add_argument("--flat", action="store_true",
                       help="run a flat lane's skse64_loader.exe without MO2; with --close, also restore Documents")
    start.add_argument("--wait", nargs="?", const="menu", choices=GOALS, metavar="STATE",
                       help="after launching, run `wait` for STATE (default: menu); exits with wait's codes")
    start.add_argument("--timeout", type=float, default=300, help="seconds for --wait (default: 300)")
    start.add_argument("--who",
                       help=r"agent name for .scratch\ingame-status.txt and the game queue; launch refuses unless WHO "
                            "holds the slot's claim, and --close by the holder releases it unless --keep-claim")
    start.add_argument("--doing", help="what the session tests, for the status file (default: profile and executable)")
    start.add_argument("--no-enb", action="store_true",
                       help="with --flat: park ENB's d3d11.dll for this launch; Display Tweaks keeps ENB's frame limit")
    start.add_argument("--fast-load", action="store_true",
                       help="dev Display Tweaks override: loading screens at up to 120 FPS without VSync")
    timed = commands.add_parser("timings", help=r"time-to-game per launch from .scratch\launch-timings.jsonl")
    timed.add_argument("--last", type=int, default=20, help="newest launches to show (default: 20)")
    take = commands.add_parser(
        "claim", help="queue for an instance's game slot (FIFO); every MO2 instance shares one slot",
        description="Join the game queue for this instance's slot, or refresh WHO's heartbeat there. WHO takes the "
                    "slot when nobody holds it, nobody is queued ahead and no game runs in it. Rerunning claim keeps "
                    "WHO's place and priority; `launch --close --who WHO` or `release` gives the slot up. With "
                    "--owner-pid, a proven driver death releases the claim unless a slot process still runs. "
                    "Otherwise the heartbeat and explicit --force rules apply.",
        epilog=CLAIM_CODES, formatter_class=argparse.RawDescriptionHelpFormatter)
    take.add_argument("instance", help="lane name or main")
    take.add_argument("--who", required=True, help="agent name")
    take.add_argument("--wait", action="store_true", help="block until WHO holds the slot")
    take.add_argument("--force", metavar="REASON",
                      help=f"drop claims ahead of WHO with no heartbeat for {STALE // 60} minutes whose game is "
                           r"gone; REASON goes to .scratch\game-queue.log")
    take.add_argument("--priority", choices=("normal", "idle"),
                      help="idle: take a slot only when no normal claim holds or waits in any slot, and give way "
                           "when `should-yield` says so (default: keep priority; normal for a new claim)")
    take.add_argument("--owner-pid", type=int,
                      help="PID of a proven long-lived driver, not this finite CLI or a temporary shell; omitted: "
                           "retain heartbeat semantics")
    give = commands.add_parser("release", help="leave the game queue for an instance's slot, holding it or not")
    give.add_argument("instance", help="lane name or main")
    give.add_argument("--who", required=True, help="agent name")
    order = commands.add_parser(
        "queue", help="show each slot's holder and waiting agents in order, and every running game with its holder")
    order.add_argument("--front", metavar="NAME", help="first move NAME's places ahead of every waiting agent")
    give_way = commands.add_parser(
        "should-yield", help="ask whether WHO, holding a slot at idle priority, must give way to a normal claim",
        description="An idle holder runs this at each batch boundary. When any normal claim holds or waits in any "
                    "slot, print a JSON array of those agent names and exit 3: close your game and release. "
                    "Otherwise it prints [] and exits 0. Errors go to stderr with exit 1. Refreshes WHO's heartbeat.",
        epilog=YIELD_CODES, formatter_class=argparse.RawDescriptionHelpFormatter)
    give_way.add_argument("instance", help="lane name or main")
    give_way.add_argument("--who", required=True, help="agent name")
    hold = commands.add_parser(
        "wait", help="wait for the game to reach a state; fail fast when it crashes or exits",
        description="Wait until this instance's game reaches the --for state. Polls the MO2 and Skyrim processes and "
                    "DevBench every second. Startup handoffs are allowed for 30 seconds after launch; afterward "
                    "it returns within about two seconds of the game process ending.",
        epilog=WAIT_CODES, formatter_class=argparse.RawDescriptionHelpFormatter)
    hold.add_argument("instance", help="lane name or main")
    hold.add_argument("--for", dest="goal", choices=GOALS, default="menu",
                      help="ready: DevBench answers; menu: the main menu is open; "
                           "loaded: the player is loaded and no main or loading menu is open (default: menu)")
    hold.add_argument("--timeout", type=float, default=300, help="seconds before giving up (default: 300)")
    args = parser.parse_args()
    if args.command in {"launch", "wait", "deploy"}:
        try:
            refuse_under_tests(f"lane {args.command}")
        except RuntimeError as error:
            parser.exit(1, f"lane: {error}\n")
    try:
        if args.command in {"launch", "wait", "claim", "release", "should-yield"}:
            target = MAIN if args.instance.casefold() == "main" else lane_path(args.instance)
        if args.command == "wait":
            sys.exit(wait(target, args.goal, args.timeout, session_logs(target)))
        if args.command == "claim":
            if args.owner_pid == os.getpid():
                raise ValueError("--owner-pid must name the long-lived driver, not this finite claim CLI.")
            if args.wait:
                claim_wait(target, args.who, args.force, args.priority, args.owner_pid)
                return
            holding, message = claim(target, args.who, args.force, args.priority, args.owner_pid)
            print(message)
            sys.exit(0 if holding else 3)
        if args.command == "should-yield":
            waiting = should_yield(target, args.who)
            print(json.dumps(waiting))
            sys.exit(3 if waiting else 0)
        if args.command == "release":
            print(release(target, args.who) or f"{args.who} has no place in the {game_slot(target)} queue.")
            return
        if args.command == "queue":
            show_queue(args.front)
            return
        if args.command == "launch":
            if args.keep_claim and (not args.close or not args.who):
                raise ValueError("--keep-claim requires --close and --who naming the slot holder.")
            if args.close and (args.profile is not None or args.exe is not None or args.wait is not None
                               or args.doing is not None or args.no_enb or args.fast_load):
                raise ValueError("--close cannot be combined with --profile, --exe, --wait, --doing, "
                                 "--no-enb or --fast-load.")
            if args.flat and (args.profile is not None or args.exe is not None):
                raise ValueError("--flat runs the lane's deployed profile; --profile and --exe do not apply.")
            if not args.flat and flat.is_flat(target):
                raise ValueError(f"{target.name} is a flat lane; launch it with --flat.")
            if not args.flat and args.no_enb:
                raise ValueError("--no-enb needs a flat lane: MO2 runs Stock Game's ENB, and release files stay as shipped.")
            if not args.close and not args.who:
                raise ValueError("A launch requires --who naming the slot holder.")
            if not args.close or args.keep_claim:
                require_claim(target, args.who)
            requested = time.time()
            if args.flat:
                launch_flat(target, args.close, not args.no_enb, args.fast_load)
                profile = metadata(target)["profile"]
                doing = None if args.close else f"flat lane, profile {profile}"
            else:
                launch(target, args.profile, args.exe, args.close, args.fast_load)
                profile = args.profile or "selected profile"
                doing = f"{profile}, {args.exe or 'MO2 only'}"
            if args.close:
                record(target, "close", requested, seconds=round(time.time() - requested, 1))
                if args.keep_claim:
                    require_claim(target, args.who)
                else:
                    released = release(target, args.who, only_held=True)
                    if released:
                        print(released)
            else:
                record(target, "launch", requested, mode="flat" if args.flat else "mo2", profile=profile,
                       exe=args.exe, enb=enb_on(target), fast_load=args.fast_load, who=args.who)
            set_status(target.name, None if args.close else f"{args.who}: {args.doing or doing}")
            if args.wait is not None:
                sys.exit(wait(target, args.wait, args.timeout, session_logs(target, args.profile)))
            return
        if args.command == "timings":
            print_timings(args.last)
            return
        if args.command == "deploy":
            deploy(lane_path(args.name), instance(args.source), args.profile, args.port, args.resolution)
        elif args.command == "check":
            target = lane_path(args.name)
            if not flat.is_flat(target):
                raise ValueError(f"Not a flat lane: {target}")
            data = metadata(target)
            failures = flat.check(target, Path(data["source"]), data["profile"], data["port"], data["resolution"],
                                  flat.SPOT_CHECKS)
            for failure in failures[:50]:
                print(failure)
            sys.exit(1 if failures else 0)
        elif args.command == "create":
            source = instance(args.source)
            require_instance(source)
            target = lane_path(args.name)
            if target.exists():
                raise ValueError(f"Already exists: {target}; use sync to re-mirror.")
            if not (source / CONFIG).is_file():
                raise ValueError(f"Source lacks DevBench config: {source / CONFIG}")
            mirror(target, reserve_port(target, source, extra={"role": role(source)}))
        elif args.command == "sync":
            target = lane_path(args.name)
            if target.is_symlink() or target.stat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                raise ValueError(f"Lane cannot be a junction or symlink: {target}")
            data = metadata(target)
            if not data["source"]:
                raise ValueError(f"{target.name} records no source: it is no copy of another instance.")
            source = Path(data["source"])
            refusal = sync_refusal(target, data, source)
            if refusal and not args.force:
                raise ValueError(f"Refusing to sync: {refusal}. Pass --force REASON to overwrite it anyway.")
            if refusal:
                SYNC_LOG.parent.mkdir(parents=True, exist_ok=True)
                with SYNC_LOG.open("a", encoding="utf-8") as log:
                    log.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} forced sync of {target.name} from {source}: "
                              f"{refusal}; reason: {args.force}\n")
            if flat.is_flat(target):
                deploy(target, source, None, None, None)
            else:
                mirror(target, data)
        elif args.command == "delete":
            target = lane_path(args.name)
            metadata(target)
            require_closed(target)
            flat.restore_documents(target)
            shutil.rmtree(target)
            print(f"Deleted {target}.")
        elif args.command == "swap":
            swap(instance(args.a), instance(args.b))
        elif args.command == "rename":
            rename(lane_path(args.old), lane_path(args.new))
        else:
            print("name\tsource\tlist\tsize (GiB)\tDevBench port\tlast sync")
            for path in sorted(LANES.glob("*/lane.toml")):
                data = metadata(path.parent)
                size = data["size_bytes"] if flat.is_flat(path.parent) else sum(file.stat().st_size for file in files(path.parent))
                kind = role(path.parent) + (" (reference)" if data.get("reference") else "")
                print(f"{path.parent.name}\t{data['source'] or 'none'}\t{kind}\t{size / 1024**3:.3f}\t{data['port']}\t"
                      f"{data['last_sync'] or 'incomplete'}")
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"lane: {error}\n")


if __name__ == "__main__":
    main()
