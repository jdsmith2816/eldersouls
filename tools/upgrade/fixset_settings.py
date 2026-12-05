"""Place the list-owned Scrambled Bugs JSON beside its DLL.

Scrambled Bugs 21 opens ScrambledBugs.json next to the DLL file. A higher-priority
mod's copy is not the file it parses.
"""
from __future__ import annotations

from pathlib import Path

SOURCE = Path(__file__).resolve().parent / "fixset/shared/SKSE/Plugins/ScrambledBugs.json"
DEST = Path("Scrambled Bugs") / "SKSE/Plugins/ScrambledBugs.json"


def preflight(mo2, dry) -> None:
    if not SOURCE.is_file():
        raise FileNotFoundError(SOURCE)


def apply(mo2, dry) -> None:
    target = Path(mo2) / "mods" / DEST
    if dry:
        print(f"hook      copy {SOURCE.name} beside ScrambledBugs.dll")
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(SOURCE.read_bytes())
    print(f"hook      {DEST.as_posix()}")
