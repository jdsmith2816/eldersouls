"""Workspace layout shared by the repo's scripts. Everything derives from the repo root, except
machine-specific tool locations, which come from tools/local.toml (see tools/local.example.toml)."""
import json
import os
import re
import subprocess
import tomllib
from configparser import ConfigParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def instance_path(instance: Path, key: str, default: Path) -> Path:
    """Read an MO2 path without treating Qt's backslashes as Python escapes."""
    ini = ConfigParser(interpolation=None, strict=False)
    ini.read(instance / "ModOrganizer.ini", encoding="utf-8-sig")
    section = "General" if key == "gamePath" else "Settings"
    value = ini.get(section, key, fallback="").strip().strip('"')
    if not value:
        return default
    if value.startswith("@ByteArray(") and value.endswith(")"):
        value = value[11:-1]
    value = re.sub(r"\\+", "/", value).replace("%BASE_DIR%", str(instance))
    path = Path(value)
    return path if path.is_absolute() else instance / path


def instance_processes(instance: Path | None = None) -> list[dict]:
    """Return MO2 and Skyrim processes, optionally scoped to an instance. A process whose path is unreadable
    counts as inside every instance, so callers refuse to act rather than guess."""
    command = (
        "$ErrorActionPreference='Stop'; @("
        "Get-CimInstance Win32_Process -Filter \"Name='ModOrganizer.exe' OR Name='SkyrimSE.exe'\" | "
        "Select-Object Name,ProcessId,ExecutablePath) | ConvertTo-Json -Compress"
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


MAIN = ROOT / "MO2"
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
