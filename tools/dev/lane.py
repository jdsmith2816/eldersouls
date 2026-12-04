"""Full-copy portable MO2 lanes with isolated, non-activating Explorer launches."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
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
from paths import ROOT, instance_path, instance_processes  # noqa: E402

LANES = ROOT / "lanes"
MAIN = ROOT / "MO2"
SHARED = MAIN / "downloads"
EXCLUDED = {"downloads", "crashdumps", "logs", "webcache"}
CONFIG = Path("mods/DevBench (dev only)/SKSE/Plugins/devbench/config.json")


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


def save_metadata(path: Path, data: dict) -> None:
    text = "".join(f"{key} = {json.dumps(value, ensure_ascii=False)}\n" for key, value in data.items())
    pending = path / "lane.toml.tmp"
    pending.write_text(text, encoding="utf-8")
    pending.replace(path / "lane.toml")


@contextmanager
def port_lock():
    import msvcrt
    LANES.mkdir(exist_ok=True)
    with (LANES / ".port.lock").open("a+b") as lock:
        lock.write(b"\0")
        lock.flush()
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        try:
            yield
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


def reserve_port(path: Path, source: Path) -> dict:
    with port_lock():
        used = set()
        for other in [MAIN, *sorted(LANES.iterdir())]:
            if (other / "lane.toml").is_file():
                used.add(metadata(other)["port"])
            if (other / CONFIG).is_file():
                used.add(json.loads((other / CONFIG).read_text(encoding="utf-8-sig")).get("port", 8920))
        for port in range(8920, 65536):
            if port in used:
                continue
            with socket.socket() as probe:
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                try:
                    probe.bind(("127.0.0.1", port))
                except OSError:
                    continue
            data = {"source": str(source), "port": port, "last_sync": "", "size_bytes": 0}
            path.mkdir()
            save_metadata(path, data)
            return data
    raise ValueError("No free DevBench port at or above 8920.")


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


def swap(a: Path, b: Path) -> None:
    if a == b or a.is_relative_to(b) or b.is_relative_to(a):
        raise ValueError("Swap needs two separate instances.")
    if any(path != MAIN and path.parent != LANES for path in (a, b)):
        raise ValueError("Swap accepts MO2 or a lane name.")
    for path in (a, b):
        require_instance(path)
    require_closed(a, b)
    downloads = {a: instance_path(a, "download_directory", SHARED), b: instance_path(b, "download_directory", SHARED)}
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
        if (new / "lane.toml").is_file():
            data = metadata(new)
            origin = Path(data["source"])
            data["source"] = str(b if origin == a else a if origin == b else origin)
            save_metadata(new, data)
        elif new.parent == LANES:
            config = json.loads((new / CONFIG).read_text(encoding="utf-8-sig"))
            save_metadata(new, {"source": str(MAIN), "port": config["port"], "last_sync": "", "size_bytes": 0})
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
    for path in LANES.glob("*/lane.toml"):
        data = metadata(path.parent)
        if Path(data["source"]) == old:
            data["source"] = str(new)
            save_metadata(path.parent, data)
    print(f"Renamed {old} to {new}.")


def close_processes(target: Path, name: str) -> list[dict]:
    processes = instance_processes(target)
    unknown = [process["ProcessId"] for process in processes if not process.get("ExecutablePath")]
    if unknown:
        # CIM can return a pathless row for a process that exited during enumeration.
        # Recheck existence without reading its path before treating it as an unknown instance.
        query = " OR ".join(f"ProcessId={int(pid)}" for pid in unknown)
        command = (
            "$ErrorActionPreference='Stop'; @("
            f"Get-CimInstance Win32_Process -Filter \"{query}\" | "
            "Select-Object -ExpandProperty ProcessId) | ConvertTo-Json -Compress"
        )
        result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                                capture_output=True, text=True, check=True,
                                creationflags=subprocess.CREATE_NO_WINDOW)
        live = json.loads(result.stdout.strip() or "[]")
        if live:
            raise ValueError("Cannot read an MO2 or Skyrim process path; refusing to affect an unknown instance.")
        processes = [process for process in processes if process.get("ExecutablePath")]
    return [process for process in processes if process["Name"].casefold() == name.casefold()]


def wait_closed(target: Path, name: str, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while close_processes(target, name):
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.25)
    return True


def process_action(target: Path, name: str, action: str) -> None:
    for process in close_processes(target, name):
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


def devbench_quit(target: Path) -> None:
    config = target / CONFIG
    if not config.is_file():
        return
    port = int(json.loads(config.read_text(encoding="utf-8-sig")).get("port", 8920))
    if not 1 <= port <= 65535:
        raise ValueError(f"Invalid DevBench port in {config}")
    games = {process["ProcessId"] for process in close_processes(target, "SkyrimSE.exe")}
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
    close_processes(target, "SkyrimSE.exe")
    close_tools(target)
    if close_processes(target, "SkyrimSE.exe"):
        devbench_quit(target)
        if not wait_closed(target, "SkyrimSE.exe", 5):
            process_action(target, "SkyrimSE.exe", "window")
            if not wait_closed(target, "SkyrimSE.exe", 5):
                process_action(target, "SkyrimSE.exe", "terminate")
                if not wait_closed(target, "SkyrimSE.exe", 5):
                    raise ValueError("Skyrim did not exit; leaving MO2 running.")
    if close_processes(target, "SkyrimSE.exe"):
        raise ValueError("Skyrim is still running; leaving MO2 running.")
    process_action(target, "ModOrganizer.exe", "close")
    deadline = time.monotonic() + 15
    while organizers := close_processes(target, "ModOrganizer.exe"):
        if close_processes(target, "SkyrimSE.exe"):
            raise ValueError("Skyrim is still running; refusing to answer MO2's exit dialog.")
        for process in organizers:
            answer_exit_dialog(process["ProcessId"])
        if time.monotonic() >= deadline:
            raise ValueError("MO2 did not exit within 15 seconds; leaving it running.")
        time.sleep(0.25)
    print(f"Skyrim and MO2 closed in {target}.")


def launch(target: Path, profile: str | None, executable: str | None, close: bool) -> None:
    require_instance(target)
    if close:
        close_instance(target)
        return
    all_processes = instance_processes()
    if all_processes:
        blockers = "\n".join(
            f"  {process['Name']} (PID {process['ProcessId']}): "
            f"{process.get('ExecutablePath') or '<unreadable path>'}"
            for process in all_processes
        )
        raise ValueError(
            "Only one MO2 instance may run at a time. MO2 shares its usvfs instance across lanes; "
            "a second MO2 can crash a running game. Close these processes before launching:\n"
            + blockers
        )
    for value in (profile, executable):
        if value is not None and (not value or any(char in value for char in '"\r\n')):
            raise ValueError("Profile and executable titles must be nonempty and cannot contain quotes or newlines.")
    if profile is not None and not (target / "profiles" / profile).is_dir():
        raise ValueError(f"Profile does not exist: {target / 'profiles' / profile}")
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
    arguments = [str(target / "ModOrganizer.exe")]
    if profile is not None:
        arguments.extend(["-p", profile])
    if executable is not None:
        arguments.append(f"moshortcut://:{executable}")
    command = subprocess.list2cmdline(arguments).replace('"', '""')
    folder = ROOT / ".scratch" / "launch"
    folder.mkdir(parents=True, exist_ok=True)
    script = folder / f"{target.name}-{uuid.uuid4().hex}.vbs"
    script.write_text(
        'Set shell = CreateObject("WScript.Shell")\r\n'
        f'shell.CurrentDirectory = "{target}"\r\n'
        f'shell.Run "{command}", 7, True\r\n',
        encoding="utf-16", newline="",
    )
    subprocess.Popen(["explorer.exe", str(script)], creationflags=subprocess.CREATE_NO_WINDOW)
    print(f"Launch requested for {target} via {script}.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create", help="full-copy an instance into a new lane")
    create.add_argument("name")
    create.add_argument("--from", dest="source", default="MO2", help="source instance path or lane name (default: MO2)")
    for name in ("sync", "delete"):
        command = commands.add_parser(name, help="re-mirror the recorded source" if name == "sync" else "delete a closed lane")
        command.add_argument("name")
    commands.add_parser("list", help="show source, size, DevBench port and last sync")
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
    args = parser.parse_args()
    try:
        if args.command == "launch":
            if args.close and (args.profile is not None or args.exe is not None):
                raise ValueError("--close cannot be combined with --profile or --exe.")
            target = MAIN if args.instance.casefold() == "main" else lane_path(args.instance)
            launch(target, args.profile, args.exe, args.close)
            return
        if args.command == "create":
            source = instance(args.source)
            require_instance(source)
            target = lane_path(args.name)
            if target.exists():
                raise ValueError(f"Already exists: {target}; use sync to re-mirror.")
            if not (source / CONFIG).is_file():
                raise ValueError(f"Source lacks DevBench config: {source / CONFIG}")
            mirror(target, reserve_port(target, source))
        elif args.command == "sync":
            target = lane_path(args.name)
            if target.is_symlink() or target.stat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                raise ValueError(f"Lane cannot be a junction or symlink: {target}")
            mirror(target, metadata(target))
        elif args.command == "delete":
            target = lane_path(args.name)
            metadata(target)
            require_closed(target)
            shutil.rmtree(target)
            print(f"Deleted {target}.")
        elif args.command == "swap":
            swap(instance(args.a), instance(args.b))
        elif args.command == "rename":
            rename(lane_path(args.old), lane_path(args.new))
        else:
            print("name\tsource\tsize (GiB)\tDevBench port\tlast sync")
            for path in sorted(LANES.glob("*/lane.toml")):
                data = metadata(path.parent)
                size = sum(file.stat().st_size for file in files(path.parent))
                print(f"{path.parent.name}\t{data['source']}\t{size / 1024**3:.3f}\t{data['port']}\t{data['last_sync'] or 'incomplete'}")
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"lane: {error}\n")


if __name__ == "__main__":
    main()
