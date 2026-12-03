"""Workspace layout shared by the repo's scripts. Everything derives from the repo root, except
machine-specific tool locations, which come from tools/local.toml (see tools/local.example.toml)."""
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MO2 = ROOT / "MO2"
DOWNLOADS = MO2 / "downloads"
GAME = MO2 / "Stock Game"
OUTPUTS = ROOT / "Outputs"
REPORTS = OUTPUTS / "reports"
WABBAJACK = OUTPUTS / "wabbajack output" / "eldersouls.wabbajack"
DATA = Path(__file__).resolve().parent / "data"
STATE_DIR = ROOT / ".scratch" / "reconstruct"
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
