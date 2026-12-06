"""Recheck reviewed tree references and their cells without rerunning geometry."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import struct

from landscape_records import records

PATCH = "elder souls - tree placement.esp"
NAVCUT_PATCH = "elder souls - tree navcuts.esp"
OWNED = {PATCH, NAVCUT_PATCH}
GENERATED = {"dyndolod.esm", "dyndolod.esp", "occlusion.esp"}


def form_key(fid, masters):
    return f"{fid & 0xffffff:06x}:{masters[fid >> 24].casefold()}" if fid else None


def model_path(name):
    return "meshes\\" + name.replace("/", "\\").lower().removeprefix("meshes\\")


def snapshot(paths, scope):
    """Return source winners for the reviewed references, bases and cell contents."""
    targets = {value.casefold() for value in scope["references"] + scope.get("context", [])}
    cells = {value.casefold() for value in scope["cells"]}
    worlds = {value.casefold() for value in scope["worlds"]}
    bases = {value.casefold() for value in scope["bases"]}
    winners = {}
    for path in paths:
        if path.name.casefold() in OWNED | GENERATED:
            continue
        masters = []
        for record, world, cell in records(path, {b"TES4", b"REFR", b"CELL", b"WRLD", b"LAND", b"NAVM", b"TREE", b"STAT", b"MSTT", b"FLOR", b"FURN", b"DOOR", b"ACTI", b"CONT"}):
            if record.type == "TES4":
                masters = [data.rstrip(b"\0").decode("cp1252") for tag, data in record.subs if tag == b"MAST"] + [path.name]
                continue
            identity = form_key(record.fid, masters)
            owner = form_key(cell, masters)
            selected = identity in targets or identity in bases
            selected |= record.type == "CELL" and identity in cells
            selected |= record.type == "WRLD" and identity in worlds
            selected |= record.type in {"REFR", "LAND", "NAVM"} and owner in cells
            if not selected:
                continue
            payload = bytearray(struct.pack("<I", record.flags & ~0x40000))
            for tag, data in record.subs:
                payload.extend(tag + struct.pack("<I", len(data)) + data)
            winners[f"{record.type}:{identity}"] = {
                "plugin": path.name.casefold(), "masters": [m.casefold() for m in masters],
                "cell": owner, "world": form_key(world, masters),
                "sha256": hashlib.sha256(payload).hexdigest(),
            }
    missing = targets - {identity.split(":", 1)[1] for identity in winners if identity.startswith("REFR:")}
    if missing:
        raise ValueError(f"Reviewed references are missing: {sorted(missing)}")
    return winners


def validate(paths, review, disables=(), require_installed=False, assets=None, navcuts=()):
    if not {value.casefold() for value in list(disables) + list(navcuts)} <= {value.casefold() for value in review["scope"]["references"]}:
        raise ValueError("Approval names a reference outside the reviewed scope")

    actual = snapshot(paths, review["scope"])
    expected = review["records"]
    changed = [key for key in sorted(actual.keys() | expected.keys()) if actual.get(key) != expected.get(key)]
    if changed:
        raise ValueError(f"Reviewed tree/cell records changed: {changed}")
    for model, expected_asset in review.get("assets", {}).items():
        if assets is None:
            raise ValueError("The reviewed model assets must be checked")
        provider, data = assets.asset(model)
        if data is None or provider != expected_asset["provider"] or hashlib.sha256(data).hexdigest() != expected_asset["sha256"]:
            raise ValueError(f"Reviewed model changed: {model}")
    if require_installed:
        names = [path.name.casefold() for path in paths]
        boxes = review.get("navcut_patch", {})
        mapping = boxes.get("references", {})
        if {key.casefold() for key in mapping} != {key.casefold() for key in navcuts}:
            raise ValueError("Verified navcut output does not match the approved trees")
        box_targets = {key.casefold() for key in mapping.values()}
        if len(box_targets) != len(navcuts):
            raise ValueError("Generated navcut references are not unique")
        if not navcuts and NAVCUT_PATCH in names:
            raise ValueError("An unapproved navcut output is active")
        required = {PATCH: review.get("patch_sha256")}
        if navcuts:
            required[NAVCUT_PATCH] = boxes.get("sha256")
            if not required[NAVCUT_PATCH]:
                raise ValueError("No verified navcut output hash")
        for plugin, expected_hash in required.items():
            installed = next((path for path in paths if path.name.casefold() == plugin), None)
            if installed is None:
                raise ValueError(f"Required tree patch is not active: {plugin}")
            if expected_hash and hashlib.sha256(installed.read_bytes()).hexdigest() != expected_hash:
                raise ValueError(f"Installed tree patch differs from the verified build: {plugin}")
            if "dyndolod.esp" in names and names.index(plugin) > names.index("dyndolod.esp"):
                raise ValueError("Tree patches must load before DynDOLOD.esp")
        targets = {value.casefold() for value in disables}
        wanted = targets | box_targets | {value.casefold() for value in navcuts}
        winners = {}
        patch_targets = {name: set() for name in OWNED}
        for path in paths:
            masters = []
            for record, _, _ in records(path, {b"TES4", b"REFR"}):
                if record.type == "TES4":
                    masters = [data.rstrip(b"\0").decode("cp1252") for tag, data in record.subs if tag == b"MAST"] + [path.name]
                    if path.name.casefold() in OWNED and GENERATED.intersection(m.casefold() for m in masters):
                        raise ValueError("Tree patch masters DynDOLOD output")
                    continue
                identity = form_key(record.fid, masters)
                if path.name.casefold() in OWNED:
                    patch_targets[path.name.casefold()].add(identity)
                if identity in wanted:
                    winners[identity] = (path.name.casefold(), record, masters)
        if patch_targets[PATCH] != targets or patch_targets[NAVCUT_PATCH] != box_targets:
            raise ValueError("Installed tree patches do not contain exactly the approved references")
        lost = [identity for identity in sorted(targets)
                if identity not in winners or winners[identity][0] != PATCH or not winners[identity][1].flags & 0x800]
        if lost:
            raise ValueError(f"Tree patch no longer wins disabled references: {lost}")
        for identity in box_targets:
            if identity not in winners or winners[identity][0] != NAVCUT_PATCH:
                raise ValueError(f"Generated navcut no longer wins: {identity}")
            _, record, masters = winners[identity]
            primitive, placement = record.get(b"XPRM"), record.get(b"DATA")
            if record.flags & 0x820 or record.get(b"XTRI") != struct.pack("<I", 49):
                raise ValueError(f"Generated navcut is inactive or on the wrong layer: {identity}")
            if primitive is None or len(primitive) != 32 or struct.unpack_from("<I", primitive, 28)[0] != 1:
                raise ValueError(f"Generated navcut is not a box: {identity}")
            bounds = struct.unpack_from("<3f", primitive)
            if not all(math.isfinite(value) and value > 0 for value in bounds) or bounds[2] != 128:
                raise ValueError(f"Generated navcut has invalid bounds: {identity}")
            if placement is None or len(placement) != 24:
                raise ValueError(f"Generated navcut has no placement: {identity}")
            pose = struct.unpack("<6f", placement)
            base = record.get(b"NAME")
            if not all(math.isfinite(value) for value in pose) or pose[3:5] != (0, 0) or base is None or form_key(struct.unpack("<I", base)[0], masters) != "000021:skyrim.esm":
                raise ValueError(f"Generated navcut is not an upright CollisionMarker: {identity}")
        for identity in navcuts:
            if identity.casefold() not in winners or winners[identity.casefold()][1].flags & 0x820:
                raise ValueError(f"Boxed tree is missing, deleted or disabled: {identity}")
    return {"references": len(review["scope"]["references"]), "records": len(actual),
            "installed_checked": require_installed, "navcuts": len(navcuts)}

def main():
    from tree_clipping import Assets, MO2, ROOT, disable_safety, fingerprint, release, validate_disables
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("approvals", type=Path, help="Approvals carrying the reviewed record scope")
    parser.add_argument("--instance", type=Path, default=MO2)
    parser.add_argument("--profile", default="1. Elder Souls")
    parser.add_argument("--require-installed", action="store_true")
    parser.add_argument("--out", type=Path, default=ROOT / ".scratch/tree-review-recheck")
    args = parser.parse_args()
    approvals = json.loads(args.approvals.read_text(encoding="utf-8"))
    paths = release(args.instance, args.profile)
    assets = Assets(args.instance, args.profile, paths)
    result = validate(paths, approvals["review_scope"], approvals["disable"], args.require_installed, assets,
                      navcuts=approvals.get("navcut", []))
    findings = [{"tree": key} for key in approvals["review_scope"]["scope"]["references"]]
    state = {"df_refs": [row["tree"] for row in findings], "refs": {}}
    source_paths = [path for path in paths if path.name.casefold() not in OWNED]
    safety = disable_safety(state, source_paths, findings, fingerprint(source_paths, args.instance, args.profile),
                            args.out, args.instance, args.profile)
    validate_disables([{"tree": key} for key in approvals["disable"]], safety)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
