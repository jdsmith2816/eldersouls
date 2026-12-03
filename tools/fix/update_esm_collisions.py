"""Repair Classic's Update.esm injection collision from immutable installed originals.

Usage: python tools/fix/update_esm_collisions.py --apply
Without --apply, produce and verify the patched files without changing the lane.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

from injection_inventory import inventory
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "reconstruct"))
from paths import ROOT, instance_processes

SOURCES = {
    "mods/Forceful Tongue - Shouts Overhaul/Forceful Tongue.esp": "559aca8251ad45654041f43f916f4eacf0d68d5bc321f1f4e8515f3929d8fcdc",
    "mods/Forceful Tongue - Dragonborn Perk Tree/Forceful Tongue - Dragonborn.esp": "51b7f244d2696ac774892cdaf930ba202bfdeb7cecb42a1cb7e481c65c1a1b78",
    "mods/Forceful Tongue - Dragonborn Perk Tree/NetScriptFramework/Plugins/CustomSkill.Dragonborn.config.txt": "365712d6a418f13f34e90bec5c2d9e81a3e55eb983c693e002049c6c42d747fc",
}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def original(lane, state, rel, expected):
    backup = state / "originals" / rel
    source = lane / rel
    if not backup.exists():
        if digest(source) != expected:
            raise ValueError(f"Installed original changed: {rel}")
        backup.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, backup)
    if digest(backup) != expected:
        raise ValueError(f"Original backup changed: {backup}")
    return backup


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lane", type=Path, default=ROOT / "lanes" / "classic")
    parser.add_argument("--state", type=Path, default=ROOT / ".scratch" / "update-esm-collisions")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    lane, state = args.lane.resolve(), args.state.resolve()
    if instance_processes(lane):
        raise ValueError("Close this lane through tools/dev/lane.py before patching")
    state.mkdir(parents=True, exist_ok=True)
    originals = {rel: original(lane, state, rel, expected) for rel, expected in SOURCES.items()}
    data = inventory(lane, "1. Elder Souls")
    by_name = {Path(rel).name.casefold(): rel for rel in SOURCES if rel.endswith(".esp")}
    plan = {"mappings": [{"old": "0030A7:Update.esm", "new": "000812:Forceful Tongue.esp"}], "plugins": []}
    for plugin in data["plugins"]:
        rel = by_name.get(plugin["name"].casefold())
        plan["plugins"].append({"input": str(originals[rel]) if rel else plugin["path"],
                                "output": str(state / "staged" / plugin["name"])})
    # The new own-plugin ID must not shadow any unrelated record or override.
    for plugin in data["plugins"]:
        for record in plugin["records"]:
            if record["owner"].casefold() == "forceful tongue.esp" and record["id"] == 0x812 and record["editorId"] != "FT_ForcefulTongue80":
                raise ValueError(f"Destination FormID already used by {plugin['name']}")
    plan_file = state / "patch-plan.json"
    plan_file.write_text(json.dumps(plan, indent=2), encoding="utf-8")
    subprocess.run(["dotnet", "run", "--project", str(Path(__file__).parent / "UpdateEsmCollisions"), "--",
                    "patch", str(plan_file), str(state / "typed-patch-hits.json")], check=True)
    staged = {rel: state / "staged" / Path(rel).name for rel in by_name.values()}
    config = next(rel for rel in SOURCES if rel.endswith(".txt"))
    raw = originals[config].read_bytes()
    before = b'Node2.PerkFile = "Update.esm"\r\nNode2.PerkId = 0x30A7'
    after = b'Node2.PerkFile = "Forceful Tongue.esp"\r\nNode2.PerkId = 0x812'
    if raw.count(before) != 1:
        raise ValueError("Original Dragonborn skill-node binding differs")
    staged[config] = state / "staged" / Path(config).name
    staged[config].write_bytes(raw.replace(before, after))
    expected_outputs = {path.resolve() for rel, path in staged.items() if rel.endswith(".esp")}
    actual_outputs = {path.resolve() for path in (state / "staged").glob("*.esp")}
    if actual_outputs != expected_outputs:
        raise ValueError("The typed scan found another dependent plugin; extend the repair before applying")
    changes = []
    for rel, patched in staged.items():
        target = lane / rel
        current, result = digest(target), digest(patched)
        if current not in {SOURCES[rel], result}:
            raise ValueError(f"Refusing to overwrite unrelated lane changes: {rel}")
        changes.append({"path": rel, "originalSha256": SOURCES[rel], "patchedSha256": result,
                        "changed": current != result})
    if args.apply:
        if instance_processes(lane):
            raise ValueError("Lane opened while the patch was being prepared")
        for rel, patched in staged.items():
            target = lane / rel
            if digest(target) == digest(patched):
                continue
            pending = target.with_name(target.name + ".collision-pending")
            shutil.copyfile(patched, pending)
            pending.replace(target)
    result = {"applied": args.apply, "mapping": plan["mappings"], "files": changes}
    (state / "applied.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"{'Applied' if args.apply else 'Prepared'} {sum(row['changed'] for row in changes)} changed files")


if __name__ == "__main__":
    main()
