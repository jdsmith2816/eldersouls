"""Fail when a repo file names a workstation path: a drive letter, a colon, then a slash or backslash.

Repo files use repo-relative paths; machine-specific locations live in tools/local.toml.
Checks tracked files and new files git would track. Usage: python tools/check_paths.py
"""

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DRIVE_PATH = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]:[\\/]")
EXEMPT = {"tools/local.example.toml", "README.md"}  # the player guide gives example install paths


def repo_files() -> list[str]:
    out = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard"],
                         cwd=ROOT, capture_output=True, text=True, check=True).stdout
    return [f for f in out.splitlines() if f not in EXEMPT and (ROOT / f).is_file()]


def main() -> int:
    hits = 0
    for rel in repo_files():
        data = (ROOT / rel).read_bytes()
        if b"\0" in data[:8192]:
            continue
        for n, line in enumerate(data.decode("utf-8", "replace").splitlines(), 1):
            if DRIVE_PATH.search(line):
                hits += 1
                print(f"{rel}:{n}: {line.strip()[:160]}")
    print(f"{hits} workstation paths")
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main())
