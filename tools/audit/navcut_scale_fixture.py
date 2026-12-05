"""Stage a dev-only short-distance copy of Skyrim's DefaultFollowPlayerRun package."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/dev"))
import lane
sys.path.insert(0, str(ROOT / "tools/audit"))
import tree_clipping as clipping

OUT = ROOT / ".scratch/navcut-scale/fixture"
NAME = "Navcut Scale Fixture.esp"


def sub(tag, data):
    return tag+struct.pack("<H", len(data))+data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", action="store_true")
    args = parser.parse_args()
    source = next(p for p in clipping.release(clipping.MO2, "1. Elder Souls") if p.name.casefold() == "skyrim.esm")
    package = next(r for r, _, _ in clipping.records(source, {b"PACK"}) if r.text(b"EDID") == "DefaultFollowPlayerRun")
    original_hash = hashlib.sha256(package.raw).hexdigest()
    source_id = package.fid
    # Keep the vanilla package procedure and player target. Only shorten its follow distances.
    fields, distances = [], []
    for tag, data in package.subs:
        if tag == b"EDID":
            data = b"NavcutScaleFollowPlayer32\0"
        elif tag == b"CNAM" and len(data) == 4 and len(distances) < 2:
            distances.append(struct.unpack("<f", data)[0])
            data = struct.pack("<f", 32 if len(distances) == 1 else 64)
        fields.append((tag, data))
    if distances != [128.0, 512.0]:
        raise ValueError(f"Unexpected vanilla follow distances: {distances}")
    package.subs = fields
    package.raw = package.raw[:12]+struct.pack("<I", 0x01000800)+package.raw[16:]
    package.dirty = True
    raw = package.to_bytes()
    body = sub(b"HEDR", struct.pack("<fII", 1.7, 1, 0x801))+sub(b"CNAM", b"Navcut scale test fixture\0")
    body += sub(b"MAST", b"Skyrim.esm\0")+sub(b"DATA", bytes(8))
    header = struct.pack("<4sIIIIHH", b"TES4", len(body), 0x200, 0, 0, 44, 0)+body
    group = struct.pack("<4sI4siHHHH", b"GRUP", 24+len(raw), b"PACK", 0, 0, 0, 0, 0)+raw
    OUT.mkdir(parents=True, exist_ok=True)
    target = OUT / NAME
    target.write_bytes(header+group)
    check = next(r for r, _, _ in clipping.records(target, {b"PACK"}))
    if check.fid != 0x01000800 or check.text(b"EDID") != "NavcutScaleFollowPlayer32":
        raise ValueError("Fixture package readback failed")
    receipt = {"source": str(source.relative_to(ROOT)), "source_form": f"0x{source_id:08X}", "source_record_sha256": original_hash,
               "output_sha256": hashlib.sha256(target.read_bytes()).hexdigest(), "package_local_id": "0x800",
               "vanilla_distances": distances, "fixture_distances": [32, 64], "target": "player", "dev_only": True}
    (OUT / "receipt.json").write_text(json.dumps(receipt, indent=2), encoding="utf-8")
    print(json.dumps(receipt, indent=2))
    if args.install:
        lane.require_closed(ROOT / "MO2")
        mod_name = "Navcut Scale Fixture (dev only)"
        mod = ROOT / "MO2/mods" / mod_name
        mod.mkdir(exist_ok=True)
        staged = mod / (NAME+".pending")
        staged.write_bytes(target.read_bytes())
        staged.replace(mod / NAME)
        for arm in "ABC":
            profile = ROOT / "MO2/profiles" / f"Dev - Navcut {arm}"
            for filename, entry in (("modlist.txt", "+"+mod_name), ("plugins.txt", "*"+NAME), ("loadorder.txt", NAME)):
                path = profile / filename
                lines = path.read_text(encoding="utf-8-sig").splitlines()
                if entry not in lines:
                    lines.append(entry)
                    path.write_text("\n".join(lines)+"\n", encoding="utf-8")


if __name__ == "__main__":
    main()
