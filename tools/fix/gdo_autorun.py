"""Stage the inherited ACC guard-warning correction; never install it.

The input is the unmodified Elder Souls 1.5.3 Autorun.txt. Installation requires
approval of the warning-behavior change and a closed selected instance.
"""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
INPUT_SHA256 = "5cc6b1ab5283780943dc281f5cc6b3daeae36291b3e5cc0255306b4e9142a993"
OLD = b"set GDODisableWarning to 1"
NEW = b"set GDOShoutWarning to 0"

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=ROOT / "lanes/original/mods/ACC - Autorun Console Commands/Autorun.txt")
    parser.add_argument("--output", type=Path, default=ROOT / ".scratch/gdo-autorun/staged/Autorun.txt")
    args = parser.parse_args()
    source = args.input.read_bytes()
    if hashlib.sha256(source).hexdigest() != INPUT_SHA256:
        parser.error("Autorun input SHA-256 mismatch; recheck the upstream setting before rebasing")
    if source.count(OLD) != 1:
        parser.error("Expected exactly one inherited guard-warning command")
    if args.output.resolve().is_relative_to(ROOT / "MO2") or args.output.resolve().is_relative_to(ROOT / "lanes"):
        parser.error("Output must be staged outside installed instances")
    output = source.replace(OLD, NEW)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(output)
    print(f"Staged {args.output.relative_to(ROOT) if args.output.is_relative_to(ROOT) else args.output}")
    print(f"SHA-256 {hashlib.sha256(output).hexdigest()}")
