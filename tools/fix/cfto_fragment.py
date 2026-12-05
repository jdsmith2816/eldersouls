"""Build CFTO's missing ferry fragment as a renamed, opcode-identical sibling PEX.

Run before applying Elder Souls - CFTO Missing Fragment from the manifest.
Only the generated PEX goes into the mod; exported code never ships as source.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.audit.export_integrity import compare_functions, papyrus
from tools.fix.serana.pex import Reader
from tools.reconstruct.paths import DOWNLOADS, SEVENZIP

ARCHIVE = "Carriage and Ferry Travel Overhaul-8379-2-0.7z"
ARCHIVE_SHA256 = "2363f042c0a29c91db0e3562817c023579c26f9ef5656b6958174d21478147c6"
MEMBER = "Scripts/KmodFerryWindhelmScript01.pex"
DONOR_SHA256 = "9d3f86d3b90d13b36ee754d9a4b244240282a4392d8ffd89aa7f6ec2916c6429"
DONOR = "KmodFerryWindhelmScript01"
TARGET = "TIF__051F5F71"
OUT = ROOT / ".scratch/cfto-fragment"


def rebuild(data: bytes) -> tuple[bytes, list[dict]]:
    if hashlib.sha256(data).hexdigest() != DONOR_SHA256:
        raise ValueError("CFTO donor SHA-256 mismatch")
    reader = Reader(data)
    reader.pos = 16
    for _ in range(3):
        reader.wstring()
    matches = []
    for _ in range(reader.take("H")):
        start = reader.pos
        if reader.wstring() == DONOR:
            matches.append((start, reader.pos))
    if len(matches) != 1:
        raise ValueError("Expected one CFTO class-name string")
    start, end = matches[0]
    name = TARGET.encode("cp1252")
    # All indices, debug references, object sizes and executable bytes stay intact.
    rebuilt = data[:start] + struct.pack(">H", len(name)) + name + data[end:]
    parsed = papyrus.pex(rebuilt)
    if [obj["name"] for obj in parsed["objects"]] != [TARGET]:
        raise ValueError("CFTO output has an unexpected class")
    functions = compare_functions(data, rebuilt, "", "")
    if not functions or any(row["status"] != "unchanged" for row in functions):
        raise ValueError("CFTO fragment opcodes changed")
    original = papyrus.pex(data)["objects"][0]
    if any(original[key] != parsed["objects"][0][key] for key in ("parent", "properties", "variables")):
        raise ValueError("CFTO fragment properties changed")
    return rebuilt, functions


def build(archive: Path, out: Path = OUT) -> dict:
    if out.resolve().is_relative_to(ROOT / "MO2"):
        raise ValueError("Build output must be staged outside MO2")
    with archive.open("rb") as stream:
        actual = hashlib.file_digest(stream, "sha256").hexdigest()
    if actual != ARCHIVE_SHA256:
        raise ValueError("CFTO archive SHA-256 mismatch")
    donor = subprocess.run([str(SEVENZIP), "e", "-so", str(archive), MEMBER],
                           check=True, capture_output=True).stdout
    rebuilt, functions = rebuild(donor)
    destination = out / "mod/Scripts" / (TARGET + ".pex")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(rebuilt)
    report = dict(archive_sha256=actual, member=MEMBER, donor_sha256=DONOR_SHA256,
                  rebuilt_sha256=hashlib.sha256(rebuilt).hexdigest(), functions=functions,
                  properties_preserved=True, class_name=TARGET, pex_only=True)
    (out / "integrity.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=DOWNLOADS / ARCHIVE)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    print(json.dumps(build(args.archive, args.out), indent=2))
