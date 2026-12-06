"""Restore Wyrmstooth's owned world height data in SWIFT's compatibility plugin.

Stage by default. Use --apply only with the selected MO2 instance closed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "reconstruct"))
from esp_edit import Plugin
from paths import MO2, ROOT, instance_processes

SOURCE = Path("mods/Skyrim Wayshrines - Immersive Fast Travel/WayshrinesIFTWyrmstooth.esp")
TERRAIN = Path("mods/Wyrmstooth/Wyrmstooth.esp")
SOURCE_SHA256 = "f3b2d4267124d1e29bae18095c5767c6de675d874b4aab7ece76b84895f5c44d"
TERRAIN_SHA256 = "77e2a56645f9931eb31436a929bad8cbba531c118a03a6b430a07f8a2d70a6ea"


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def world(plugin: Plugin, name: str):
    owners = [*plugin.masters, name]
    matches = [record for record in plugin.records()
               if record.type == "WRLD" and record.fid & 0xffffff == 0xd62
               and owners[record.fid >> 24].casefold() == "wyrmstooth.esp"]
    if len(matches) != 1:
        raise ValueError(f"Expected one Wyrmstooth world record in {name}")
    return matches[0]


def repair(terrain: Path, source: Path, output: Path) -> dict:
    owner, patch = Plugin(terrain), Plugin(source)
    owner_world, patch_world = world(owner, terrain.name), world(patch, source.name)
    payload = owner_world.get(b"MHDT")
    previous = patch_world.get(b"MHDT")
    if payload is None or previous is None:
        raise ValueError("Both world records must have MHDT data")
    original = {record.fid: record.raw for record in patch.records()}
    other_fields = [(tag, value) for tag, value in patch_world.subs if tag != b"MHDT"]
    patch_world.set(b"MHDT", payload)
    output.parent.mkdir(parents=True, exist_ok=True)
    patch.save(output)
    written = Plugin(output)
    actual_world = world(written, source.name)
    actual = {record.fid: record.raw for record in written.records()}
    if written.header.raw != patch.header.raw or written.masters != patch.masters or actual.keys() != original.keys():
        raise ValueError("Repair changed the plugin header or record identities")
    if actual_world.get(b"MHDT") != payload:
        raise ValueError("Written MHDT differs from Wyrmstooth's owned data")
    if [(tag, value) for tag, value in actual_world.subs if tag != b"MHDT"] != other_fields:
        raise ValueError("Repair changed another world field")
    if any(actual[key] != value for key, value in original.items() if key != patch_world.fid):
        raise ValueError("Repair changed another record")
    return {"record": "000D62:Wyrmstooth.esp", "subrecord": "MHDT", "bytes": len(payload),
            "changed_bytes": sum(a != b for a, b in zip(previous, payload)) + abs(len(previous) - len(payload)),
            "owner_sha256": digest(terrain), "source_sha256": digest(source), "output_sha256": digest(output),
            "payload_sha256": hashlib.sha256(payload).hexdigest(), "unowned_records_unchanged": len(original) - 1}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, default=ROOT / ".scratch/wayshrine-height")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    state = args.state.resolve()
    source, terrain = MO2 / SOURCE, MO2 / TERRAIN
    if digest(terrain) != TERRAIN_SHA256:
        raise ValueError("Wyrmstooth input changed; review and rebase the repair")
    original = state / "originals" / source.name
    if not original.exists():
        if digest(source) != SOURCE_SHA256:
            raise ValueError("SWIFT input changed; review and rebase the repair")
        original.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, original)
    if digest(original) != SOURCE_SHA256:
        raise ValueError("Preserved SWIFT input changed")
    output = state / "output" / source.name
    receipt = repair(terrain, original, output)
    if digest(source) not in {SOURCE_SHA256, receipt["output_sha256"]}:
        raise ValueError("Installed SWIFT plugin has an unreviewed change")
    if args.apply:
        if instance_processes(MO2):
            raise ValueError("Close the selected MO2 instance before installing")
        pending = source.with_suffix(".release-pending")
        shutil.copy2(output, pending)
        pending.replace(source)
        if digest(source) != receipt["output_sha256"]:
            raise ValueError("Installed source differs from the staged repair")
    receipt["applied"] = args.apply
    (state / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
