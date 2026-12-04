"""Rebuild BeastHHBB's part of the NPC merge without changing the installed instance."""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import struct
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools/reconstruct"))
from esp_edit import Group, Plugin
from check_wj_meta import parse_ini
from wjlib import BsaReader

ARCHIVES = {
    "main": (467776, "BeastHHBB-38480-3-8-1707078488.zip", "0e143a8ec7dafe25f128a28aea72ef9a00688c48792461dc0ad43a142b594245"),
    "patches": (467777, "BeastHHBB - Patches and Addons-38480-3-8-1707078644.zip", "2ec323a3569deb61f2480b857e8cf55c6c6bbaa4a898a58889a4277828716855"),
}
FEATHERS = {
    "textures/actors/character/argonianfemale/argonianfemalehair.dds",
    "textures/actors/character/argonianmale/argonianhair.dds",
    "textures/actors/character/argonianmale/argonianhair_n.dds",
}


def dump(path, value):
    path.write_text(json.dumps(value, indent=2), encoding="utf-8")


def providers(instance):
    mods = [line[1:] for line in (instance / "profiles/1. Elder Souls/modlist.txt").read_text(encoding="utf-8-sig").splitlines() if line.startswith("+")]
    found = {}
    for folder in [instance / "mods" / mod for mod in mods] + [instance / "Stock Game/Data"]:
        for path in folder.iterdir():
            if path.is_file() and path.suffix.lower() in {".esp", ".esm", ".esl"}:
                found.setdefault(path.name.lower(), path)
    names = [line[1:] for line in (instance / "profiles/1. Elder Souls/plugins.txt").read_text(encoding="utf-8-sig").splitlines() if line.startswith("*")]
    names = list(dict.fromkeys(["Skyrim.esm", "Update.esm", "Dawnguard.esm", "HearthFires.esm", "Dragonborn.esm"] + names))
    return {name: found[name.lower()] for name in names}, mods


def unpack(downloads, scratch):
    roots = {}
    for label, (file_id, filename, expected) in ARCHIVES.items():
        archive = downloads / filename
        if not archive.exists():
            sys.path.insert(0, str(ROOT / "tools/upgrade"))
            import apply
            archive = apply.fetch_archive(38480, file_id, "skyrimspecialedition")
        with archive.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                raise ValueError(f"Wrong archive bytes: {archive}")
        meta = parse_ini(archive.with_name(archive.name + ".meta")).get("General", {})
        if int(meta.get("fileID", "0")) != file_id or int(meta.get("modID", "0")) != 38480:
            raise ValueError(f"Wrong Nexus metadata: {archive}")
        target = scratch / "inputs" / label
        target.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(archive) as package:
            package.extractall(target)
        roots[label] = target
    return roots


def key(plugin, value):
    return (plugin.masters + [plugin.path.name])[value >> 24].lower() + f"|{value & 0xffffff:06X}"


def load(path):
    plugin = Plugin(path)
    plugin.path = path
    return plugin


def copy_assets(main, destination):
    count = 0
    for archive in main.glob("*.bsa"):
        reader = BsaReader(archive)
        try:
            for member in reader.files:
                path = member.replace("\\", "/")
                if "facegendata/" in path.lower():
                    continue
                target = destination / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(reader.read(member))
                count += 1
        finally:
            reader.close()
    for source in main.rglob("*"):
        if not source.is_file() or source.suffix.lower() not in {".nif", ".dds", ".tri"}:
            continue
        relative = source.relative_to(main)
        if "facegendata/" in relative.as_posix().lower():
            continue
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(source.read_bytes())
        count += 1
    return count


def preserve_unowned(plan, scratch):
    evidence = json.loads((scratch / "records.json").read_text())
    inputs = {Path(row["Output"]).name: (row["Input"], row["Output"]) for row in plan["Plugins"]}
    inputs["NPC Retextures Merged.esp"] = (plan["Merge"], plan["MergeOutput"])
    inputs["BeastHHBB.esp"] = (plan["NewBeast"], plan["SourceOutput"])
    for checked in evidence["verification"]:
        original_path, output_path = inputs[checked["plugin"]]
        original, output = load(Path(original_path)), load(Path(output_path))
        if original.masters != output.masters:
            raise ValueError(f"Master ordering changed: {output_path}")
        owned = {value.split(":")[1].lower() + "|" + value.split(":")[0] for value in checked["owned"]}
        generated = {key(output, record.fid): record for record in output.records()}
        existing = {key(original, record.fid): record for record in original.records()}

        def replace(nodes):
            replaced = []
            for node in nodes:
                if isinstance(node, Group):
                    node.children = replace(node.children)
                    replaced.append(node)
                elif node is original.header:
                    replaced.append(output.header)
                else:
                    identity = key(original, node.fid)
                    if identity not in owned:
                        replaced.append(node)
                    elif identity in generated:
                        replaced.append(generated[identity])
            return replaced

        original.nodes = replace(original.nodes)
        for identity in sorted(owned - existing.keys()):
            if identity not in generated:
                continue
            record = generated[identity]
            group = next(node for node in original.nodes if isinstance(node, Group) and node.header[8:12] == record.type.encode())
            group.children.append(record)
        def count(nodes):
            return sum(1 + count(node.children) if isinstance(node, Group) else 1 for node in nodes)
        version, _, next_id = struct.unpack("<fII", output.header.get(b"HEDR"))
        output.header.set(b"HEDR", struct.pack("<fII", version, count(original.nodes) - 1, next_id))
        original.save(output_path)
        final = load(Path(output_path))
        actual = {key(final, record.fid): record for record in final.records()}
        for identity in existing.keys() | actual.keys():
            expected = generated.get(identity) if identity in owned else existing.get(identity)
            observed = actual.get(identity)
            if (expected is None) != (observed is None) or expected is not None and expected.raw != observed.raw:
                raise ValueError(f"Record-byte preservation failed: {output_path} {identity}")
        checked["unownedRecordBytesPreserved"] = True
        checked["ownedRecordBytesMatchVerifiedOutput"] = True
    dump(scratch / "records.json", evidence)


def nif_texture_paths(data):
    offset = data.index(b"\n") + 1
    header = data[:offset]
    _, endian, user, _, bethesda = struct.unpack_from("<IBIII", data, offset)
    if b"20.2.0.7" not in header or (endian, user) != (1, 12) or bethesda not in {83, 100}:
        raise ValueError(f"Unsupported head-part NIF format: {header!r} {(endian, user, bethesda)}")
    lower = data.lower().replace(b"\\", b"/")
    found = set()
    for path in FEATHERS:
        encoded = path.encode("ascii")
        start = lower.find(encoded)
        while start >= 0:
            if start >= 4 and struct.unpack_from("<I", data, start - 4)[0] == len(encoded):
                found.add(path)
                break
            start = lower.find(encoded, start + 1)
    return found


def visual_audit(paths, mods, instance, out, scratch):
    records = {}
    for name, original in paths.items():
        candidates = list(out.glob(f"*/{name}"))
        plugin = load(candidates[0] if candidates else original)
        for record in plugin.records():
            if record.type in {"HDPT", "TXST", "NPC_", "RACE"}:
                records[key(plugin, record.fid)] = (plugin, record)
    assets = out / "Beast Hair Horn Beard and Brow"
    model_cache = {}
    readers = {}
    for name, path in paths.items():
        for archive in path.parent.glob("*.bsa"):
            # Only auto-loaded BSAs, in active plugin order. Loose assets win below.
            if archive.stem.lower() == Path(name).stem.lower() or archive.stem.lower().startswith(Path(name).stem.lower() + " -"):
                readers[archive] = BsaReader(archive)
    # Skyrim loads its base archives through Skyrim.ini, not plugin names.
    for archive in (instance / "Stock Game/Data").glob("Skyrim - *.bsa"):
        readers.setdefault(archive, BsaReader(archive))

    def read_asset(path):
        normalized = path.replace("\\", "/").lower()
        if normalized in model_cache:
            return model_cache[normalized]
        for folder in [assets] + [instance / "mods" / mod for mod in mods]:
            source = folder / normalized
            if source.is_file():
                model_cache[normalized] = source.read_bytes()
                return model_cache[normalized]
        for archive, reader in reversed(list(readers.items())):
            entry = reader.files.get(normalized.replace("/", "\\"))
            if entry is not None:
                model_cache[normalized] = reader.read(normalized.replace("/", "\\"))
                return model_cache[normalized]
        model_cache[normalized] = None
        return None

    def head_graph(start):
        seen = set()
        pending = list(start)
        while pending:
            identity = pending.pop()
            if identity in seen:
                continue
            seen.add(identity)
            entry = records.get(identity)
            if not entry or entry[1].type != "HDPT":
                continue
            plugin, record = entry
            pending.extend(key(plugin, int.from_bytes(value, "little")) for tag, value in record.subs if tag == b"HNAM")
        return seen

    feather_npcs = []
    missing = []
    closure = []
    used_heads = set()
    head_users = {}
    for identity, (plugin, record) in records.items():
        if record.type != "NPC_":
            continue
        race = record.get(b"RNAM")
        race_record = records.get(key(plugin, int.from_bytes(race, "little"))) if race else None
        if not race_record or not any(race in (race_record[1].text(b"EDID") or "") for race in ["Argonian", "Khajiit"]):
            continue
        heads = head_graph(key(plugin, int.from_bytes(value, "little")) for tag, value in record.subs if tag == b"PNAM")
        for head in heads:
            head_users.setdefault(head, []).append({"key": identity, "edid": record.text(b"EDID")})
        used_heads.update(heads)
        affected = set()
        for head in heads:
            entry = records.get(head)
            if not entry:
                continue
            hp, part = entry
            model = part.text(b"MODL")
            if not model:
                continue
            data = read_asset("meshes/" + model)
            if data:
                textures = nif_texture_paths(data)
                override = part.get(b"TNAM")
                texture_set = records.get(key(hp, int.from_bytes(override, "little"))) if override else None
                if texture_set:
                    _, texture_record = texture_set
                    for tag, normal in [(b"TX00", False), (b"TX01", True)]:
                        replacement = texture_record.text(tag)
                        if not replacement:
                            continue
                        textures = {path for path in textures if path.endswith("_n.dds") != normal}
                        replacement = replacement.replace("\\", "/").lower()
                        if not replacement.startswith("textures/"):
                            replacement = "textures/" + replacement
                        if replacement in FEATHERS:
                            textures.add(replacement)
                affected.update(textures)
        if affected:
            feather_npcs.append({"key": identity, "edid": record.text(b"EDID"), "textures": sorted(affected)})
    merged = load(out / "NPC Retextures Merged/NPC Retextures Merged.esp")
    beast = load(out / "Beast Hair Horn Beard and Brow/optional/BeastHHBB.esp")
    beast_edids = {r.text(b"EDID") for r in beast.records() if r.type == "HDPT"}
    for record in merged.records():
        if record.type != "HDPT" or record.text(b"EDID") not in beast_edids:
            continue
        for tag, value in record.subs:
            if tag not in {b"MODL", b"NAM1"}:
                continue
            path = "meshes/" + value.rstrip(b"\0").decode("cp1252")
            exists = read_asset(path) is not None
            identity = key(merged, record.fid)
            closure.append({"edid": record.text(b"EDID"), "field": tag.decode(), "path": path, "exists": exists, "used_by_final_beast_npc": identity in used_heads})
            if not exists:
                upstream = {
                    "HairArgonianMale12misc": "meshes/actors/character/character assets/hair/newargonianmalehorns12.nif",
                    "HairArgonianMale16forFEMALEmisc": "meshes/actors/character/character assets/hair/newargonianfemale4+6+8.nif",
                    "HairArgonianMale16misc": "meshes/actors/character/character assets/hair/newargonianfemale4+6+8.nif",
                }
                if identity in used_heads or upstream.get(record.text(b"EDID")) != path.replace("\\", "/").lower():
                    missing.append(path)
    for reader in readers.values():
        reader.close()
    dump(scratch / "headpart-assets.json", closure)
    dump(scratch / "alternate-feather-npcs.json", feather_npcs)
    dump(scratch / "headpart-npc-users.json", head_users)
    if missing:
        raise ValueError(f"Missing HDPT model/morph assets: {sorted(set(missing))}")
    return feather_npcs


def report(scratch, assets, feather_npcs):
    evidence = json.loads((scratch / "records.json").read_text())
    faces = evidence["facegen"]
    combined = {row["key"].split(":")[1].lower() + "|" + row["key"].split(":")[0]: row["edid"] for row in faces}
    combined.update({row["key"]: row["edid"] for row in feather_npcs})
    dump(scratch / "facegen-plan.json", [{"key": identity, "edid": combined[identity]} for identity in sorted(combined)])
    text = ["# BeastHHBB 3.8 rebuild", "", "The goal is Classic on 1.6.1170 with BeastHHBB 3.8 visuals and the list's existing gameplay data.", "", "## Result", "", "The script rebuilds only BeastHHBB's contribution to the existing NPC merge. Other merge inputs keep their records and IDs. It preserves existing merged IDs by EditorID and allocates IDs only for new head parts. This avoids a full zEdit merge that would renumber unrelated inputs.", "", "`tools/fix/BeastRebuild/rebuild.py` reads the installed originals and the hash-pinned Nexus 467776 and 467777 archives. It writes only this scratch directory, except when a missing archive must be downloaded with its Wabbajack meta. No installed mod, lane, profile, or manifest is changed.", "", "Run from the repository root:", "", "```text", "python tools/fix/BeastRebuild/rebuild.py", "```", "", "Use `--general-patch PATH` and `--synthesis PATH` to read the current integration copies after other patch scripts. The script owns only J'zargo in the General Patch. It changes face fields only, so it does not restore stale Serana or music records.", "", "## Mapping and record changes", "", "[records.json](records.json) contains the complete old/current/merged map for HDPT, TXST, and OTFT records, all changed/added/removed record keys, and the output ownership sets. OTFT IDs map to the existing merge but their gameplay payloads are not imported. [headpart-map.csv](headpart-map.csv) provides the complete old/new/merged head-part table, including the three removed identities.", "", "The merge and dependent NPC records take only HeadParts, HairColor, HeadTexture, TextureLighting, FaceMorph, FaceParts, TintLayers, and Weight. Stats, perks, templates, races, attack races, heights, outfits, inventories, quest data, scripts, and packages remain unchanged. RDO uses the current original-RDO addon, not RDO Updated. OCW uses the matching Obscure's College addon. The General Patch owns `Skyrim.esm|01C195` only.", "", "| Plugin | Changed records | Added records | Removed records |", "| --- | ---: | ---: | ---: |"]
    for verification in evidence["verification"]:
        changes = [r for r in evidence["changes"] if r["plugin"] == verification["plugin"]]
        counts = {kind: sum(r["change"] == kind for r in changes) for kind in ["changed", "added", "removed"]}
        text.append(f"| {verification['plugin']} | {counts['changed']} | {counts['added']} | {counts['removed']} |")
    text += ["", "The three deleted identities map to the closest surviving same-model identities. They had no direct NPC users in the old Beast plugin. Their extra-part combinations change if used indirectly or selected by the player.", "", "| Removed identity | Replacement |", "| --- | --- |"]
    text += [f"| {old} | {new} |" for old, new in evidence["removed"].items()]
    text += ["", "## Six missing TRI paths", "", "The new author plugin still references all six absent TRI paths. Renaming a different TRI would not prove matching vertex topology. The script removes those morph bindings from these head parts in both the optional source and the rebuilt merge. The NIF remains unchanged. These attachments become static and no longer deform with expression/chargen morphs. This is an explicit visual change, not a claim of equivalent animation.", "", "| Head part | Removed morph path |", "| --- | --- |"]
    text += [f"| {row['edid']} | `{row['path']}` |" for row in evidence["strippedMorphs"]]
    text += ["", "The same static-expression choice also removes two absent FelBrows_Npc morphs. The script repairs the Saeri mane and ornament TRI paths to the matching files under `actors/character/reyliik do skyrim/saeri/`. The complete relocation table is in records.json.", "", "The current package also has two missing NIF paths in three hidden misc head parts. They are not reachable from any final winning Argonian or Khajiit NPC head-part graph. This is a pre-existing upstream optional/player-selection defect, not a claimed full-package asset pass. The audit fails if a final NPC uses them or any other unexpected asset is missing."]
    text += ["", "## Alternate feathers", "", "Drop the three old alternate-feather overrides from HMB II. No successor is installed. The game resolves the standard Argonian hair textures instead. The following final Argonian NPC head-part graphs reference those shared texture paths through their NIFs. The census includes active winning NPC records, not only Beast's original 66. [alternate-feather-npcs.json](alternate-feather-npcs.json) gives the exact texture dependencies.", "", "| NPC | Canonical key |", "| --- | --- |"]
    text += [f"| {row['edid']} | {row['key']} |" for row in feather_npcs]
    text += ["", "## FaceGen and Synthesis", "", "Generate new loose FaceGeom NIF and FaceTint DDS pairs for every NPC below after the final load order is assembled. The script deliberately excludes author-provided FaceGen. It does not certify rendering or generate faces. The seven reconstructed FaceGen plugins remain unusable dummies until the parent replaces them.", "", "The Beast NPC records already present in Synthesis are refreshed from the rebuilt merge, while their non-face fields remain unchanged. This is a targeted rebuild of the existing Beast facefixer output, not a rerun of every Synthesis patcher. Keep the configured facefixer target list and `PrioritizeBySpecifiedOrder = false`. Keep commit `db370a11d958a0a3d45ce592077f3692db48568d`. Its copied height, attack-race, worn-armor, and far-away-model fields do not change here because the merge retains those original values. RDO and OCW are outside the facefixer target list and retain their own rebased appearance patches.", "", "| NPC | Canonical key |", "| --- | --- |"]
    text += [f"| {row['edid']} | {row['key']} |" for row in faces]
    text += [
        "", "Also regenerate any NPC in the alternate-feather table that is not already above.",
        "", "## Verification", "",
        "Every owned record's typed FormLinks resolve to an existing record of the required type. All output masters have providers. Every owned output record is reloaded and compared with the intended in-memory record. The final binary assembly restores every unowned record directly from the input, then checks its exact bytes. It checks that every owned record exactly matches the verified generated record. This preserves unrelated integration work and avoids Mutagen's false unequal result for two independent loads of the unchanged RedguardRaceChild record.",
        "", "For every changed NPC, the generator restores the input face fields into a clone and compares the whole record. This proves that its non-face fields, including stats, perks, templates, and VMAD properties, remain unchanged. Papyrus properties are not added or removed. The script does not claim to repair pre-existing unrelated script bindings.",
        "", "[records.json](records.json) records the ownership sets, record differences, master lists, and verification. [headpart-assets.json](headpart-assets.json) inventories every Beast HDPT model and TRI path. Every path reachable from a final beast NPC resolves. The two documented upstream unused NIF paths remain absent. FaceGen and runtime rendering are not tested.",
        "", f"The output contains {assets} loose non-FaceGen assets from the new package. Its BSAs would not autoload with BeastHHBB.esp disabled, so the generated overlay installs these assets loose.",
        "", "## Manifest proposal", "",
        "Install the current source plugin into its optional location. Overlay the generated assets and corrected source. Apply each rebuilt dependent plugin to its existing mod during the parent's integration pass. Do not enable BeastHHBB.esp separately.",
        "", "```toml", "[[mod]]", 'name = "Beast Hair Horn Beard and Brow"',
        'replaces = "Beast Hair Horn Beard and Brow"', "nexus = { mod = 38480, file = 467776 }",
        'files = { "data/BeastHHBB.esp" = "optional/BeastHHBB.esp" }',
        'why = "Use BeastHHBB 3.8 with the script-rebuilt NPC merge and loose assets."',
        "", "[[remove]]", 'mod = "Cathedral Player and NPC Overhaul - HMB II"',
        'paths = ["textures/actors/character/argonianfemale/argonianfemalehair.dds", "textures/actors/character/argonianmale/argonianhair.dds", "textures/actors/character/argonianmale/argonianhair_n.dds"]',
        'why = "The alternate-feather package has no successor. Use standard Argonian hair textures."',
        "```", "",
        "File 467777 is a hash-pinned build input only. Do not install its unrelated addons. Include the generated output directories as local build inputs before Wabbajack compilation. No archive rehosting is proposed.",
        "", "Build the Lever produced the rerunnable mapper and verifier. Foundational Thinking made canonical FormKeys and EditorIDs the mapping data. Laziness Protocol kept unrelated zMerge records intact. Prove It Works required actual output checks and NPC non-face equality.", ""
    ]
    text += ["## Full face-generation plan", "", f"[facegen-plan.json](facegen-plan.json) is the deduplicated union of the Beast/addon actors and the alternate-feather actors. It contains {len(combined)} NPCs. [headpart-npc-users.json](headpart-npc-users.json) lists each final beast head part's NPC users, including indirect extra parts.", ""]
    (scratch / "report.md").write_text("\n".join(text), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--instance", type=Path, default=ROOT / "MO2")
    parser.add_argument("--out", type=Path, default=ROOT / ".scratch/groupb/beast")
    parser.add_argument("--general-patch", type=Path)
    parser.add_argument("--synthesis", type=Path)
    parser.add_argument("--merge", type=Path)
    parser.add_argument("--old-beast", type=Path)
    args = parser.parse_args()
    scratch = args.out.resolve()
    scratch.mkdir(parents=True, exist_ok=True)
    out = scratch / "out"
    paths, mods = providers(args.instance.resolve())
    sources = unpack(ROOT / "MO2/downloads", scratch)
    main_data = sources["main"] / "data"
    asset_count = copy_assets(main_data, out / "Beast Hair Horn Beard and Brow")
    plugin_sources = [
        ("Relationship Dialogue Overhaul - BeastHHBB Patch.esp", "Relationship Dialogue Overhaul - BeastHHBB Patch", sources["patches"] / "Addons/x - Addon - BeastHHBB - Relationship Dialogue Overhaul Replacer/data/BeastHHBB - Relationship Dialogue Overhaul Replacer.esp"),
        ("OCW_BeastHHBB_FEPatch.esp", "Obscure's College of Winterhold - BeastHHBB Patch", sources["patches"] / "Addons/x - Addon - BeastHHBB - Obscures College of Winterhold Replacer/data/BeastHHBB - Obscures College of Winterhold Replacer.esp"),
        ("Elder Souls - General Patch.esp", "Elder Souls - Patches", None),
        ("Synthesis.esp", "Elder Souls - Patches", None),
    ]
    if args.general_patch:
        paths["Elder Souls - General Patch.esp"] = args.general_patch.resolve()
    if args.synthesis:
        paths["Synthesis.esp"] = args.synthesis.resolve()
    merge_name = "NPC Retextures Merged.esp"
    plan = {"OldBeast": str(args.old_beast or args.instance / "mods/Beast Hair Horn Beard and Brow/optional/BeastHHBB.esp"),
            "NewBeast": str(main_data / "BeastHHBB.esp"), "Merge": str(args.merge or paths[merge_name]),
            "MergeOutput": str(out / "NPC Retextures Merged" / merge_name),
            "SourceOutput": str(out / "Beast Hair Horn Beard and Brow/optional/BeastHHBB.esp"),
            "Plugins": [{"Input": str(paths[name]), "Output": str(out / folder / name), "Source": str(source) if source else None} for name, folder, source in plugin_sources],
            "Providers": [str(path) for path in paths.values()], "Evidence": str(scratch / "records.json")}
    dump(scratch / "plan.json", plan)
    subprocess.run(["dotnet", "run", "--project", str(Path(__file__).with_name("BeastRebuild.csproj")), "--", str(scratch / "plan.json")], check=True)
    preserve_unowned(plan, scratch)
    evidence = json.loads((scratch / "records.json").read_text())
    import csv
    with (scratch / "headpart-map.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=["edid", "old", "current", "merged", "replacement"])
        writer.writeheader()
        mapped = {r["edid"]: r for r in evidence["mappings"] if r["type"] == "HeadPart"}
        for row in mapped.values():
            writer.writerow({key: row.get(key) for key in ["edid", "old", "current", "merged"]})
        old = load(Path(plan["OldBeast"]))
        for removed, replacement in evidence["removed"].items():
            record = next(r for r in old.records() if r.text(b"EDID") == removed)
            writer.writerow({"edid": removed, "old": f"{record.fid & 0xffffff:06X}:BeastHHBB.esp", "current": mapped[replacement]["current"], "merged": mapped[replacement]["merged"], "replacement": replacement})
    feathers = visual_audit(paths, mods, args.instance.resolve(), out, scratch)
    report(scratch, asset_count, feathers)
    print(f"Report: {scratch / 'report.md'}")


if __name__ == "__main__":
    main()
