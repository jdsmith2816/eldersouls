"""Offline audit of every distinct body model/ARMA profile in the frozen monster coverage plan.

Records come from the hash-pinned plugin snapshots. Assets come from the flat lane's own Data bytes:
winning loose files, then the archives the flat game mounts (the INI lists, then each active plugin's
`<plugin>.bsa` and `<plugin> - Textures.bsa` in load order). No game, MO2 read or instance write.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import configparser
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
from types import SimpleNamespace

import monster_inventory as inventory
import monster_cases
from tools.audit.tree_geometry import Geometry
from tools.fix.monsters import nif
from tools.reconstruct.esp_edit import Record
from tools.reconstruct.wjlib import BsaReader
from tools.upgrade.stale_forwards import BASE_MASTERS

ROOT = inventory.ROOT
COVERAGE = inventory.OUT / "coverage-variants.json"
INVENTORY = inventory.OUT / "inventory.json"
PINS = inventory.OUT / "release-pins.json"
AUDIT = inventory.OUT / "body-audit"
LANE = ROOT / "lanes/flat"
PYNIFLY = inventory.OUT / "model-bounds/pynifly/io_scene_nifly"
CODE = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
RECORDS = {b"NPC_", b"RACE", b"ARMO", b"ARMA", b"LVLN", b"TXST"}
VANILLA_STEMS = {Path(name).stem.casefold() for name in BASE_MASTERS}
NODES = {"NiNode", "BSFadeNode", "BSLeafAnimNode", "BSTreeNode", "NiBillboardNode", "BSMultiBoundNode",
         "BSOrderedNode", "BSValueNode", "BSBlastNode", "BSDamageStage", "NiSwitchNode", "NiLODNode",
         "BSRangeNode", "BSDebrisNode", "NiSortAdjustNode", "BSMasterParticleSystem"}
SKINS = {"NiSkinInstance", "BSDismemberSkinInstance"}
ENVMAP, GLOW, PARALLAX, FACEGEN, PARALLAX_OCCLUSION, MULTILAYER, EYE = 1, 2, 3, 4, 7, 11, 16
MODEL_SPACE_NORMALS, GREYSCALE = 0x1000, 0x30
SOFT_LIGHTING, RIM_LIGHTING, BACK_LIGHTING = 0x2000000, 0x4000000, 0x8000000
SEVERITY_BY_USE = {"used": "fail", "uncertain": "review", "unused": "note"}
TEXTURE_CODES = {"missing-texture", "malformed-texture"}
POLICY = dict(
    profile="Distinct (models, body_armature) signature of the frozen coverage cases; every case, base, race and skeleton mapped to it is kept.",
    loads="Each base's traits sources give (race, sex, skin ARMO). The NPC skin wins over the race skin.",
    arma_selection="An ARMA renders when it lists the race or the race's armor race. Two engine readings are evaluated: race or armor race, "
                   "and armor race only. The first matching ARMA keeps a biped slot; a later ARMA whose slots are all taken does not render; "
                   "a partially covered later ARMA is evaluated both rendered and not rendered.",
    models="Female uses MOD3, else MOD2 (vanilla female Falmer use male-only ARMAs). Weight-slider ARMAs load both _0 and _1.",
    verdict="fail: every engine reading has a certain defect (missing asset, malformed NIF/DDS, absent skin bone, no matching ARMA). "
            "review: unsupported parsing, ambiguous provider, flat lane missing an asset the release inventory had, or readings disagree. "
            "pass: every reading is clean. Notes never change a verdict.",
    textures="Diffuse and normal slots are always sampled. Optional slots follow the BSLightingShaderProperty material type and flags; "
             "a missing optional texture is a fail when the slot is used, review when its use is uncertain, and a note when unused. "
             "A missing NIF texture on a shape an ARMA alternate texture set targets (3D name or index), or on a skin-tint shader "
             "with an ARMA skin texture, is review. An alternate or skin texture that is not a TXST record is a note.",
    readers="Each NIF is parsed from its own block table, then read again by the pinned PyNifly DLL in a child process. "
            "Disagreeing skin bones, node names or diffuse paths, or a PyNifly failure, are review.",
    vanilla_precedent="A finding the base game's own archived NIF also has (same texture string, or the same absent bones on that skeleton) is a note.",
    live_cases="Only review profiles without a certain failure become extra live cases.")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def u32(data, offset=0):
    return struct.unpack_from("<I", data, offset)[0]


def text(value):
    return value.rstrip(b"\0").decode("cp1252")


def finding(severity, code, **detail):
    return dict(severity=severity, code=code, **detail)


def malformed(facts):
    return any(item["code"] == "malformed-nif" for item in facts["findings"])


def status(findings):
    severities = {item["severity"] for item in findings}
    return "fail" if "fail" in severities else "review" if "review" in severities else "pass"


def combine(statuses):
    """One verdict across engine readings: certain only when every reading agrees."""
    distinct = set(statuses)
    return distinct.pop() if len(distinct) == 1 else "review"


def relative(path):
    path = Path(path).resolve()
    return path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) else str(path)


def absolute(display):
    path = Path(display)
    return path if path.is_absolute() else ROOT / path


def resolver(masters):
    def resolve(value):
        if not value:
            return None
        slot = value >> 24
        owner = masters[slot] if slot < len(masters) - 1 else masters[-1]
        return f"{owner.casefold()}:{value & 0xffffff:06x}"
    return resolve


def envelope(data):
    """Block types, block bytes and header strings of a Skyrim LE/SE NIF, plus any bytes after its footer."""
    cursor = data.index(b"\n") + 1

    def take(fmt):
        nonlocal cursor
        value = struct.unpack_from("<" + fmt, data, cursor)[0]
        cursor += struct.calcsize("<" + fmt)
        return value

    def string(fmt="I"):
        nonlocal cursor
        size = take(fmt)
        value = data[cursor:cursor + size]
        if len(value) != size:
            raise ValueError("Truncated NIF header string")
        cursor += size
        return text(value)

    version, endian, user, count, stream = take("I"), take("B"), take("I"), take("I"), take("I")
    if (version, endian, user) != (0x14020007, 1, 12) or stream not in (83, 100):
        raise ValueError(f"Not a Skyrim NIF header: version {version:#x}, user {user}, stream {stream}")
    for _ in range(3):
        string("B")
    names = [string() for _ in range(take("H"))]
    kinds = [names[take("H")] for _ in range(count)]
    sizes = [take("I") for _ in range(count)]
    string_count = take("I")
    take("I")
    strings = [string() for _ in range(string_count)]
    for _ in range(take("I")):
        take("I")
    blocks = []
    for size in sizes:
        block = data[cursor:cursor + size]
        if len(block) != size:
            raise ValueError("Truncated NIF block")
        blocks.append(block)
        cursor += size
    for _ in range(take("I")):
        take("i")
    return kinds, blocks, strings, len(data) - cursor


def slot_use(slot, shader, flags1, flags2):
    """Whether a BSLightingShaderProperty of this material type and flags samples a texture-set slot."""
    if slot in (0, 1):
        return "used"
    if slot == 2:
        return "used" if shader in (GLOW, FACEGEN) or flags2 & (SOFT_LIGHTING | RIM_LIGHTING) else "uncertain"
    if slot == 3:
        return "used" if shader in (PARALLAX, PARALLAX_OCCLUSION, FACEGEN) else "unused"
    if slot in (4, 5):
        return "used" if shader in (ENVMAP, MULTILAYER, EYE) else "unused"
    if slot == 6:
        return "used" if shader in (FACEGEN, MULTILAYER) else "unused"
    if slot == 7:
        return "used" if flags2 & BACK_LIGHTING or flags1 & MODEL_SPACE_NORMALS else "uncertain"
    return "uncertain"


def lighting_textures(index, block, kinds, blocks):
    extra = u32(block, 8)
    shader, flags1, flags2 = u32(block), u32(block, 16 + 4 * extra), u32(block, 20 + 4 * extra)
    reference = struct.unpack_from("<i", block, 40 + 4 * extra)[0]
    if reference == -1:
        return []
    if not 0 <= reference < len(kinds) or kinds[reference] != "BSShaderTextureSet":
        raise ValueError("Lighting shader texture-set reference is not a BSShaderTextureSet")
    return [dict(block=index, shader=f"lighting:{shader}", slot=slot, path=path.rstrip("\0"), use=slot_use(slot, shader, flags1, flags2))
            for slot, path in enumerate(nif.textures(blocks[reference])) if path.rstrip("\0")]


def effect_textures(index, block):
    extra = u32(block, 4)
    flags1 = u32(block, 12 + 4 * extra)
    cursor = 36 + 4 * extra

    def sized():
        nonlocal cursor
        size = u32(block, cursor)
        value = block[cursor + 4:cursor + 4 + size]
        cursor += 4 + size
        return text(value)

    source = sized()
    cursor += 4 + 16 + 16 + 4 + 4
    greyscale = sized()
    if cursor != len(block):
        raise ValueError("Unexpected BSEffectShaderProperty layout")
    return [dict(block=index, shader="effect", slot=slot, path=path, use=use) for slot, path, use in
            ((0, source, "used"), (1, greyscale, "used" if flags1 & GREYSCALE else "unused")) if path]


def mesh_facts(data):
    """Node names, skin bone names and shader texture references from one NIF's own blocks."""
    try:
        kinds, blocks, strings, trailing = envelope(data)
    except (ValueError, IndexError, struct.error, UnicodeDecodeError) as error:
        return dict(nodes=[], bones=[], textures=[], findings=[finding("fail", "malformed-nif", error=str(error))])
    findings = [finding("review", "nif-trailing-bytes", bytes=trailing)] if trailing else []
    names = {}
    for index, (kind, block) in enumerate(zip(kinds, blocks)):
        if kind in NODES and len(block) >= 4 and u32(block) < len(strings):
            names[index] = strings[u32(block)]
    bones, textures = set(), []
    for index, (kind, block) in enumerate(zip(kinds, blocks)):
        try:
            if kind in SKINS:
                count = u32(block, 12)
                end = 16 + 4 * count
                expected = end if kind == "NiSkinInstance" else end + 4 + 4 * u32(block, end)
                if len(block) != expected:
                    findings.append(finding("fail", "malformed-nif", error=f"{kind} block {index} size does not match its bone list"))
                    continue
                for reference in struct.unpack_from(f"<{count}i", block, 16):
                    if reference in names:
                        bones.add(names[reference])
                    else:
                        findings.append(finding("review", "unsupported-nif", error=f"{kind} block {index} bone {reference} is not a named node"))
            elif kind == "BSLightingShaderProperty":
                textures += lighting_textures(index, block, kinds, blocks)
            elif kind == "BSEffectShaderProperty":
                textures += effect_textures(index, block)
        except (ValueError, IndexError, struct.error, UnicodeDecodeError) as error:
            findings.append(finding("review", "unsupported-nif", error=f"{kind} block {index}: {error}"))
    return dict(nodes=sorted(set(names.values())), bones=sorted(bones), textures=textures, findings=findings)


def texture_facts(key, data):
    if not key.endswith(".dds"):
        return [finding("review", "unsupported-texture", error="Not a DDS path")]
    if len(data) < 128 or data[:4] != b"DDS " or u32(data, 4) != 124:
        return [finding("fail", "malformed-texture", error="Missing DDS magic or 124-byte header")]
    return []


def texture_key(value):
    """The Data key a NIF or TXST texture string names, and whether it was an absolute path."""
    if any(ord(character) < 32 for character in value):
        return None, False
    lowered = value.replace("\\", "/").casefold()
    if ":" in lowered or lowered.startswith("/"):
        _, found, rest = lowered.rpartition("/data/")
        return (inventory.asset_path(rest, "textures") if found else None), True
    try:
        return inventory.asset_path(value, "textures"), False
    except ValueError:
        return None, False


def slot_choices(matched, slots):
    """Rendered ARMA tuples: the first ARMA keeps a biped slot, a partially covered later one may or may not render."""
    choices = [((), 0)]
    for arma in matched:
        mask, following = slots(arma), []
        for rendered, taken in choices:
            if not mask & taken:
                following.append((rendered + (arma,), taken | mask))
            elif mask & ~taken:
                following += [(rendered + (arma,), taken | mask), (rendered, taken)]
            else:
                following.append((rendered, taken))
        choices = following
    return list(dict.fromkeys(rendered for rendered, _ in choices))


class Records:
    """Winning NPC_, RACE, ARMO, ARMA, LVLN and TXST records from the hash-pinned plugin snapshots.

    A snapshot whose bytes match an explicit release-pins.json approval instead of its frozen hash is read
    and recorded in `accepted_deltas`; any other hash change stops the audit."""

    def __init__(self, plan, approvals):
        self.table, self.raw, self.races, self.armas, self.accepted_deltas = {}, {}, {}, {}, []
        for pin in plan["input_snapshots"]:
            path = ROOT / pin["path"]
            data = path.read_bytes()
            actual = digest(data)
            approval = approvals.get(path.name.casefold(), {})
            if actual != pin["sha256"]:
                if actual != approval.get("sha256"):
                    raise RuntimeError(f"Pinned plugin snapshot changed without approval: {pin['path']} {actual}")
                self.accepted_deltas.append(dict(path=pin["path"], frozen_sha256=pin["sha256"], accepted_sha256=actual,
                                                 reason=approval.get("reason"), evidence=approval.get("evidence")))
            header = Record(next(inventory.walk(data))[1])
            masters = [text(value) for tag, value in header.subs if tag == b"MAST"] + [path.name]
            plugin = dict(path=pin["path"], mod=None)
            for tag, raw, _, _ in inventory.walk(data):
                if tag in RECORDS:
                    row = inventory.decode_record(raw, plugin, masters)
                    self.table[row["id"]] = row
                    self.raw[row["id"]] = (Record(raw), resolver(masters))
        for pin in plan["additional_source_pins"]:
            if digest((ROOT / pin["path"]).read_bytes()) != pin["sha256"]:
                raise RuntimeError("Pinned additional source changed: " + pin["path"])

    def race(self, key):
        if key not in self.races:
            record, resolve = self.raw[key]
            skeletons, sex = {}, None
            for tag, value in record.subs:
                if tag in (b"MNAM", b"FNAM"):
                    sex = "male" if tag == b"MNAM" else "female"
                elif tag == b"ANAM" and sex and sex not in skeletons:
                    skeletons[sex] = inventory.asset_path(text(value))
            armor = record.get(b"RNAM")
            self.races[key] = dict(edid=self.table[key]["edid"], skeletons=skeletons, skins=self.table[key].get("WNAM", []),
                                   armor_race=resolve(u32(armor)) if armor and len(armor) == 4 else None)
        return self.races[key]

    def arma(self, key):
        if key not in self.armas:
            record, resolve = self.raw[key]

            def model(tag):
                value = record.get(tag)
                return inventory.asset_path(text(value)) if value and value.rstrip(b"\0") else None

            def form(tag):
                value = record.get(tag)
                return resolve(u32(value)) if value and len(value) == 4 else None

            def alternates(tag):
                value, found, cursor = record.get(tag), [], 4
                for _ in range(u32(value) if value else 0):
                    size = u32(value, cursor)
                    name = text(value[cursor + 4:cursor + 4 + size])
                    cursor += 4 + size
                    found.append(dict(name=name, texture_set=resolve(u32(value, cursor)), index=u32(value, cursor + 4)))
                    cursor += 8
                return found

            weight = record.get(b"DNAM") or bytes(4)
            self.armas[key] = dict(
                edid=self.table[key]["edid"],
                races=[resolve(u32(value)) for tag, value in record.subs if tag in (b"RNAM", b"MODL") and len(value) == 4],
                slots=u32(record.get(b"BOD2") or record.get(b"BODT") or bytes(4)),
                male=dict(model=model(b"MOD2"), weight=bool(weight[2] & 2), skin_texture=form(b"NAM0"), alternates=alternates(b"MO2S")),
                female=dict(model=model(b"MOD3"), weight=bool(weight[3] & 2), skin_texture=form(b"NAM1"), alternates=alternates(b"MO3S")))
        return self.armas[key]

    def texture_set(self, key):
        row = self.table.get(key)
        return None if row is None or row["type"] != "TXST" else [
            (int(asset["field"][2:]), asset["path"]) for asset in row["assets"] if asset["field"].startswith("TX")]

    def loads(self, base):
        """(race, sex, skin ARMO) of each traits source; the NPC skin wins over the race skin."""
        result = []
        for source in inventory.inherit(base, "id", 1, self.table):
            row = self.table[source]
            sex = "female" if row["actor_flags"] & 1 else "male"
            skins = row.get("WNAM") or self.race(row["race"])["skins"]
            result += [(row["race"], sex, skin) for skin in skins] or [(row["race"], sex, None)]
        return result

    def worlds(self, race, skin):
        """Rendered ARMA tuples under each unresolved engine reading, with the readings that produce them."""
        armor = self.race(race)["armor_race"]
        rules = {"race or armor race": {race, armor} - {None}, "armor race only": {armor or race}}
        armatures = [arma for arma in self.table[skin].get("armature", []) if arma in self.raw]
        worlds = defaultdict(list)
        for rule, accepted in rules.items():
            matched = [arma for arma in armatures if accepted & set(self.arma(arma)["races"])]
            for rendered in slot_choices(matched, lambda arma: self.arma(arma)["slots"]):
                worlds[rendered].append(rule)
        return worlds


class FlatData:
    """The flat game's Data view: winning loose files, then mounted archives in engine load order."""

    def __init__(self, lane):
        self.data, profile = Path(lane) / "Game/Data", Path(lane) / "Profile"
        found = {path.name.casefold(): path for path in self.data.iterdir() if path.suffix.casefold() == ".bsa"}
        settings = configparser.ConfigParser(strict=False, interpolation=None)
        for name in ("Skyrim.ini", "SkyrimCustom.ini"):
            if (profile / name).is_file():
                settings.read_string((profile / name).read_text(encoding="utf-8-sig", errors="replace"))
        listed = [name.strip() for key in ("sResourceArchiveList", "sResourceArchiveList2")
                  for name in settings.get("Archive", key, fallback="").split(",") if name.strip()]
        lines = (profile / "plugins.txt").read_text(encoding="utf-8-sig").splitlines()
        active = {name.casefold() for name in BASE_MASTERS} | {line[1:].strip().casefold() for line in lines if line.startswith("*")}
        order = [line.strip() for line in (profile / "loadorder.txt").read_text(encoding="utf-8-sig").splitlines()
                 if line.strip() and not line.startswith("#")]
        names = {}
        for name in [*BASE_MASTERS, *order, *(line[1:].strip() for line in lines if line.startswith("*"))]:
            names.setdefault(name.casefold(), name)
        self.plugins = [name for key, name in names.items() if key in active]
        mounted, uncertain = [], {}
        for name in listed:
            if name.casefold() in found and name.casefold() not in mounted:
                mounted.append(name.casefold())
        self.missing_ini_archives = [name for name in listed if name.casefold() not in found]
        for plugin in self.plugins:
            stem = Path(plugin).stem.casefold()
            own = (stem + ".bsa", stem + " - textures.bsa")
            mounted += [name for name in own if name in found and name not in mounted]
            uncertain.update({name: len(mounted) - 0.5 for name in found
                              if name.startswith(stem + " - ") and name not in own and name not in mounted})
        self.archives = {}
        for name, path in found.items():
            rank = mounted.index(name) if name in mounted else uncertain.get(name)
            state = "mounted" if name in mounted else "uncertain" if name in uncertain else "unmounted"
            vanilla = state == "mounted" and (name.startswith("skyrim - ") or name.split(" - ")[0].removesuffix(".bsa") in VANILLA_STEMS)
            self.archives[name] = dict(path=path, display=relative(path), rank=rank, state=state, vanilla=vanilla)
        self.loose = {}
        for top in ("meshes", "textures"):
            for parent, _, files in os.walk(self.data / top):
                for file in files:
                    path = Path(parent) / file
                    self.loose[path.relative_to(self.data).as_posix().casefold()] = path
        self.readers, self.members = {}, defaultdict(list)
        for name, archive in sorted(self.archives.items(), key=lambda item: (item[1]["rank"] is None, item[1]["rank"] or 0)):
            reader = self.readers[name] = BsaReader(archive["path"])
            for member in reader.files:
                key = member.replace("\\", "/").casefold()
                if key.startswith(("meshes/", "textures/")):
                    self.members[key].append(dict(kind="bsa", archive=name, member=member))

    def describe(self):
        def order(state):
            return [archive["display"] for _, archive in sorted(
                ((name, archive) for name, archive in self.archives.items() if archive["state"] == state),
                key=lambda item: (item[1]["rank"] is None, item[1]["rank"] or 0, item[0]))]
        return dict(data=relative(self.data), plugins=self.plugins, mounted_archives=order("mounted"),
                    uncertain_archives=order("uncertain"), unmounted_archives=order("unmounted"),
                    missing_ini_archives=self.missing_ini_archives, loose_files=len(self.loose))

    def resolve(self, key):
        copies = self.members.get(key, [])
        mounted = [copy for copy in copies if self.archives[copy["archive"]]["state"] == "mounted"]
        uncertain = [copy for copy in copies if self.archives[copy["archive"]]["state"] == "uncertain"]
        winner = dict(kind="loose", path=relative(self.loose[key])) if key in self.loose else mounted[-1] if mounted else None
        later = [copy for copy in uncertain if winner is None or winner["kind"] == "bsa" and
                 self.archives[copy["archive"]]["rank"] > self.archives[winner["archive"]]["rank"]]
        state = "ambiguous" if later else "found" if winner else "missing"
        result = dict(status=state, provider=winner, overridden=[copy for copy in mounted if copy is not winner])
        if later:
            result["uncertain"] = later
        unmounted = [copy for copy in copies if self.archives[copy["archive"]]["state"] == "unmounted"]
        if unmounted:
            result["unmounted"] = unmounted
        return result

    def vanilla(self, key):
        copies = [copy for copy in self.members.get(key, []) if self.archives[copy["archive"]]["vanilla"]]
        return copies[-1] if copies else None

    def read(self, provider):
        if provider["kind"] == "loose":
            return absolute(provider["path"]).read_bytes()
        return self.readers[provider["archive"]].read(provider["member"])

    def identity(self, provider):
        if provider["kind"] == "loose":
            stat = absolute(provider["path"]).stat()
            return f"loose|{provider['path']}|{stat.st_size}|{stat.st_mtime_ns}"
        archive = self.archives[provider["archive"]]
        stat = archive["path"].stat()
        return f"bsa|{archive['display']}|{stat.st_size}|{stat.st_mtime_ns}|{provider['member']}"

    def close(self):
        for reader in self.readers.values():
            reader.close()


class Assets:
    """Cached reads of NIF, skeleton and texture providers, keyed by provider identity and auditor code."""

    def __init__(self, flat, out):
        self.flat, self.path, self.work = flat, out / "cache.json", out / "work"
        cached = json.loads(self.path.read_text(encoding="utf-8")) if self.path.is_file() else {}
        self.entries = cached.get("entries", {}) if cached.get("code") == CODE else {}
        self.pending, self.reads = {}, Counter()

    def mesh(self, provider):
        """Envelope facts for one NIF provider; an entry the PyNifly cross-check has not finished is read again."""
        identity = self.flat.identity(provider)
        facts = self.entries.get(identity)
        if facts is None or "pynifly" not in facts and not malformed(facts) and identity not in self.pending:
            data = self.flat.read(provider)
            facts = self.entries[identity] = dict(sha256=digest(data), size=len(data), **mesh_facts(data))
            self.reads["nif"] += 1
            if not malformed(facts):
                path = self.work / (facts["sha256"] + ".nif")
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
                self.pending[identity] = path
        return facts

    def texture(self, key, provider):
        identity = self.flat.identity(provider)
        if identity not in self.entries:
            data = self.flat.read(provider)
            self.entries[identity] = dict(sha256=digest(data), size=len(data), findings=texture_facts(key, data))
            self.reads["texture"] += 1
        return self.entries[identity]

    def cross_check(self):
        """Read every pending NIF again with the pinned PyNifly DLL in a child process that may crash alone."""
        listing, output = self.work / "pynifly-list.json", self.work / "pynifly.jsonl"
        while self.pending:
            items = [dict(id=identity, path=str(path)) for identity, path in self.pending.items()]
            listing.write_text(json.dumps(items), encoding="utf-8")
            output.unlink(missing_ok=True)
            process = subprocess.run([sys.executable, __file__, "--pynifly-worker", str(listing), str(output)],
                                     cwd=ROOT, capture_output=True, text=True)
            rows = []
            for line in output.read_text(encoding="utf-8").splitlines() if output.is_file() else []:
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    break
            if process.returncode and len(rows) < len(items):
                rows.append(dict(id=items[len(rows)]["id"], ok=False,
                                 error=f"PyNifly worker exited {process.returncode}: {process.stderr.strip()[-400:]}"))
            elif len(rows) < len(items):
                raise RuntimeError("PyNifly worker stopped early without an error: " + process.stderr[-400:])
            for row in rows:
                self.pending.pop(row["id"]).unlink(missing_ok=True)
                facts = self.entries[row["id"]]
                facts["pynifly"] = {key: row[key] for key in ("ok", "error") if key in row}
                facts["shapes"] = row.get("shapes", [])
                facts["findings"] += reader_findings(facts, row)
        listing.unlink(missing_ok=True)
        output.unlink(missing_ok=True)

    def save(self):
        inventory.save(self.path, dict(code=CODE, entries=self.entries))


def reader_findings(facts, row):
    if not row["ok"]:
        return [finding("review", "pynifly-unreadable", error=row["error"])]
    found = []
    if set(row["bones"]) != set(facts["bones"]):
        found.append(finding("review", "reader-disagreement", field="skin bones",
                             envelope_only=sorted(set(facts["bones"]) - set(row["bones"])),
                             pynifly_only=sorted(set(row["bones"]) - set(facts["bones"]))))
    if set(facts["nodes"]) - set(row["nodes"]):
        found.append(finding("review", "reader-disagreement", field="node names", envelope_only=sorted(set(facts["nodes"]) - set(row["nodes"]))))
    paths = {texture_key(item["path"])[0] for item in facts["textures"]}
    unseen = sorted({value for value in row["diffuse"] if value and texture_key(value)[0] not in paths})
    if unseen:
        found.append(finding("review", "reader-disagreement", field="diffuse textures", pynifly_only=unseen))
    return found


def pynifly_worker(listing, output):
    reader = Geometry(SimpleNamespace(), AUDIT / "work", reader_dir=PYNIFLY).reader
    with open(output, "a", encoding="utf-8") as stream:
        for item in json.loads(Path(listing).read_text(encoding="utf-8")):
            try:
                with reader(item["path"]) as mesh:
                    bones, diffuse, shapes, nodes = set(), [], [], mesh.nodes
                    for shape in mesh.shapes:
                        bones.update(mesh.node_ids[index].name if index in mesh.node_ids else name
                                     for index, name in zip(shape.bone_ids, shape.bone_names))
                        shapes.append(dict(name=shape.name, shader=shape.properties.shaderPropertyID))
                        try:
                            diffuse.append(dict(shape.textures).get("Diffuse") or "")
                        except Exception:
                            diffuse.append("")
                    row = dict(id=item["id"], ok=True, nodes=sorted(nodes), bones=sorted(bones), diffuse=diffuse, shapes=shapes)
            except Exception as error:
                row = dict(id=item["id"], ok=False, error=f"{type(error).__name__}: {error}")
            stream.write(json.dumps(row) + "\n")
            stream.flush()


def release_assets(path, fingerprint):
    """asset_checks from the inventory the coverage plan was built from: what MO2 resolved at inventory time."""
    start_marker, end_marker = b'\n  "asset_checks": ', b'\n  "vmad_records": '
    with path.open("rb") as stream:
        stream.seek(-400, os.SEEK_END)
        if f'"fingerprint": "{fingerprint}"'.encode() not in stream.read():
            raise RuntimeError(f"{path} is not the coverage plan's source inventory {fingerprint}")
        stream.seek(0)
        offset, carry, start, end = 0, b"", None, None
        while end is None:
            chunk = stream.read(1 << 26)
            if not chunk:
                raise RuntimeError("asset_checks section not found in " + str(path))
            window = carry + chunk
            base = offset - len(carry)
            if start is None and (found := window.find(start_marker)) >= 0:
                start = base + found + len(start_marker)
            if start is not None and (found := window.find(end_marker, max(0, start - base))) >= 0:
                end = base + found
            offset += len(chunk)
            carry = window[-len(end_marker):]
        stream.seek(start)
        return json.loads(stream.read(end - start).rstrip().removesuffix(b","))


class Auditor:
    """Judges body loads from the pinned records against the flat lane's resolved, cached assets."""

    def __init__(self, records, flat, assets, release):
        self.records, self.flat, self.assets, self.release = records, flat, assets, release
        self.checked, self.skeleton_pairs = {}, defaultdict(set)

    def resolution(self, key):
        """Provider of one Data key, with its read and the lane-versus-release distinction for missing files."""
        if key in self.checked:
            return self.checked[key]
        resolved = self.flat.resolve(key)
        released = self.release.get(key)
        row = dict(key=key, status=resolved["status"], provider=resolved["provider"],
                   release_provider=released.get("provider") if released else None, findings=[])
        for name in ("overridden", "uncertain", "unmounted"):
            if resolved.get(name):
                row[name] = resolved[name]
        if resolved["status"] == "ambiguous":
            row["findings"].append(finding("review", "ambiguous-provider", asset=key, candidates=resolved["uncertain"]))
        elif resolved["status"] == "missing" and released and released.get("exists"):
            row["findings"].append(finding("review", "flat-lane-lacks-release-asset", asset=key, release_provider=released["provider"]))
        elif resolved["status"] == "missing":
            row["findings"].append(finding("fail", "missing-asset", asset=key))
        if resolved["provider"]:
            if key.endswith(".nif"):
                facts = self.assets.mesh(resolved["provider"])
                row.update(sha256=facts["sha256"], size=facts["size"], facts=facts)
            else:
                facts = self.assets.texture(key, resolved["provider"])
                row.update(sha256=facts["sha256"], size=facts["size"])
                row["findings"] += [dict(item, asset=key) for item in facts["findings"]]
        self.checked[key] = row
        return row

    def nif_findings(self, key):
        row = self.resolution(key)
        facts = row.get("facts")
        return row["findings"] + ([dict(item, asset=key) for item in facts["findings"]] if facts else [])

    def vanilla_mesh(self, key):
        provider = self.flat.vanilla(key)
        return self.assets.mesh(provider) if provider else None

    def texture_findings(self, model):
        """Each texture a model NIF references, judged by whether its shader samples that slot."""
        facts = self.resolution(model).get("facts")
        if not facts:
            return []
        vanilla = self.vanilla_mesh(model)
        precedent = {(item["slot"], item["path"]) for item in vanilla["textures"]} if vanilla else set()
        found = []
        for item in facts["textures"]:
            key, absolute_path = texture_key(item["path"])
            detail = dict(model=model, block=item["block"], shader=item["shader"], slot=item["slot"], use=item["use"], reference=item["path"])
            problems = [finding("fail", "missing-texture", asset=key)] if key is None else self.resolution(key)["findings"]
            if absolute_path and key is not None and self.resolution(key)["status"] == "found":
                problems = problems + [finding("review", "absolute-texture-path", asset=key)]
            for problem in problems:
                severity = problem["severity"]
                if problem["code"] in ("missing-asset", "missing-texture", "malformed-texture"):
                    severity = SEVERITY_BY_USE[item["use"]]
                    problem = dict(problem, code="malformed-texture" if problem["code"] == "malformed-texture" else "missing-texture")
                elif item["use"] == "unused":
                    severity = "note"
                if severity != "note" and (item["slot"], item["path"]) in precedent:
                    found.append(dict(problem, **detail, severity="note", vanilla_precedent=True))
                else:
                    found.append(dict(problem, **detail, severity=severity))
        return found

    def record_texture_findings(self, txst, context):
        textures = self.records.texture_set(txst)
        if textures is None:
            return [finding("note", "unresolved-texture-set", record=txst, detail="Not a TXST record; it cannot replace NIF textures", **context)]
        found = []
        for slot, path in textures:
            use = "used" if slot in (0, 1) else "uncertain"
            for problem in self.resolution(path)["findings"]:
                severity = SEVERITY_BY_USE[use] if problem["code"] in ("missing-asset", "malformed-texture") else problem["severity"]
                code = "missing-texture" if problem["code"] == "missing-asset" else problem["code"]
                found.append(dict(problem, code=code, severity=severity, texture_set=txst, slot=slot, **context))
        return found

    def bone_findings(self, model, skeleton):
        mesh, frame = self.resolution(model).get("facts"), self.resolution(skeleton).get("facts")
        if not mesh or not frame or malformed(mesh) or malformed(frame) or not mesh["bones"]:
            return []
        absent = set(mesh["bones"]) - set(frame["nodes"])
        if not absent:
            return []
        tolerated = self.precedent_bones(skeleton)
        precedent = absent <= tolerated
        return [finding("note" if precedent else "fail", "absent-skin-bone", model=model, skeleton=skeleton,
                        bones=sorted(absent), vanilla_precedent=precedent)]

    def precedent_bones(self, skeleton):
        """Skin bones that base-game NIFs paired with this skeleton path already lack in the base-game skeleton."""
        frame = self.vanilla_mesh(skeleton)
        if not frame:
            return set()
        absent = set()
        for model in self.skeleton_pairs[skeleton]:
            mesh = self.vanilla_mesh(model)
            if mesh:
                absent |= set(mesh["bones"]) - set(frame["nodes"])
        return absent

    def models(self, arma, sex):
        """Model files one rendered ARMA loads for a sex, female falling back to the male model."""
        side = self.records.arma(arma)[sex]
        path = side["model"]
        fallback = sex == "female" and not path
        if fallback:
            side = dict(side, model=self.records.arma(arma)["male"]["model"])
            path = side["model"]
        if not path:
            return [], side
        stem = path.removesuffix(".nif")
        variants = [stem[:-2] + "_0.nif", stem[:-2] + "_1.nif"] if side["weight"] and stem.endswith(("_0", "_1")) else [path]
        return [dict(arma=arma, model=variant, female_uses_male_model=fallback) for variant in variants], side

    def plan_load(self, race, sex, skin):
        info = self.records.race(race)
        worlds = self.records.worlds(race, skin) if skin in self.records.table else {}
        for rendered in worlds:
            for arma in rendered:
                for entry in self.models(arma, sex)[0]:
                    if info["skeletons"].get(sex):
                        self.skeleton_pairs[info["skeletons"][sex]].add(entry["model"])
        return worlds

    def load(self, race, sex, skin, worlds):
        info = self.records.race(race)
        skeleton = info["skeletons"].get(sex)
        result = dict(race=race, race_edid=info["edid"], armor_race=info["armor_race"], sex=sex, skin=skin,
                      skin_edid=self.records.table[skin]["edid"] if skin in self.records.table else None, skeleton=skeleton)
        common = [] if skeleton else [finding("review", "no-skeleton-for-sex", race=race, sex=sex)]
        if skeleton:
            common += [dict(item, role="skeleton") for item in self.nif_findings(skeleton)]
        if skin is None:
            return dict(result, worlds=[], status=status(common + [finding("review", "no-skin")]),
                        findings=common + [finding("review", "no-skin", detail="No skin ARMO on the NPC or race; the body is not an ARMA model")])
        if skin not in self.records.table:
            return dict(result, worlds=[], status="fail", findings=common + [finding("fail", "missing-record", record=skin)])
        evaluated = []
        for rendered, rules in worlds.items():
            found, entries = list(common), []
            missing = [arma for arma in self.records.table[skin].get("armature", []) if arma not in self.records.raw]
            found += [finding("fail", "missing-record", record=arma) for arma in missing]
            if not rendered:
                found.append(finding("fail", "no-matching-arma", race=race, armor_race=info["armor_race"]))
            for arma in rendered:
                models, side = self.models(arma, sex)
                if not models:
                    found.append(finding("note", "arma-without-model", arma=arma))
                for entry in models:
                    entries.append(entry)
                    found += self.nif_findings(entry["model"])
                    replaced = self.replaced_blocks(entry["model"], side)
                    for item in self.texture_findings(entry["model"]):
                        if item["block"] in replaced and item["code"] in TEXTURE_CODES and item["severity"] == "fail":
                            item = dict(item, severity="review", context=replaced[item["block"]])
                        found.append(item)
                    if skeleton:
                        found += self.bone_findings(entry["model"], skeleton)
                context = dict(arma=arma, sex=sex)
                for txst in [side["skin_texture"], *(item["texture_set"] for item in side["alternates"])]:
                    if txst:
                        found += self.record_texture_findings(txst, context)
            if rendered and not entries:
                found.append(finding("fail", "no-rendered-body-model", armas=list(rendered)))
            evaluated.append(dict(rules=rules, armas=list(rendered), models=entries, status=status(found),
                                  findings=[item for item in found if item["severity"] != "pass"]))
        verdict = combine(world["status"] for world in evaluated)
        findings = []
        if len({world["status"] for world in evaluated}) > 1:
            findings.append(finding("review", "engine-reading-dependent",
                                    readings=[dict(rules=world["rules"], armas=world["armas"], status=world["status"]) for world in evaluated]))
        return dict(result, worlds=evaluated, status=verdict, findings=findings)

    def replaced_blocks(self, model, side):
        """Shader blocks of a model whose NIF textures an ARMA texture override may replace, with the reason."""
        facts = self.resolution(model).get("facts")
        if not facts:
            return {}
        replaced = {}
        for position, shape in enumerate(facts.get("shapes", [])):
            for item in side["alternates"]:
                if self.records.texture_set(item["texture_set"]) and (shape["name"] == item["name"] or position == item["index"]):
                    replaced[shape["shader"]] = f"Alternate texture set {item['texture_set']} targets 3D {item['name']!r} index {item['index']}"
        if side["skin_texture"] and self.records.texture_set(side["skin_texture"]):
            for texture in facts["textures"]:
                if texture["shader"] == "lighting:5":
                    replaced.setdefault(texture["block"], f"Skin texture {side['skin_texture']} may replace skin-tint shader textures")
        return replaced


def profile_id(signature):
    return monster_cases.digest(signature)


def check_mapping(plan, records):
    """Recompute each base's races, skeletons and body signature from the pinned records; any drift stops the audit."""
    for case in plan["cases"]:
        signature = case["signature"]
        for base in case["members"]:
            races = sorted(set(inventory.inherit(base, "race", 1, records.table)))
            skeletons = sorted({path for race in races for path in records.table[race].get("skeletons", [])})
            body = monster_cases.body_signature(base, dict(races=signature["races"]), records.table)
            if (races, skeletons, body) != (signature["races"], signature["skeletons"], signature["body"]):
                raise RuntimeError(f"{base} no longer maps to case {case['id']} from the pinned records")
            sexed = sorted({path for race in races for path in records.race(race)["skeletons"].values()})
            if sexed != skeletons:
                raise RuntimeError(f"{base}: male/female skeleton decoding differs from the race skeleton list")


def audit(coverage=COVERAGE, out=AUDIT, lane=LANE, inventory_path=INVENTORY, pins=PINS, only=None):
    """Audit every body profile (or the `only` profile ids) and write results.json, live-cases.json and report.md under `out`."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    plan = json.loads(Path(coverage).read_text(encoding="utf-8"))
    approvals = json.loads(Path(pins).read_text(encoding="utf-8"))["plugins"] if Path(pins).is_file() else {}
    records = Records(plan, approvals)
    check_mapping(plan, records)
    release = release_assets(Path(inventory_path), plan["source_fingerprint"])
    groups = defaultdict(list)
    for case in plan["cases"]:
        groups[profile_id(case["signature"]["body"])].append(case)
    selected = sorted(only or groups)
    unknown = set(selected) - set(groups)
    if unknown:
        raise SystemExit("Unknown profile ids: " + ", ".join(sorted(unknown)))
    flat = FlatData(lane)
    assets = Assets(flat, out)
    auditor = Auditor(records, flat, assets, release)
    try:
        planned, models, skeletons = {}, set(), set()
        for key, members in groups.items():
            loads = defaultdict(set)
            for case in members:
                for base in case["members"]:
                    for load in records.loads(base):
                        loads[load].add(base)
            planned[key] = {load: (bases, auditor.plan_load(*load)) for load, bases in loads.items()}
        for key in selected:
            for case in groups[key]:
                models.update(case["signature"]["body"]["models"])
                skeletons.update(case["signature"]["skeletons"])
            models.update(entry["model"] for (_, sex, _), (_, worlds) in planned[key].items()
                          for rendered in worlds for arma in rendered for entry in auditor.models(arma, sex)[0])
        for key in sorted(models | skeletons):
            auditor.resolution(key)
            auditor.vanilla_mesh(key)
        for key in sorted({model for skeleton in skeletons for model in auditor.skeleton_pairs[skeleton]}):
            auditor.vanilla_mesh(key)
        assets.cross_check()
        profiles = [evaluate_profile(auditor, key, groups[key], planned[key]) for key in selected]
        if assets.pending:
            raise RuntimeError("NIFs read after the PyNifly cross-check: " + ", ".join(sorted(assets.pending)))
    finally:
        assets.save()
        flat.close()
    return write_outputs(plan, out, coverage, flat, assets, auditor, profiles, records.accepted_deltas)


def evaluate_profile(auditor, key, members, loads):
    signature = members[0]["signature"]["body"]
    evaluated = []
    for (race, sex, skin), (bases, worlds) in sorted(loads.items(), key=lambda item: (item[0][0], item[0][1], item[0][2] or "")):
        evaluated.append(dict(auditor.load(race, sex, skin, worlds), bases=sorted(bases)))
    rendered = {entry["model"] for load in evaluated for world in load["worlds"] for entry in world["models"]}
    unused = []
    for model in signature["models"]:
        if model not in rendered:
            notes = auditor.nif_findings(model) + auditor.texture_findings(model)
            unused.append(dict(model=model, findings=[dict(item, severity="note", unused_status=item["severity"]) for item in notes]))
    verdict = status([dict(severity=load["status"]) for load in evaluated])
    return dict(id=key, status=verdict, signature=signature, cases=[case["id"] for case in members],
                representatives=[case["representative"] for case in members],
                bases=sorted({base for case in members for base in case["members"]}),
                races=sorted({race for case in members for race in case["signature"]["races"]}),
                skeletons=sorted({path for case in members for path in case["signature"]["skeletons"]}),
                loads=evaluated, rendered_models=sorted(rendered), unused_models=unused,
                models_outside_signature=sorted(rendered - set(signature["models"])))


def profile_findings(profile):
    for load in profile["loads"]:
        for item in load["findings"]:
            yield load, item
        for world in load["worlds"]:
            for item in world["findings"]:
                yield load, item


def live_case(profile, members):
    """The representative and context for one profile the offline audit cannot judge."""
    reviewed = [load for load in profile["loads"] if load["status"] == "review"]
    hit = {base for load in reviewed for base in load["bases"]}
    chosen = next((case for case in members if case["representative"] in hit), None)
    representative = chosen["representative"] if chosen else min(hit)
    case_id = next(case["id"] for case in members if representative in case["members"])
    reasons = {}
    for load, item in profile_findings(profile):
        if load["status"] == "review" and item["severity"] == "review":
            reasons.setdefault(json.dumps(item, sort_keys=True), item)
    return dict(profile_id=profile["id"], representative=representative, case_id=case_id,
                representative_load=next(dict(race=load["race"], sex=load["sex"], skin=load["skin"], skeleton=load["skeleton"])
                                         for load in reviewed if representative in load["bases"]),
                members=profile["bases"], cases=profile["cases"], races=profile["races"], reasons=list(reasons.values()),
                models=sorted({entry["model"] for load in reviewed for world in load["worlds"] for entry in world["models"]}) or profile["signature"]["models"],
                skeletons=sorted({load["skeleton"] for load in reviewed if load["skeleton"]}))


def write_outputs(plan, out, coverage, flat, assets, auditor, profiles, accepted_deltas):
    counts = Counter(profile["status"] for profile in profiles)
    by_id = defaultdict(list)
    for case in plan["cases"]:
        by_id[profile_id(case["signature"]["body"])].append(case)
    live = [live_case(profile, by_id[profile["id"]]) for profile in profiles if profile["status"] == "review"]
    reviews, failures = defaultdict(set), defaultdict(set)
    for profile in profiles:
        for load, item in profile_findings(profile):
            target = reviews if item["severity"] == "review" else failures if item["severity"] == "fail" else None
            if target is not None:
                target[item["code"]].add(profile["id"])
    seconds = plan["estimate"]["baseline_seconds_per_case"]
    estimate = dict(kind="Inferred from the coverage plan's measured control seconds per case; excludes casts, crashes and launches",
                    extra_live_cases=len(live), seconds_per_case=seconds, hours=len(live) * seconds / 3600)
    source = dict(coverage=relative(coverage), coverage_fingerprint=plan["fingerprint"], source_fingerprint=plan["source_fingerprint"],
                  plugins_verified=len(plan["input_snapshots"]), additional_sources_verified=len(plan["additional_source_pins"]),
                  accepted_input_deltas=accepted_deltas, auditor_sha256=CODE)
    assets_out = {key: asset_row(row) for key, row in sorted(auditor.checked.items())}
    results = dict(schema=1, source=source, policy=POLICY, environment=flat.describe(),
                   readers=dict(envelope="monster_body_audit.envelope blocks with tools/fix/monsters/nif.py texture sets",
                                cross_check="Pinned PyNifly " + PYNIFLY.relative_to(ROOT).as_posix() + " via tools/audit/tree_geometry.Geometry"),
                   counts=dict(profiles=len(profiles), **{name: counts.get(name, 0) for name in ("pass", "fail", "review")}, live_cases=len(live)),
                   review_codes={code: sorted(ids) for code, ids in sorted(reviews.items())},
                   failure_codes={code: sorted(ids) for code, ids in sorted(failures.items())},
                   profiles=profiles, assets=assets_out)
    live_cases = dict(schema=1, source=source, policy=POLICY["live_cases"], estimate=estimate, cases=live)
    inventory.save(out / "results.json", results)
    inventory.save(out / "live-cases.json", live_cases)
    (out / "report.md").write_text(render(results, live_cases, assets), encoding="utf-8")
    return results, live_cases


def asset_row(row):
    """One checked Data key: resolution, provider, hash and, for NIFs, the parsed facts and their findings."""
    result = {name: value for name, value in row.items() if name != "facts"}
    facts = row.get("facts")
    if facts:
        result.update(nodes=len(facts["nodes"]), bones=facts["bones"], textures=facts["textures"],
                      parse_findings=facts["findings"], pynifly=facts.get("pynifly"))
    return result


def render(results, live_cases, assets):
    counts = results["counts"]
    lines = ["# Monster body audit", "",
             f"Profiles: {counts['profiles']}. Pass: {counts['pass']}. Fail: {counts['fail']}. Review: {counts['review']}. "
             f"Extra live cases: {counts['live_cases']}.", "",
             f"Inputs: `{results['source']['coverage']}` fingerprint `{results['source']['coverage_fingerprint']}`; "
             f"{results['source']['plugins_verified']} plugin snapshots and {results['source']['additional_sources_verified']} additional sources hash-verified.",
             f"Reads this run: {dict(assets.reads)}. Cached provider entries: {len(assets.entries)}.", "",
             f"Estimate: {live_cases['estimate']['hours']:.2f} live hours ({live_cases['estimate']['kind']}).", "",
             "## Rules", ""] + [f"- {name}: {value}" for name, value in results["policy"].items()] + [
             "", "## Failure codes", "", "| Code | Profiles |", "|---|---|"]
    lines += [f"| {code} | {len(ids)} |" for code, ids in results["failure_codes"].items()]
    lines += ["", "## Review codes", "", "| Code | Profiles |", "|---|---|"]
    lines += [f"| {code} | {len(ids)} |" for code, ids in results["review_codes"].items()]
    lines += ["", "## Extra live cases", "", "| Profile | Representative | Reasons | Models |", "|---|---|---|---|"]
    for case in live_cases["cases"]:
        reasons = sorted({item["code"] + ":" + str(item.get("asset") or item.get("model") or "") for item in case["reasons"]})
        lines.append(f"| {case['profile_id'][:12]} | {case['representative']} | {'; '.join(reasons)} | {', '.join(case['models'])} |")
    lines += ["", "Per-profile loads, readings, findings and asset providers are in [results.json](results.json).", ""]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--coverage", type=Path, default=COVERAGE)
    parser.add_argument("--out", type=Path, default=AUDIT)
    parser.add_argument("--lane", type=Path, default=LANE)
    parser.add_argument("--inventory", type=Path, default=INVENTORY)
    parser.add_argument("--pins", type=Path, default=PINS)
    parser.add_argument("--profile", action="append", help="Audit only this profile id (repeatable)")
    parser.add_argument("--pynifly-worker", nargs=2, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.pynifly_worker:
        pynifly_worker(*args.pynifly_worker)
        return
    results, live_cases = audit(args.coverage.resolve(), args.out.resolve(), args.lane.resolve(), args.inventory.resolve(),
                                args.pins.resolve(), args.profile)
    print(json.dumps(dict(counts=results["counts"], estimate=live_cases["estimate"], out=relative(args.out))), flush=True)


if __name__ == "__main__":
    main()
