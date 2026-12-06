"""Pack verified LOD into SSE BSAs without changing any DynDOLOD plugin.

pack reads installed loose output and writes only Outputs/LOD/BSA. verify reads
back every BSA member. install retains pinned loose overrides and compares every
generated path's VFS provider and bytes before and after installing the BSAs.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "reconstruct"))
from paths import MO2, ROOT
from wjlib import BsaReader, write_bsa
from esp_edit import Plugin
sys.path.insert(0, str(Path(__file__).resolve().parent))
import lod_chain as chain

MAX_BYTES = 1_960_000_000
BUDGET = MAX_BYTES - 10_000_000
PREFIX = "Elder Souls - LOD"
STAGE = ROOT / "Outputs" / "LOD" / "BSA"
LOOSE_MANIFEST = ROOT / "tools/upgrade/lod_loose_overrides.json"


def partitions(rows: list[dict], budget: int = BUDGET) -> list[list[dict]]:
    chunks, chunk, size = [], [], 0
    for row in rows:
        if row["bytes"] > budget:
            raise ValueError(f"Single LOD file exceeds the BSA budget: {row['path']}")
        if chunk and size + row["bytes"] > budget:
            chunks.append(chunk)
            chunk, size = [], 0
        chunk.append(row)
        size += row["bytes"]
    if chunk:
        chunks.append(chunk)
    return chunks


def source_rows() -> list[dict]:
    source = MO2 / "mods" / chain.OUTPUT_MOD
    return [{"path": p.relative_to(source).as_posix(), "bytes": p.stat().st_size, "sha256": chain.digest(p)}
            for folder in (source / "meshes", source / "textures")
            for p in sorted(folder.rglob("*")) if p.is_file()]


def retained_loose(rows: list[dict]) -> dict[str, str]:
    document = json.loads(LOOSE_MANIFEST.read_text(encoding="utf-8"))
    if document.get("schema") != 1 or not isinstance(document.get("files"), dict):
        raise ValueError("Unsupported pinned loose LOD manifest")
    pins = document["files"]
    source = {row["path"].casefold(): row["sha256"] for row in rows}
    changed = [name for name, expected in pins.items() if source.get(name) != expected]
    if changed:
        raise ValueError(f"Missing or changed pinned loose LOD files: {changed[:5]}")
    return pins


def manifest_record() -> dict:
    return {"path": LOOSE_MANIFEST.relative_to(ROOT).as_posix(), "sha256": chain.digest(LOOSE_MANIFEST)}


def packed_rows(rows: list[dict], retained: dict[str, str]) -> list[dict]:
    return [row for row in rows if row["path"].casefold() not in retained]


def shadow_report(rows: list[dict]) -> dict:
    expected = {row["path"].casefold(): row["sha256"] for row in rows}
    profiles = {}
    for profile in sorted((MO2 / "profiles").iterdir()):
        path = profile / "modlist.txt"
        if profile.name == chain.PROFILE or not path.is_file():
            continue
        mods = [line[1:] for line in chain.read_lines(path) if line.startswith("+")]
        if chain.OUTPUT_MOD in mods:
            profiles[profile.name] = {"modlist_sha256": chain.digest(path), "mods": mods}
    providers = {}
    for mod in sorted({name for profile in profiles.values() for name in profile["mods"]} - {chain.OUTPUT_MOD}):
        matches = {}
        root = MO2 / "mods" / mod
        for folder in (root / "meshes", root / "textures"):
            for file in folder.rglob("*"):
                if file.is_file():
                    rel = file.relative_to(root).as_posix().casefold()
                    if rel in expected:
                        matches[rel] = chain.digest(file)
        providers[mod] = matches
    result = []
    for name, profile in profiles.items():
        paths = sorted({rel for mod in profile["mods"] if mod in providers for rel in providers[mod]})
        result.append({"profile": name, "modlist_sha256": profile["modlist_sha256"],
            "shadows": [{"path": rel, "generated_sha256": expected[rel],
                         "providers": [{"mod": mod, "sha256": providers[mod][rel],
                                        "identical": providers[mod][rel] == expected[rel]}
                                       for mod in profile["mods"] if rel in providers.get(mod, {})]}
                        for rel in paths]})
    return {"profiles": result}


def check_shadows(rows: list[dict], stage: Path) -> dict:
    chain.require_clean_inputs()
    report = shadow_report(rows)
    fingerprint = hashlib.sha256(json.dumps(report, sort_keys=True).encode()).hexdigest()
    count = sum(len(profile["shadows"]) for profile in report["profiles"])
    chain.save(stage / "unprotected-loose-shadows.json", {**report, "fingerprint": fingerprint, "count": count})
    if count:
        raise ValueError(f"{count} unpinned loose-file shadows would change packed winners")
    return {"fingerprint": fingerprint, "count": count}


def generated_rows() -> list[dict]:
    source = MO2 / "mods" / chain.OUTPUT_MOD
    return [{"path": p.relative_to(source).as_posix(), "bytes": p.stat().st_size, "sha256": chain.digest(p)}
            for p in sorted(source.rglob("*")) if p.is_file() and p.name.casefold() != "meta.ini"]


def vfs_winners(rows: list[dict]) -> dict:
    """Resolve mounted archives, then loose MO2 priority, for every generated path."""
    sys.path.insert(0, str(ROOT))
    from tools.audit.script_conflicts import release

    wanted = {row["path"].casefold() for row in rows}
    directories = {name.split("/", 1)[0] for name in wanted if "/" in name}
    loose_cache, hash_cache, archive_cache = {}, {}, {}
    profiles = {}
    for profile in sorted((MO2 / "profiles").iterdir()):
        modlist = profile / "modlist.txt"
        if (profile.name == chain.PROFILE or not modlist.is_file()
                or "+" + chain.OUTPUT_MOD not in chain.read_lines(modlist)):
            continue
        layout = release(MO2, profile.name)
        winners = {}
        for archive in layout["archives"]:
            if not archive["vfs_visible"]:
                continue
            path = ROOT / archive["path"]
            if path not in archive_cache:
                reader = BsaReader(path)
                try:
                    archive_cache[path] = {
                        name.replace("\\", "/").casefold(): hashlib.sha256(reader.read(name)).hexdigest()
                        for name in reader.files if name.replace("\\", "/").casefold() in wanted}
                finally:
                    reader.close()
            for name, sha in archive_cache[path].items():
                winners[name] = {"mod": archive["mod"], "sha256": sha}
        for mod, root in layout["roots"]:
            if root not in loose_cache:
                matches = {}
                candidates = [p for p in root.iterdir() if p.is_file()] if root.is_dir() else []
                for directory in directories:
                    candidates.extend(p for p in (root / directory).rglob("*") if p.is_file())
                for path in candidates:
                    name = path.relative_to(root).as_posix().casefold()
                    if name in wanted:
                        matches[name] = path
                loose_cache[root] = matches
            for name, path in loose_cache[root].items():
                if path not in hash_cache:
                    hash_cache[path] = chain.digest(path)
                winners[name] = {"mod": mod, "sha256": hash_cache[path]}
        missing = wanted - set(winners)
        if missing:
            raise ValueError(f"Missing generated VFS winner in {profile.name}: {min(missing)}")
        profiles[profile.name] = dict(sorted(winners.items()))
    if chain.RELEASE not in profiles:
        raise ValueError("Release profile does not enable the LOD output")
    return profiles


def compare_winners(stage: Path, rows: list[dict]) -> None:
    before = json.loads((stage / "vfs-before.json").read_text())
    after = vfs_winners(rows)
    changes = [{"profile": profile, "path": name, "before": before.get(profile, {}).get(name),
                "after": after.get(profile, {}).get(name)}
               for profile in sorted(set(before) | set(after))
               for name in sorted(set(before.get(profile, {})) | set(after.get(profile, {})))
               if before.get(profile, {}).get(name) != after.get(profile, {}).get(name)]
    chain.save(stage / "vfs-after.json", after)
    chain.save(stage / "vfs-comparison.json", {"profiles": len(after), "paths_per_profile": len(rows),
                                             "changes": changes})
    if changes:
        raise ValueError(f"{len(changes)} generated VFS winners changed; inspect vfs-comparison.json")


def pack(stage: Path) -> None:
    chain.closed()
    if not (chain.STATE / "finished.json").is_file():
        raise ValueError("Complete the verified loose LOD installation before packing")
    rows = source_rows()
    if not rows:
        raise ValueError("No installed loose LOD meshes or textures to pack")
    plan_path = stage / "plan.json"
    if plan_path.exists() and json.loads(plan_path.read_text())["files"] != rows:
        raise ValueError("BSA stage has different inputs; choose a new --stage")
    stage.mkdir(parents=True, exist_ok=True)
    retained = retained_loose(rows)
    archived = packed_rows(rows, retained)
    review = check_shadows(archived, stage)
    generated = generated_rows()
    chain.save(stage / "vfs-before.json", vfs_winners(generated))
    source = MO2 / "mods" / chain.OUTPUT_MOD
    expected = []
    for texture in (False, True):
        selected = [row for row in archived if row["path"].lower().startswith("textures/") == texture]
        for index, chunk in enumerate(partitions(selected), 1):
            stem = f"{PREFIX}{index:03}"
            name = stem + (" - Textures" if texture else "") + ".bsa"
            target = stage / name
            pending = target.with_suffix(".bsa.partial")
            write_bsa(pending, {"ArchiveFlags": 7, "FileFlags": 2 if texture else 1},
                      [(row["path"], source / row["path"], False) for row in chunk])
            if pending.stat().st_size >= MAX_BYTES:
                raise ValueError(f"BSA exceeds 1.96 GB: {pending}")
            pending.replace(target)
            expected.append({"name": name, "loader": stem + ".esp", "sha256": chain.digest(target),
                             "bytes": target.stat().st_size})
    chain.save(plan_path, {"instance": str(MO2), "files": rows, "archives": expected, "loose_shadows": review,
                           "retained_loose": retained, "loose_overrides_manifest": manifest_record(),
                           "generated_files": generated,
                           "generated_plugins": {name: chain.digest(source / name)
                            for name in ("DynDOLOD.esm", "DynDOLOD.esp", "Occlusion.esp")}})
    verify(stage)


def verify(stage: Path) -> dict:
    plan = json.loads((stage / "plan.json").read_text())
    retained = retained_loose(plan["files"])
    if retained != plan["retained_loose"] or plan["loose_overrides_manifest"] != manifest_record():
        raise ValueError("Pinned loose LOD manifest changed after packing")
    expected = {row["path"].lower().replace("/", "\\"): row for row in packed_rows(plan["files"], retained)}
    found = set()
    for archive in plan["archives"]:
        path = stage / archive["name"]
        if path.stat().st_size >= MAX_BYTES or chain.digest(path) != archive["sha256"]:
            raise ValueError(f"Oversized or changed BSA: {path}")
        reader = BsaReader(path)
        try:
            if reader.version != 105:
                raise ValueError(f"Not an SSE BSA: {path}")
            for name in reader.files:
                if name not in expected or name in found:
                    raise ValueError(f"Unexpected or duplicate archive member: {name}")
                if name.startswith("textures\\") != (" - textures" in path.stem.lower()):
                    raise ValueError(f"Meshes and textures are not separated: {name}")
                if hashlib.sha256(reader.read(name)).hexdigest() != expected[name]["sha256"]:
                    raise ValueError(f"Archived LOD bytes changed: {name}")
                found.add(name)
        finally:
            reader.close()
    if found != set(expected):
        raise ValueError(f"BSA contents are incomplete: {len(set(expected) - found)} missing")
    chain.save(stage / "verified.json", {"files": len(found), "retained_loose_files": len(retained),
                                       "archives": plan["archives"]})
    print(f"Verified {len(found)} unchanged LOD files in {len(plan['archives'])} SSE BSAs; {len(retained)} pinned files stay loose")
    return plan


def install(stage: Path) -> None:
    chain.closed()
    plan = verify(stage)
    if plan["instance"] != str(MO2):
        raise ValueError("BSA plan belongs to another instance")
    if source_rows() != plan["files"]:
        raise ValueError("Installed loose output changed after BSA packing")
    check_shadows(packed_rows(plan["files"], plan["retained_loose"]), stage)
    if vfs_winners(plan["generated_files"]) != json.loads((stage / "vfs-before.json").read_text()):
        raise ValueError("Generated VFS winners changed after packing")
    source = MO2 / "mods" / chain.OUTPUT_MOD
    for name, expected in plan["generated_plugins"].items():
        if chain.digest(source / name) != expected:
            raise ValueError(f"Generated plugin changed: {name}")
    template = MO2 / "tools" / "CAO" / "profiles" / "SSE" / "DummyPlugin.esp"
    plugin = Plugin(template)
    if plugin.masters != ["Skyrim.esm", "Update.esm"] or list(plugin.records()):
        raise ValueError("CAO archive-loader template is not an empty Skyrim/Update plugin")
    dummy = bytearray(template.read_bytes())
    dummy[8:12] = (int.from_bytes(dummy[8:12], "little") | 0x200).to_bytes(4, "little")
    loaders = sorted({row["loader"] for row in plan["archives"]})
    profile_updates = []
    for profile in (MO2 / "profiles").iterdir():
        if profile.name == chain.PROFILE or not (profile / "modlist.txt").is_file():
            continue
        if "+" + chain.OUTPUT_MOD not in chain.read_lines(profile / "modlist.txt"):
            continue
        if "*DynDOLOD.esp" not in chain.read_lines(profile / "plugins.txt"):
            continue
        for name in ("plugins.txt", "loadorder.txt"):
            lines = [line for line in chain.read_lines(profile / name)
                     if not re.fullmatch(re.escape(PREFIX) + r"[0-9]{3}\.esp", line.lstrip("*"), re.I)]
            prefix = "*" if name == "plugins.txt" else ""
            index = next(i for i, line in enumerate(lines) if line.lstrip("*") == "DynDOLOD.esp")
            lines[index:index] = [prefix + loader for loader in loaders]
            profile_updates.append((profile / name, lines))
    for row in plan["archives"]:
        target = source / row["name"]
        pending = target.with_name(target.name + ".partial")
        shutil.copy2(stage / row["name"], pending)
        if chain.digest(pending) != row["sha256"]:
            raise ValueError(f"Installed BSA copy differs: {target}")
        pending.replace(target)
    for loader in loaders:
        pending = source / (loader + ".partial")
        pending.write_bytes(dummy)
        pending.replace(source / loader)
    for path, lines in profile_updates:
        chain.write_lines(path, lines)
    for row in packed_rows(plan["files"], plan["retained_loose"]):
        (source / row["path"]).unlink()
    for name, expected in plan["generated_plugins"].items():
        if chain.digest(source / name) != expected:
            raise ValueError(f"Generated plugin changed during packaging: {name}")
    chain.save(stage / "installed.json", {"archives": plan["archives"], "loaders": loaders,
                "loader_sha256": hashlib.sha256(dummy).hexdigest(),
                "generated_plugins": plan["generated_plugins"],
                "retained_loose": plan["retained_loose"], "loose_overrides_manifest": plan["loose_overrides_manifest"],
                "profiles": sorted({path.parent.name for path, _ in profile_updates})})
    print("Installed verified BSAs and light empty loaders; DynDOLOD plugins are unchanged")
    installed(stage)


def installed(stage: Path) -> None:
    receipt = json.loads((stage / "installed.json").read_text())
    plan = json.loads((stage / "plan.json").read_text())
    retained = retained_loose(plan["files"])
    if (receipt["retained_loose"] != retained or plan["retained_loose"] != retained
            or receipt["loose_overrides_manifest"] != manifest_record()
            or plan["loose_overrides_manifest"] != manifest_record()):
        raise ValueError("Installed loose LOD policy differs from the pinned manifest")
    check_shadows(packed_rows(plan["files"], retained), stage)
    source = MO2 / "mods" / chain.OUTPUT_MOD
    for row in receipt["archives"]:
        path = source / row["name"]
        if path.stat().st_size >= MAX_BYTES or chain.digest(path) != row["sha256"]:
            raise ValueError(f"Installed BSA differs: {path}")
    for name, expected in receipt["generated_plugins"].items():
        if chain.digest(source / name) != expected:
            raise ValueError(f"Installed generated plugin changed: {name}")
    for name in receipt["loaders"]:
        path = source / name
        if chain.digest(path) != receipt["loader_sha256"]:
            raise ValueError(f"Installed archive loader changed: {name}")
        loader = Plugin(path)
        if list(loader.records()) or not int.from_bytes(path.read_bytes()[8:12], "little") & 0x200:
            raise ValueError(f"Archive loader must be empty and light-flagged: {name}")
    for name in receipt["profiles"]:
        profile = MO2 / "profiles" / name
        for filename in ("plugins.txt", "loadorder.txt"):
            lines = chain.read_lines(profile / filename)
            prefix = "*" if filename == "plugins.txt" else ""
            if any(prefix + loader not in lines for loader in receipt["loaders"]):
                raise ValueError(f"Archive loader is not active in {name}/{filename}")
            occlusion = prefix + "Occlusion.esp"
            if name in (chain.RELEASE, "Dev - Classic") and occlusion not in lines:
                raise ValueError(f"Occlusion is not active in {name}/{filename}")
            if occlusion in lines and lines.index(occlusion) != lines.index(prefix + "DynDOLOD.esp") + 1:
                raise ValueError(f"Occlusion must follow DynDOLOD in {name}/{filename}")
    actual = {row["path"].casefold(): row["sha256"] for row in source_rows()}
    if actual != retained:
        raise ValueError("Installed loose meshes/textures differ from the exact pinned set")
    compare_winners(stage, plan["generated_files"])
    print(f"Verified installed BSAs, unchanged generated plugins, light loaders, and {len(retained)} pinned loose files")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("audit", "pack", "verify", "install", "installed"))
    parser.add_argument("--stage", type=Path, default=STAGE)
    args = parser.parse_args()
    if args.action == "audit":
        rows = source_rows()
        retained = retained_loose(rows)
        check_shadows(packed_rows(rows, retained), args.stage.resolve())
        print(f"Protected {len(retained)} pinned loose overrides; remaining packed paths passed the shadow check")
    elif args.action == "pack":
        pack(args.stage.resolve())
    else:
        {"verify": verify, "install": install, "installed": installed}[args.action](args.stage.resolve())


if __name__ == "__main__":
    try:
        main()
    except (ValueError, FileNotFoundError) as error:
        raise SystemExit(str(error)) from error
