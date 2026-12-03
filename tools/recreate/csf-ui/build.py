"""Patch Dear Diary's StatsMenu for short custom-skill arrays, preserving its artwork."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import zlib

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parents[1] / "reconstruct"))
from paths import MO2
INPUT_SHA256 = "658999cc9921ff5e2b5c9a604d701e2a52a89fde7791c75ea4ba3b1b2a035a1a"


def tags(path: Path) -> list[tuple[int, bytes]]:
    data = path.read_bytes()
    if data[:3] == b"CWS":
        data = data[:8] + zlib.decompress(data[8:])
    elif data[:3] != b"FWS":
        raise ValueError(f"Unsupported SWF compression in {path}")
    rect_bytes = (5 + 4 * (data[8] >> 3) + 7) // 8
    offset = 8 + rect_bytes + 4
    result = []
    while offset < len(data):
        (header,) = struct.unpack_from("<H", data, offset)
        offset += 2
        size = header & 63
        if size == 63:
            (size,) = struct.unpack_from("<I", data, offset)
            offset += 4
        result.append((header >> 6, data[offset:offset + size]))
        offset += size
    return result


def apply_patch(script: str, patch: str) -> str:
    lines = patch.splitlines(keepends=True)
    if not lines or any(line[0] not in " +-" for line in lines):
        raise ValueError("StatsMenu.patch must contain only context, added, and removed lines")
    anchor = "".join(line[1:] for line in lines if not line.startswith("+"))
    replacement = "".join(line[1:] for line in lines if not line.startswith("-"))
    matches = script.count(anchor) if anchor else 0
    if matches != 1:
        raise ValueError(f"StatsMenu.patch anchor must match exactly once, got {matches}")
    return script.replace(anchor, replacement, 1)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ffdec", required=True, type=Path, help="Path to ffdec.jar")
    args = parser.parse_args()
    source = MO2 / "mods/Dear Diary/interface/statsmenu.swf"
    output = ROOT / "dist/interface/statsmenu.swf"
    output.parent.mkdir(parents=True, exist_ok=True)
    if hashlib.sha256(source.read_bytes()).hexdigest() != INPUT_SHA256:
        raise ValueError("The input is not the pinned Dear Diary 3.0 Extended UI 16:9 SWF")
    ffdec = ["java", "-Djna.nosys=true", "-jar", str(args.ffdec.resolve())]
    commands = []
    with tempfile.TemporaryDirectory(prefix="es-csf-ui-") as temporary:
        work = Path(temporary).resolve()
        if work.is_relative_to(ROOT.parents[2]):
            raise ValueError("The temporary directory must be outside the repository; set TEMP")
        export = work / "export"
        scripts = work / "import"
        commands.append(ffdec + ["-onerror", "abort", "-export", "script",
                                  str(export), str(source)])
        with (ROOT / "dist/build.log").open("w", encoding="utf-8") as log:
            run = subprocess.run(commands[-1], capture_output=True, text=True)
            log.write(run.stdout + run.stderr)
            print(run.stdout + run.stderr, end="")
            run.check_returncode()
            script = export / "scripts/__Packages/StatsMenu.as"
            patched = scripts / "__Packages/StatsMenu.as"
            patched.parent.mkdir(parents=True)
            patched.write_text(apply_patch(script.read_text(encoding="utf-8"),
                                           (ROOT / "StatsMenu.patch").read_text(encoding="utf-8")),
                               encoding="utf-8", newline="\n")
            commands.append(ffdec + ["-importScript", str(source), str(output), str(scripts)])
            run = subprocess.run(commands[-1], capture_output=True, text=True)
            log.write(run.stdout + run.stderr)
            print(run.stdout + run.stderr, end="")
            run.check_returncode()
    original_tags, output_tags = tags(source), tags(output)
    if len(original_tags) != len(output_tags):
        raise ValueError("The SWF tag count changed")
    changed = [{"index": i, "tagCode": old[0]} for i, (old, new) in
               enumerate(zip(original_tags, output_tags)) if old != new]
    if len(changed) != 1 or changed[0]["tagCode"] != 59:
        raise ValueError(f"Expected only one DoInitAction change, got {changed}")
    audit = {"inputSha256": INPUT_SHA256,
             "outputSha256": hashlib.sha256(output.read_bytes()).hexdigest(),
             "outputBytes": output.stat().st_size, "changedTags": changed,
             "unchangedNonScriptTags": True, "runtimeVerified": False,
             "commands": commands}
    (ROOT / "dist/build-audit.json").write_text(json.dumps(audit, indent=2), encoding="utf-8")
    print(json.dumps(audit, indent=2))


if __name__ == "__main__":
    main()
