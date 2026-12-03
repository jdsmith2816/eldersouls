"""Build a 1.6.1170 Stock Game and the cleaned 1.6.1170 masters from the Steam 1.7.104 install.

Applies Skyrim Runtime Swapper's hdiffpatch forward patches once, permanently (no launch-time
swap): the "Best of All Worlds" package for Stock Game, and the "BoAW-Clean" package (SSEEdit
Quick Auto Clean output) for the masters that the "Cleaned Vanilla ESMs" mod holds. Every source
and result is checked against the package manifest's SHA-256.

Usage:
    python tools/upgrade/stock_game.py --boaw <dir> --boaw-clean <dir> --out <dir> --cleaned <dir>
`--boaw` and `--boaw-clean` are the extracted Nexus packages (mod 189855). `--out` receives the
Stock Game; `--cleaned` receives the cleaned masters. Both must not exist yet.
Needs `steam_game` in tools/local.toml and `hpatchz` (hdiffpatch) on PATH.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "reconstruct"))
from paths import local_path  # noqa: E402

# Steam files that are not game content: Creation Club and editor caches stay out of Stock Game.
EXCLUDE_DATA = ("cc", "_resourcepack.", "sseedit cache")
CLEANED_MASTERS = ("Data/Update.esm", "Data/Dawnguard.esm", "Data/HearthFires.esm", "Data/Dragonborn.esm")


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def copy_steam(steam: Path, out: Path) -> None:
    def ignore(directory: str, names: list[str]) -> list[str]:
        if Path(directory).resolve() == (steam / "Data").resolve():
            return [n for n in names if n.lower().startswith(EXCLUDE_DATA)]
        return []
    shutil.copytree(steam, out, ignore=ignore)


def apply_patches(package: Path, source_root: Path, dest_root: Path, only: tuple[str, ...] | None = None) -> None:
    manifest = json.loads((package / "RuntimeSwap" / "manifest.json").read_text(encoding="utf-8"))
    for entry in manifest["files"]:
        rel = entry["path"]
        if only is not None and rel not in only:
            continue
        src, dst = source_root / rel, dest_root / rel
        if sha256(src) != entry["sourceSha256"]:
            sys.exit(f"{src}: not the 1.7.104 file the package expects")
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_name(dst.name + ".patched")
        patch = package / "RuntimeSwap" / "patches" / entry["forwardPatch"]
        subprocess.run(["hpatchz", "-f", str(src), str(patch), str(tmp)], check=True, capture_output=True)
        if sha256(tmp) != entry["targetSha256"]:
            sys.exit(f"{rel}: patched result does not match the package's 1.6.1170 hash")
        tmp.replace(dst)
        print(f"patched {rel}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--boaw", type=Path, required=True)
    ap.add_argument("--boaw-clean", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--cleaned", type=Path, required=True)
    args = ap.parse_args()
    steam = local_path("steam_game")
    for target in (args.out, args.cleaned):
        if target.exists():
            sys.exit(f"{target} exists; build into a new folder")
    copy_steam(steam, args.out)
    apply_patches(args.boaw, steam, args.out)
    apply_patches(args.boaw_clean, steam, args.cleaned, CLEANED_MASTERS)
    for rel in CLEANED_MASTERS:
        shutil.move(args.cleaned / rel, args.cleaned / Path(rel).name)
    (args.cleaned / "Data").rmdir()
    print(f"Stock Game: {args.out}\nCleaned masters: {args.cleaned}")


if __name__ == "__main__":
    main()
