"""Workspace layout shared by the repo's scripts. Everything derives from the repo root, except
machine-specific tool locations, which come from tools/local.toml (see tools/local.example.toml)."""
import ctypes
import json
import os
import re
import subprocess
import tomllib
import uuid
from configparser import ConfigParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def instance_setting(instance: Path, section: str, key: str) -> str:
    """Read an MO2 setting without Qt's quotes or @ByteArray() wrapper."""
    ini = ConfigParser(interpolation=None, strict=False)
    ini.read(instance / "ModOrganizer.ini", encoding="utf-8-sig")
    value = ini.get(section, key, fallback="").strip().strip('"')
    return value[11:-1] if value.startswith("@ByteArray(") and value.endswith(")") else value


def instance_path(instance: Path, key: str, default: Path) -> Path:
    """Read an MO2 path without treating Qt's backslashes as Python escapes."""
    value = instance_setting(instance, "General" if key == "gamePath" else "Settings", key)
    if not value:
        return default
    value = re.sub(r"\\+", "/", value).replace("%BASE_DIR%", str(instance))
    path = Path(value)
    return path if path.is_absolute() else instance / path


def instance_processes(instance: Path | None = None) -> list[dict]:
    """Return MO2 and Skyrim processes, optionally scoped to an instance. A process whose path is unreadable
    counts as inside every instance, so callers refuse to act rather than guess."""
    command = (
        "$ErrorActionPreference='Stop'; @("
        "Get-CimInstance Win32_Process -Filter \"Name='ModOrganizer.exe' OR Name='SkyrimSE.exe'\" | "
        "Select-Object Name,ProcessId,ExecutablePath,CreationDate,ParentProcessId) | ConvertTo-Json -Compress"
    )
    result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                            capture_output=True, text=True, check=True,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    processes = json.loads(result.stdout.strip() or "[]")
    if isinstance(processes, dict):
        processes = [processes]
    return [process for process in processes
            if instance is None or not process.get("ExecutablePath")
            or Path(process["ExecutablePath"]).resolve().is_relative_to(instance.resolve())]


def documents() -> Path:
    """The user's Documents folder through the Windows known-folder API; OneDrive can move it."""
    folder = ctypes.create_string_buffer(uuid.UUID("FDD39AD0-238F-46AF-ADB4-6C85480369C7").bytes_le, 16)
    path = ctypes.c_wchar_p()
    if ctypes.windll.shell32.SHGetKnownFolderPath(folder, 0, None, ctypes.byref(path)):
        raise OSError("SHGetKnownFolderPath(FOLDERID_Documents) failed")
    try:
        return Path(path.value)
    finally:
        ctypes.windll.ole32.CoTaskMemFree(path)


def selected_profile(instance: Path) -> str:
    """The profile an MO2 instance runs, or ran last; MO2 records it when it selects a profile at startup."""
    profile = instance_setting(instance, "General", "selected_profile")
    if not profile:
        raise ValueError(f"No selected_profile in {instance / 'ModOrganizer.ini'}")
    return profile


def game_logs(instance: Path | None = None, profile: str | None = None) -> Path:
    """Where a game session writes its logs, laid out like Documents/My Games/Skyrim Special Edition: `SKSE` holds
    SKSE and plugin logs and Crash Logger's crash-*.log, `Logs/Script` holds Papyrus.0.log.

    An MO2 instance with the plugin PROFILE_LOGS_PLUGIN (source tools/dev/mo2/es_profile_logs.py) keeps the logs
    of its `Dev - *` profiles in `<profile>/logs`, except SKSE's own skse64.log: skse64_loader starts SKSE before
    usvfs hooks the game, so that one file always goes to the native folder. Other profiles, instances without the
    plugin and MO2-free games (`instance` None) write the native folder. `profile` defaults to the instance's selected profile."""
    if instance is not None and (instance / PROFILE_LOGS_PLUGIN).is_file():
        profile = profile or selected_profile(instance)
        if profile.startswith(DEV_PROFILE_PREFIX):
            return instance_path(instance, "profiles_directory", instance / "profiles") / profile / "logs"
    return documents() / "My Games" / "Skyrim Special Edition"


SKSE_LOG_NAMES = ("skse64.log", *(f"skse64.log{n}" for n in range(5)))
SKSE_HEADER = re.compile(r"SKSE64 runtime: initialize \(version = \S+ [0-9A-F]{8} ([0-9A-F]{16})")
PLUGIN_DIRECTORY = re.compile(r"(?m)^plugin directory = (.+?)\r?$")


def skse_log(game: Path, since: float) -> Path | None:
    """The skse64.log of the newest SKSE session that `game` (the folder holding SkyrimSE.exe) started at or after
    `since` (epoch seconds), or None. Every game, MO2's included, writes SKSE/skse64.log under game_logs() and holds
    it against other writers, so a game that starts while another runs writes skse64.log0, up to skse64.log4.
    The first line stamps the session's start and `plugin directory` names its game."""
    plugins = (game / "Data" / "SKSE" / "Plugins").resolve()
    found = []
    for name in SKSE_LOG_NAMES:
        path = game_logs() / "SKSE" / name
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except FileNotFoundError:
            continue
        header, directory = SKSE_HEADER.match(text), PLUGIN_DIRECTORY.search(text)
        if header and directory and Path(directory.group(1)).resolve() == plugins:
            started = int(header.group(1), 16) / 1e7 - 11644473600  # FILETIME: 100 ns ticks since 1601
            if started >= since:
                found.append((started, path))
    return max(found)[1] if found else None


MAIN = ROOT / "MO2"
DEV_PROFILE_PREFIX = "Dev - "
PROFILE_LOGS_PLUGIN = Path("plugins/es_profile_logs.py")  # relative to an MO2 instance
ORIGINAL = ROOT / "lanes" / "original"
MO2 = (ROOT / os.environ.get("ES_MO2", "MO2")).resolve()
DOWNLOADS = instance_path(MO2, "download_directory", MAIN / "downloads")
GAME = instance_path(MO2, "gamePath", MO2 / "Stock Game")
OUTPUTS = ROOT / "Outputs"
REPORTS = OUTPUTS / "reports"
WABBAJACK = OUTPUTS / "wabbajack output" / "eldersouls.wabbajack"
DATA = Path(__file__).resolve().parent / "data"
STATE_DIR = ROOT / ".scratch" / "reconstruct"
EDITOR_DEPLOYMENT = ROOT / ".scratch" / "facegen" / "editor-deployment"
_LOCAL_FILE = ROOT / "tools" / "local.toml"
_LOCAL = tomllib.loads(_LOCAL_FILE.read_text(encoding="utf-8")) if _LOCAL_FILE.exists() else {}

# None when tools/local.toml lacks "wabbajack"; only the archive and Nexus tools need it.
WJ_DIR = Path(_LOCAL["wabbajack"]) if "wabbajack" in _LOCAL else None
WJ_CLI = WJ_DIR / "cli" / "wabbajack-cli.exe" if WJ_DIR else None
SEVENZIP = WJ_DIR / "Extractors" / "windows-x64" / "7z.exe" if WJ_DIR else None


def local_path(key: str) -> Path:
    if key not in _LOCAL:
        raise SystemExit(f"Set '{key}' in {_LOCAL_FILE} (template: tools/local.example.toml).")
    return Path(_LOCAL[key])


def require_original() -> None:
    """Refuse to write the 1.5.3 reconstruction into the Classic instance."""
    if MO2 == MAIN:
        raise SystemExit("MO2 is the Classic instance; select the 1.5.3 reference with ES_MO2=lanes/original.")


def editor_deployment(instance: Path) -> dict[str, str]:
    """Creation Kit files that tools/upgrade/creation_kit.py deployed into an instance's game folder,
    as game-relative POSIX path -> SHA-256. Empty when the instance has no editor deployment."""
    if not instance.resolve().is_relative_to(ROOT):
        return {}
    marker = EDITOR_DEPLOYMENT / instance.resolve().relative_to(ROOT) / "manifest.json"
    if not marker.is_file():
        return {}
    return {rel: row["deployed"] for rel, row in json.loads(marker.read_text())["files"].items()}
