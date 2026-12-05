"""Read-only monster inventory for the active Classic release. No instance writes."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.audit import script_conflicts as scripts
from tools.fix.monsters import nif
from tools.reconstruct.esp_edit import Record
from tools.reconstruct.paths import MAIN
from tools.reconstruct.wjlib import BsaReader
from tools.recreate.death.scan.inventory import vmad, walk
from tools.upgrade.stale_forwards import BASE_MASTERS

OUT = ROOT / ".scratch/monster-sweep"
VANILLA = {name.casefold() for name in BASE_MASTERS}
TYPES = {b"NPC_", b"RACE", b"LVLN", b"LVLI", b"LVSP", b"ARMO", b"ARMA", b"OTFT", b"SPEL",
         b"MGEF", b"TXST", b"WEAP", b"AMMO", b"ALCH", b"INGR", b"MISC", b"BOOK", b"SHOU",
         b"SCRL", b"HDPT", b"FLST", b"FACT", b"KYWD", b"ENCH", b"EXPL", b"PROJ", b"ARTO",
         b"SLGM", b"KEYM", b"LIGH", b"STAT", b"ACTI", b"FURN", b"EFSH", b"RFCT", b"IPCT", b"IPDS", b"HAZD"}
PATH = re.compile(rb"[ -~\x80-\xff]{1,500}\.(?:nif|hkx|dds|tga)(?=\x00|$)", re.I)
VISUAL_TYPES = {"TXST", "WEAP", "AMMO", "ARMO", "ARMA", "HDPT", "SPEL", "MGEF", "ENCH", "PROJ",
                "EXPL", "ARTO", "EFSH", "RFCT", "IPCT", "IPDS", "HAZD", "STAT", "ACTI", "FURN",
                "LIGH", "MISC", "ALCH", "INGR", "BOOK", "SCRL", "SLGM", "KEYM"}
VISUAL_GETTERS = {"ITextureSetGetter", "IArmorAddonGetter", "IArtObjectGetter", "IEffectShaderGetter",
    "IProjectileGetter", "IExplosionGetter", "IImpactGetter", "IImpactDataSetGetter", "IVisualEffectGetter",
    "IWeaponGetter", "IArmorGetter", "IHeadPartGetter", "ISpellGetter", "IMagicEffectGetter",
    "IAmmunitionGetter", "ILightGetter", "IActivatorGetter", "IStaticGetter", "IFurnitureGetter", "IHazardGetter"}


def save(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        json.dump(value, stream, indent=2, ensure_ascii=False)
        stream.write("\n")
    temporary.replace(path)


def u32(value):
    return struct.unpack_from("<I", value)[0] if value and len(value) >= 4 else 0


def asset_path(value: str, prefix: str = "meshes") -> str:
    value = value.strip().replace("\\", "/").casefold().removeprefix("data/")
    if not value.startswith(("meshes/", "textures/", "scripts/")):
        value = prefix + "/" + value.lstrip("/")
    parts = []
    for part in value.split("/"):
        if part == "..":
            if not parts:
                raise ValueError("Asset escapes Data: " + value)
            parts.pop()
        elif part not in ("", "."):
            parts.append(part)
    return "/".join(parts)

NULL_TEXTURE_SETS = {"skyrim.esm:000014", "skyrim.esm:000028"}


def decode_record(raw, plugin, masters):
    record = Record(raw)
    errors = []

    def resolve(value):
        if not value:
            return None
        slot = value >> 24
        owner = masters[slot] if slot < len(masters) - 1 else masters[-1]
        return f"{owner.casefold()}:{value & 0xffffff:06x}"

    def link(tag):
        return resolve(u32(record.get(tag)))

    row = dict(id=resolve(record.fid), type=record.type, edid=record.text(b"EDID"),
               provider_plugin=Path(plugin["path"]).name, provider=plugin["path"], mod=plugin["mod"],
               flags=record.flags & ~0x40000, assets=[], links=[])
    row["name"] = record.text(b"FULL")
    for tag, value in record.subs:
        if len(value) < 1024 and PATH.fullmatch(value.rstrip(b"\0")):
            text = value.rstrip(b"\0").decode("cp1252")
            row["assets"].append(dict(field=tag.decode(), path=asset_path(text, "textures" if text.lower().endswith((".dds", ".tga")) else "meshes")))
    row["scripts"], row["errors"] = [], errors
    if record.get(b"VMAD"):
        try:
            row["scripts"] = [s for s in vmad(record.get(b"VMAD"), resolve) if s["status"] != 3]
        except (ValueError, IndexError, struct.error) as exc:
            row["errors"].append("Malformed VMAD: " + repr(exc))
    form_fields = {
        "NPC_": ("SPLO", "RNAM", "WNAM", "DOFT", "SOFT", "TPLT", "INAM", "PNAM", "FTST"),
        "RACE": ("SPLO", "WNAM"), "SPEL": ("EFID",), "ENCH": ("EFID",),
        "ALCH": ("EFID",), "INGR": ("EFID",), "SCRL": ("EFID",),
        "ARMO": ("EITM",), "WEAP": ("EITM",), "HDPT": ("HNAM", "TNAM"),
    }
    for tag in form_fields.get(record.type, ()):
        row[tag] = [resolve(u32(value)) for name, value in record.subs if name == tag.encode() and len(value) == 4]
    row["inventory"] = [dict(item=resolve(u32(value)), count=struct.unpack_from("<i", value, 4)[0])
                        for tag, value in record.subs if tag == b"CNTO" and len(value) >= 8]
    if record.type in ("LVLN", "LVLI", "LVSP"):
        row["entries"] = [resolve(struct.unpack_from("<I", value, 4)[0]) for tag, value in record.subs if tag == b"LVLO"]
    if record.type in ("OTFT", "FLST"):
        tag = b"INAM" if record.type == "OTFT" else b"LNAM"
        row["entries"] = [resolve(value[0]) for name, data in record.subs if name == tag for value in struct.iter_unpack("<I", data)]
    if record.type == "ARMO":
        row["armature"] = [resolve(u32(value)) for tag, value in record.subs if tag == b"MODL" and len(value) == 4]
    if record.type == "SHOU":
        row["links"] += [resolve(u32(data[4:])) for tag, data in record.subs if tag == b"SNAM" and len(data) >= 8]
    if record.type in ("ARMA", "ARMO", "WEAP"):
        # Alternate texture sets contain a counted name, FormID and 3D index.
        for tag, data in record.subs:
            if tag in (b"MODS", b"MO2S", b"MO3S", b"MO4S", b"MO5S"):
                pos = 4
                for _ in range(u32(data)):
                    size = u32(data[pos:]); pos += 4 + size
                    target = resolve(u32(data[pos:])); pos += 8
                    if target not in NULL_TEXTURE_SETS:
                        row["links"].append(target)
    if record.type == "NPC_":
        acbs = record.get(b"ACBS") or b""
        row.update(race=link(b"RNAM"), template=link(b"TPLT"), combat_style=link(b"ZNAM"),
                   template_flags=struct.unpack_from("<H", acbs, 18)[0] if len(acbs) >= 20 else 0,
                   actor_flags=u32(acbs), aggression=(record.get(b"AIDT") or b"\0")[0],
                   factions=[resolve(u32(value)) for tag, value in record.subs if tag == b"SNAM"],
                   headparts=[resolve(u32(value)) for tag, value in record.subs if tag == b"PNAM"])
    if record.type == "SPEL":
        data = record.get(b"SPIT") or b""
        row["spell_type"] = struct.unpack_from("<I", data, 8)[0] if len(data) >= 12 else None
        row["cast_type"] = struct.unpack_from("<I", data, 16)[0] if len(data) >= 20 else None
        row["equip_type"] = link(b"ETYP")
    if record.type == "CSTY":
        data = record.get(b"CSGD") or b""
        row["magic_score"] = struct.unpack_from("<f", data, 20)[0] if len(data) >= 24 else None
    if record.type == "RACE":
        row["skeletons"] = [a["path"] for a in row["assets"] if a["field"] == "ANAM"]
        row["projects"] = [a["path"] for a in row["assets"] if a["path"].endswith(".hkx")]
    form_tags = {b"RNAM", b"WNAM", b"TPLT", b"INAM", b"DOFT", b"SOFT", b"SPLO", b"PNAM", b"PKID",
                 b"VTCK", b"DPLT", b"CNAM", b"HCLF", b"ZNAM", b"GNAM", b"CRIF", b"FTST", b"ATKR"}
    canonical = []
    for tag, value in record.subs:
        if record.type == "NPC_" and tag in form_tags and len(value) == 4:
            value = resolve(u32(value))
        elif record.type == "NPC_" and tag in (b"CNTO", b"SNAM", b"PRKR") and len(value) >= 4:
            value = (resolve(u32(value)), value[4:].hex())
        elif record.type == "NPC_" and tag == b"KWDA":
            value = [resolve(item[0]) for item in struct.iter_unpack("<I", value)]
        elif tag == b"VMAD":
            value = row["scripts"] if not row["errors"] else value.hex()
        else:
            value = value.hex()
        canonical.append((tag.decode(), value))
    row["material_sha256"] = hashlib.sha256(json.dumps([row["flags"], canonical], sort_keys=True).encode()).hexdigest()
    for tag in ("SPLO", "WNAM", "DOFT", "SOFT", "EFID", "EITM", "FTST", "TNAM"):
        row["links"] += row.get(tag, [])
    row["links"] += row.get("armature", []) + row.get("headparts", []) + row.get("HNAM", [])
    row["links"] += [item["item"] for item in row["inventory"]]
    return row


def records(layout):
    winners, baseline, touched, errors = {}, {}, set(), []
    for plugin in layout["plugins"]:
        path = ROOT / plugin["path"]
        data = path.read_bytes()
        plugin["sha256"] = hashlib.sha256(data).hexdigest()
        header = Record(next(walk(data))[1])
        masters = [value.rstrip(b"\0").decode("cp1252") for tag, value in header.subs if tag == b"MAST"] + [path.name]
        for tag, raw, _, _ in walk(data):
            if tag not in TYPES:
                continue
            try:
                row = decode_record(raw, plugin, masters)
            except (ValueError, IndexError, struct.error) as exc:
                errors.append(dict(plugin=path.name, type=tag.decode(), form=f"{u32(raw[12:]):08X}", error=repr(exc)))
                continue
            key = row["id"]
            if path.name.casefold() in VANILLA:
                baseline[key] = row
            elif tag == b"NPC_":
                base = baseline.get(key)
                if base is None or row["material_sha256"] != base["material_sha256"]:
                    touched.add(key)
            winners[key] = row
    return winners, touched, errors


def leaves(key, table, trail=()):
    if key in trail:
        raise ValueError("Cyclic leveled list: " + " -> ".join((*trail, key)))
    if key not in table or table[key]["flags"] & 0x20:
        raise ValueError("Missing or deleted record: " + str(key))
    row = table[key]
    if row["type"] in ("LVLN", "LVLI", "LVSP"):
        return sorted({leaf for entry in row.get("entries", []) for leaf in leaves(entry, table, (*trail, key))})
    return [key]


def inherit(key, field, flag, table, trail=()):
    if key in trail:
        raise ValueError("Cyclic NPC template: " + " -> ".join((*trail, key)))
    row = table[key]
    template = row.get("template")
    if template and row.get("template_flags", 0) & flag:
        return [value for base in leaves(template, table) for value in inherit(base, field, flag, table, (*trail, key))]
    value = row.get(field)
    return value if isinstance(value, list) else [value] if value else []


class Assets:
    def __init__(self, layout):
        self.winners, self.readers, self.dependencies, self.hkx_roots = {}, {}, {}, {}
        for archive in layout["archives"]:
            if not archive["vfs_visible"]:
                continue
            reader = BsaReader(ROOT / archive["path"])
            self.readers[archive["path"]] = reader
            for member in reader.files:
                key = member.replace("\\", "/").casefold()
                self.winners[key] = dict(kind="bsa", mod=archive["mod"], path=archive["path"], member=member)
        for mod, root in layout["roots"]:
            for directory in ("meshes", "textures", "scripts"):
                folder = root / directory
                if folder.is_dir():
                    for parent, _, names in os.walk(folder):
                        for name in names:
                            path = Path(parent) / name
                            self.winners[path.relative_to(root).as_posix().casefold()] = dict(kind="loose", mod=mod, path=scripts.relative(path))

    def read(self, key):
        row = self.winners[key]
        return self.readers[row["path"]].read(row["member"]) if row["kind"] == "bsa" else (ROOT / row["path"]).read_bytes()

    def check(self, key):
        return dict(asset=key, exists=key in self.winners, provider=self.winners.get(key))

    def expand(self, key):
        if key in self.dependencies:
            return self.dependencies[key]
        result = dict(self.check(key), dependencies=[], errors=[])
        self.dependencies[key] = result
        if not result["exists"]:
            return result
        if key.endswith(".nif"):
            try:
                mesh = nif.parse(self.read(key))
                for kind, block in zip(mesh.types, mesh.blocks):
                    if kind == "BSShaderTextureSet":
                        result["dependencies"] += [asset_path(s, "textures") for s in nif.textures(block) if s]
            except (ValueError, IndexError, struct.error) as exc:
                result["errors"].append("NIF parse failed: " + repr(exc))
        elif key.endswith(".hkx"):
            root = self.hkx_roots.setdefault(key, str(PurePosixPath(key).parent))
            raw = self.read(key)
            result["hkx_type"] = next((kind for signature, kind in
                ((b"hkbBehaviorGraph", "behavior-graph"), (b"hkbCharacterData", "character"),
                 (b"hkbProjectData", "project"), (b"hkaSkeleton", "skeleton"), (b"hkaAnimation", "animation"))
                if signature in raw), "unknown")
            for match in re.finditer(rb"[^\x00-\x1f\x7f-\xff]{1,240}\.hkx\x00", raw, re.I):
                text = match[0][:-1].decode("ascii").replace("\\", "/")
                lower = text.casefold()
                if ".hkx" in lower[:-4] or any(part in {"animations", "sharedkillmoves"} for part in lower.split("/")):
                    continue
                if lower.startswith(("meshes/", "actors/")):
                    candidates = [asset_path(text)]
                elif "/" in text:
                    candidates = [asset_path(str(PurePosixPath(root) / text))]
                else:
                    candidates = [asset_path(str(parent / text)) for parent in (PurePosixPath(root), PurePosixPath(key).parent)]
                for candidate in dict.fromkeys(candidates):
                    if candidate == key:
                        continue
                    if candidate not in self.winners and ("/" not in text or not any(part in lower for part in ("behavior", "skeleton", "characters"))):
                        continue
                    self.hkx_roots.setdefault(candidate, root)
                    child = self.expand(candidate)
                    if child.get("hkx_type") == "animation":
                        continue
                    result["dependencies"].append(candidate)
        result["dependencies"] = sorted(set(result["dependencies"]))
        return result

    def close(self):
        for reader in self.readers.values():
            reader.close()


def inventory(layout, table, touched, assets, provider_map):
    membership, issues = defaultdict(list), []
    leveled = {}
    for key, row in table.items():
        if row["type"] not in ("LVLN", "LVLI", "LVSP") or row["flags"] & 0x20:
            continue
        try:
            leveled[key] = leaves(key, table)
            if row["type"] == "LVLN":
                for base in leveled[key]:
                    membership[base].append(key)
        except ValueError as exc:
            issues.append(dict(record=key, error=str(exc)))
    merged = {}
    metadata = ROOT / "tools/fix/monsters/merge-identities.json"
    if metadata.is_file():
        for name, merge in json.loads(metadata.read_text(encoding="utf-8"))["merges"].items():
            for source, targets in merge["map"].items():
                for before, after in targets.items():
                    merged[f"{name.casefold()}.esp:{int(after, 16) & 0xffffff:06x}"] = f"{source}:{before}"
    monsters = []
    for key in sorted(touched):
        row = table[key]
        if row["type"] != "NPC_" or row["flags"] & 0x20:
            continue
        failures, reached, todo = [], {}, []
        try:
            races = sorted(set(inherit(key, "race", 1, table)))
            spell_roots = inherit(key, "SPLO", 8, table) + [spell for race in races for spell in table.get(race, {}).get("SPLO", [])]
            spells_ = sorted({spell for root in spell_roots for spell in leaves(root, table)})
            loot = inherit(key, "inventory", 0x100, table)
            death = inherit(key, "INAM", 0x100, table)
            skins = inherit(key, "WNAM", 1, table)
            outfits = inherit(key, "DOFT", 0x100, table)
            script_sources = inherit(key, "id", 0x200, table)
            model_sources = inherit(key, "id", 1, table)
            head_textures = inherit(key, "FTST", 1, table)
            todo = [key, *script_sources, *model_sources, *head_textures, *races, *spells_, *skins, *outfits, *death, *(item["item"] for item in loot)]
        except (ValueError, KeyError) as exc:
            failures.append(str(exc)); races, spells_, loot, death, script_sources, model_sources = [], [], [], [], [], []
        while todo:
            ref = todo.pop()
            if not ref or ref in reached:
                continue
            if ref in NULL_TEXTURE_SETS:
                continue
            if ref not in table or table[ref]["flags"] & 0x20:
                failures.append("Missing record dependency: " + ref)
                continue
            value = table[ref]
            if value["type"] == "NPC_":
                value = dict(value, scripts=value["scripts"] if ref in script_sources else [],
                             assets=value["assets"] if ref in model_sources else [])
                if ref in model_sources:
                    todo += value.get("headparts", [])
            else:
                todo += value["links"] + value.get("entries", [])
            reached[ref] = value
            failures += [value["id"] + ": " + error for error in value.get("errors", [])]
            if value["type"] == "RACE":
                todo += value.get("WNAM", [])
        roots = {a["path"] for value in reached.values() for a in value["assets"]}
        for source in model_sources:
            owner, local = source.rsplit(":", 1)
            face = f"{owner}/{int(local, 16):08x}"
            for candidate in (f"meshes/actors/character/facegendata/facegeom/{face}.nif",
                              f"textures/actors/character/facegendata/facetint/{face}.dds"):
                if candidate in assets.winners:
                    roots.add(candidate)
        paths = set(roots)
        path_rows = {}
        while paths:
            path = paths.pop()
            if path in path_rows:
                continue
            checked = assets.expand(path)
            path_rows[path] = checked
            paths.update(dep for dep in checked["dependencies"] if dep not in path_rows)
            if not checked["exists"]:
                failures.append("Missing asset: " + path)
            failures += [path + ": " + error for error in checked["errors"]]
        bindings = []
        for value in reached.values():
            for script in value["scripts"]:
                path = "scripts/" + script["name"].casefold() + ".pex"
                copies = provider_map.get(path, [])
                winner = copies[-1] if copies and copies[-1]["eligible"] else None
                bindings.append(dict(record=value["id"], script={key: script[key] for key in ("name", "status")}, provider=winner))
                if not winner:
                    failures.append("Missing script: " + path + " attached to " + value["id"])
                elif "code_sha256" not in winner:
                    failures.append("Unparseable winning script: " + path + " attached to " + value["id"])
        skeletons = sorted({p for race in races for p in table.get(race, {}).get("skeletons", [])})
        projects = sorted({p for race in races for p in table.get(race, {}).get("projects", [])})
        if not skeletons:
            failures.append("Race has no resolved skeleton")
        if not projects:
            failures.append("Race has no resolved animation project")
        graphs = sorted(path for path, checked in path_rows.items() if checked.get("hkx_type") == "behavior-graph")
        if not graphs:
            failures.append("No behavior graph resolved from the animation project")
        # Include all materially overridden and added humanoids. Static disposition cannot prove that a scripted NPC is friendly.
        monsters.append(dict(id=key, edid=row["edid"], name=row["name"], provider_plugin=row["provider_plugin"],
            provider=row["provider"], mod=row["mod"], merge_source=merged.get(key),
            classification="creature or conservative humanoid combatant candidate", unique=bool(row["actor_flags"] & 0x20),
            essential=bool(row["actor_flags"] & 2), protected=bool(row["actor_flags"] & 0x800),
            aggression=row["aggression"], races=races, skeletons=skeletons, animation_projects=projects,
            behavior_graphs=graphs, leveled_lists=membership[key], spells=[dict(id=s, kind=table.get(s, {}).get("type"), type=table.get(s, {}).get("spell_type")) for s in spells_],
            death_items=death, inventory=loot,
            assets=sorted(roots), scripts=bindings, static_failures=sorted(set(failures)),
            status="fail" if failures else "pending-live"))
    return monsters, leveled, issues




def build(instance=MAIN, profile="1. Elder Souls", out=OUT):
    out.mkdir(parents=True, exist_ok=True)
    layout = scripts.release(instance, profile)
    cache_path = ROOT / ".scratch/conflict-audit/pex-contracts.json"
    cache = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.is_file() else {}
    provider_map, script_errors, _ = scripts.providers(layout, out, cache)
    save(out / "script-providers.json", provider_map)
    table, touched, errors = records(layout)
    visual = out / "visual-links"
    visual.mkdir(exist_ok=True)
    project = ROOT / "tools/dev/MonsterVisualLinks/MonsterVisualLinks.csproj"
    binary = visual / "bin/MonsterVisualLinks.dll"
    with (visual / "build.log").open("w", encoding="utf-8") as log:
        subprocess.run(["dotnet", "build", str(project), "--nologo", "-o", str(binary.parent)],
                       check=True, stdout=log, stderr=subprocess.STDOUT)
    targets = []
    for key, value in table.items():
        if value["type"] in VISUAL_TYPES or value["type"] == "RACE":
            owner, local = key.rsplit(":", 1)
            targets.append(local + ":" + owner)
    save(visual / "plan.json", dict(paths=[str(ROOT / row["path"]) for row in layout["plugins"]], targets=targets))
    with (visual / "export.log").open("w", encoding="utf-8") as log:
        subprocess.run(["dotnet", str(binary), str(visual / "plan.json"), str(visual / "providers.jsonl")],
                       check=True, stdout=log, stderr=subprocess.STDOUT)
    visual_dependencies = {}
    with (visual / "providers.jsonl").open(encoding="utf-8-sig") as stream:
        for line in stream:
            exported = json.loads(line)
            local, owner = exported["key"].split(":", 1)
            key = owner.casefold() + ":" + local.casefold()
            value = table[key]
            if Path(exported["path"]).resolve() != (ROOT / value["provider"]).resolve():
                continue
            accepted = []
            for link in exported["links"]:
                local, owner = link["key"].split(":", 1)
                target = owner.casefold() + ":" + local.casefold()
                if target in table and table[target]["type"] in VISUAL_TYPES:
                    accepted.append(target)
                elif target not in table and target not in NULL_TEXTURE_SETS and link["expected"] in VISUAL_GETTERS:
                    value["errors"].append(f"Missing typed visual record {link['expected']}: {target}")
            value["links"] = sorted(set(value["links"] + accepted))
            visual_dependencies[key] = accepted
    assets = Assets(layout)
    try:
        monsters, leveled, leveled_errors = inventory(layout, table, touched, assets, provider_map)
    finally:
        assets.close()
    changed = [row["path"] for row in layout["plugins"] if hashlib.sha256((ROOT / row["path"]).read_bytes()).hexdigest() != row["sha256"]]
    if changed:
        raise RuntimeError("Plugin inputs changed during the offline inventory; rerun after installation: " + ", ".join(changed))
    result = dict(schema=1, instance=scripts.relative(instance), profile=profile, visual_dependencies=visual_dependencies,
        selection="All added or changed active NPC_ bases, including all unique NPCs and conservative humanoid candidates. No disposition-based exclusion.",
        plugins=layout["plugins"],
        missing_plugins=layout["missing_plugins"], monsters=monsters, leveled_lists=leveled,
        errors=errors + leveled_errors, script_parse_errors=script_errors, asset_checks=assets.dependencies,
        vmad_records={key: dict(edid=value["edid"], provider_plugin=value["provider_plugin"], scripts=value["scripts"])
                      for key, value in table.items() if value["scripts"]})
    digest = hashlib.sha256()
    for chunk in json.JSONEncoder(sort_keys=True, ensure_ascii=False).iterencode(result):
        digest.update(chunk.encode())
    result["fingerprint"] = digest.hexdigest()
    save(out / "inventory.json", result)
    render(result, out)
    return result

def render(data, out, progress=None):
    results = (progress or {}).get("results", {})
    statuses = Counter(results.get(row["id"], {}).get("status", row["status"]) for row in data["monsters"])
    findings = defaultdict(list)
    for row in data["monsters"]:
        for reason in row["static_failures"]:
            findings[reason].append(row["id"])
    save(out / "static-findings.json", dict(findings))
    offline_path, reference_path = out / "offline-verification.json", out / "reference-crosscheck.json"
    offline = json.loads(offline_path.read_text(encoding="utf-8")) if offline_path.is_file() else None
    reference = json.loads(reference_path.read_text(encoding="utf-8")) if reference_path.is_file() else None
    lines = ["# Monster sweep", "", "Goal: inventory every added or changed creature and hostile NPC, then exercise small batches in qasmoke during downtime.", "",
             "## Summary", "", "No live sweep has run." if not (progress or {}).get("attempts") else "Runtime results come from the recorded DevBench rows.", "",
             data.get("selection", "Selection includes all added or changed NPC bases, including friendly humanoid candidates."), "",
             f"{'Live representative cases' if data.get('case_plan') else 'Inventoried bases'}: {len(data['monsters'])}. Unique representatives: {sum(row['unique'] for row in data['monsters'])}.",
             f"Verdicts: `{json.dumps(dict(statuses), sort_keys=True)}`.",
             f"Distinct static findings: {len(findings)}. Affected-monster counts are not distinct bug counts.",
             f"Inventory errors: {len(data['errors'])}. Missing plugins: {len(data['missing_plugins'])}.", "",
             "The complete asset providers, skeletons, animation projects, behavior graphs, spells, loot, VMAD bindings and script provider map are in [inventory.json](inventory.json) and [script-providers.json](script-providers.json). Per-monster script names link to full VMAD data in inventory.json's vmad_records map.", "",
             "Animation clips are exercised live. Static Havok dependencies cover skeletons, animation projects, character files and behavior graphs, not optional clip names in generated graphs.", ""]
    if offline:
        lines += ["## Recorded offline verification", "", "```json", json.dumps(offline, indent=2), "```", ""]
    if reference:
        lines += ["## Raw FormID cross-check", "", reference["conclusion"], "",
                  f"Concrete link counts: `{json.dumps(reference['counts'], sort_keys=True)}`.",
                  f"The saved typed-reference baseline has {reference['baseline']['problem_count']} problems. Matching AlchemyAdjustments source-record problems: {len(reference['baseline']['matched_problems'])}.",
                  "The exact current and Original TES4 headers, master tables, ingredient EFIDs, typed resolutions and per-ingredient loot reach counts are in [reference-crosscheck.json](reference-crosscheck.json).", ""]
    lines += ["## Static failures", "", "| Finding | Affected bases | Example |", "|---|---|---|"]
    for reason, bases in sorted(findings.items()):
        lines.append(f"| {reason.replace('|', '/')} | {len(bases)} | {bases[0]} |")
    lines += ["", "All affected identities for each finding are in [static-findings.json](static-findings.json).", ""]
    if data["errors"] or data["missing_plugins"]:
        lines += ["```json", json.dumps(dict(errors=data["errors"], missing_plugins=data["missing_plugins"]), indent=2), "```", ""]
    lines += ["## Per-monster results", "", "| Base | Winning record plugin | Unique | Verdict | Reason and evidence |", "|---|---|---|---|---|"]
    for row in data["monsters"]:
        result = results.get(row["id"], {})
        status = result.get("status", row["status"])
        reason = "; ".join(result.get("failures", row["static_failures"])) or "Live checks not run"
        evidence = result.get("evidence", "inventory.json#" + row["id"])
        lines.append(f"| {row['id']} {row['edid'] or ''} | {row['provider_plugin']} | {row['unique']} | {status} | {reason.replace('|', '/')} ({evidence}) |")
    lines += ["", "## Crash bisection state", "", "```json", json.dumps((progress or {}).get("bisection", []), indent=2), "```", "",
              "## Offline preparation", "", "See [the runner guide](../../tools/dev/monster-sweep.md) for build, test, start and resume commands. The runner reloads the clean qasmoke base save after loot checks. It never writes to MO2.", ""]
    (out / "report.md").write_text("\n".join(lines), encoding="utf-8")
    save(out / "summary.json", dict(monsters=len(data["monsters"]), statuses=dict(statuses), distinct_static_findings=len(findings),
        inventory_errors=data["errors"], missing_plugins=data["missing_plugins"], offline_verification=offline,
        reference_crosscheck=reference["counts"] if reference else None, bisection=(progress or {}).get("bisection", [])))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--instance", type=Path, default=MAIN)
    parser.add_argument("--profile", default="1. Elder Souls")
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    result = build(args.instance.resolve(), args.profile, args.out.resolve())
    print(json.dumps(dict(monsters=len(result["monsters"]), errors=len(result["errors"]), report=str(args.out / "report.md"))))


if __name__ == "__main__":
    main()
