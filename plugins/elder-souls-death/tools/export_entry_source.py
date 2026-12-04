"""Recreate PEX-only entry sources with the provisioned, hash-pinned Papyrus export tool."""
from __future__ import annotations

import hashlib
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools/reconstruct"))
from paths import local_path

EXPORT_TOOL_SHA256 = "450d9c74dade66331d573cfad881ef3e55384b5478e019af6d90a82378d1a1ec"


def verify(data: bytes, expected: str, label: str) -> bytes:
    actual = hashlib.sha256(data).hexdigest()
    if actual != expected:
        raise ValueError(f"Pinned {label} changed: expected {expected}, found {actual}")
    return data


def prepare(pin: dict) -> bytes:
    from build_script_overrides import checked_input

    provider = pin["winning_pex"]
    source = provider["path"] + ("::" + provider["member"] if provider["member"] else "")
    raw = checked_input(source, pin["winning_pex_sha256"])
    tool = local_path("papyrus_export")
    verify(tool.read_bytes(), EXPORT_TOOL_SHA256, "Papyrus export tool")
    work = ROOT / ".scratch/death-entry/export-input"
    work.mkdir(parents=True, exist_ok=True)
    destination = ROOT / pin["upstream_source"]
    destination.parent.mkdir(parents=True, exist_ok=True)
    pex = work / (destination.stem + ".pex")
    pex.write_bytes(raw)
    destination.unlink(missing_ok=True)
    subprocess.run([str(tool), str(pex), "--psc", str(destination.parent), "--no-debug-line"],
                   check=True, capture_output=True, text=True)
    return verify(destination.read_bytes(), pin["upstream_source_sha256"], "exported source")
