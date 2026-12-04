"""Triage Classic's DynDOLOD message log and repair the easy, safe findings from immutable originals.

Usage: python tools/fix/dyndolod_messages.py [--apply]
Without --apply, triage every message, stage and verify every repair under .scratch/dyndolod-messages,
and write the reports without changing the lane. --apply also installs the verified files into the
lane, and refuses while that lane's MO2 or Skyrim runs.
"""
from __future__ import annotations

import argparse
import base64
import html
import json
import re
import shutil
import struct
import subprocess
import sys
import zipfile
import zlib
from pathlib import Path

import xxhash

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "reconstruct"))
from paths import ROOT, WABBAJACK, instance_processes
from esp_edit import Group, Plugin
from wjlib import BsaReader, wj_hash_file

PROFILE = "1. Elder Souls"
VANILLA = ("Skyrim.esm", "Update.esm", "Dawnguard.esm", "HearthFires.esm", "Dragonborn.esm")
LOD_OUTPUTS = {"dyndolod.esm", "dyndolod.esp", "occlusion.esp"}
TOOL = Path(__file__).parent / "DynDOLODMessages"
PAGE = "https://dyndolod.info/Messages/"

# One row per DynDOLOD message type: summary title, dyndolod.info page (None: an xEdit check without a
# page), default severity, and the page's own words for that severity.
GROUPS = {
    "deleted_reference": ("Deleted reference", "Deleted-Reference", "CTD risk",
                          "Deleted references can cause CTD if they are referenced by other records or otherwise used indirectly."),
    "fnf_mesh": ("File not found meshes", "File-Not-Found-Meshes", "CTD risk",
                 "In the worst case scenario missing meshes cause CTD. Typically missing meshes cause red triangles"),
    "fnf_script": ("File not found scripts", "File-Not-Found-Scripts", "negligible",
                   "The plugin/mod missing the script is most likely not going to work as intended."),
    "fnf_texture": ("File not found textures", "File-Not-Found-Textures", "visual",
                    "In the worst case scenario missing textures cause CTD. In the best case the game defaults to the typical purple default texture"),
    "invalid_script": ("Invalid script", "Invalid-Script", "negligible",
                       "the script is not working when used in the game. Whatever the script is supposed to do is not going to happen."),
    "property_not_found": ("Property not found in scripts", "Property-Not-Found-In-Scripts", "negligible",
                           "Missing properties are also reported in the papyrus logs as \"X does not have a property named Y, property skipped.\""),
    "wrong_cell": ("Reference attached to wrong cell", "Reference-Attached-to-Wrong-Cell", "visual",
                   "This causes issue with the reference loading or unloading at the wrong distances"),
    "root_block": ("Root block", "Root-Block", "visual",
                   "A NiNode root node block might cause the model to be invisible in the game."),
    "unresolved_formid": ("Unresolved FormID", "Unresolved-Form-ID", "negligible",
                          "In case the unresolved form ID is for a VMAD script property and the intended record can not be determined or the property has been removed from the script, remove the property"),
    "duplicate_reference": ("Duplicate reference ignored for LOD", "Duplicate-Reference", "negligible",
                            "Showing the same model twice with exactly the same properties is just wasting resources"),
    "wild_edit_cell": ("Potentially wild edit cell", "Potentially-Wild-Edit-Cell", "negligible",
                       "By themselves a wild cell edit is harmless, unless the coordinates are way outside the usual playable area"),
    "navmesh_triangle": ("Navmesh triangle not found (door)", None, "negligible",
                         "xEdit check: the load door's navmesh link names a triangle the winning navmesh lacks; it affects AI pathing at that door only"),
    "target_not_persistent": ("Target is not persistent", None, "negligible",
                              "xEdit check: another record links to this temporary reference, which only resolves while its cell is loaded"),
    "large_refs_non_master": ("Large references found in non master plugin", "Large-References-Found-In-Non-Master-Plugin", "negligible",
                              "Large reference data defined in non master flagged plugins (ESM) is not used by the game."),
    "filename_convention": ("Filename does not adhere to file naming conventions", "Filename-Does-Not-Adhere-To-File-Naming-Conventions", "negligible",
                            "It can mean the mod author does not care about standard naming conventions"),
    "lod_model_folder": ("LOD model not in 'LOD' folder", "LOD-Model-Not-In-LOD-Folder", "negligible",
                         "LOD models that do not follow standard file and paths naming conventions ... may not be automatically detected"),
    "light_radius": ("Light radius less than minimum (hint)", None, "visual",
                     "xEdit hint: a light radius below 20 (here negative) lights almost nothing"),
    "invalid_base_signature": ("Invalid base record signature", None, "negligible",
                               "xEdit check: a placed reference whose base is a spell, which the game cannot place"),
    "zero_bounds_large_ref": ("Base record used by large references has 0 object bounds", "Large-Reference-Bugs", "visual",
                              "The listed records trigger large reference bugs that cause texture flickering between full models and LOD models."),
}

PLUG = r"(?P<plugin>[^\[\]<>]+?\.es[mpl])"
REC = r"(?:(?P<edid>\S+) )?(?:\"[^\"]*\" )?\[(?P<type>[A-Z]{4}):(?P<fid>[0-9A-F]{8})\]"
PATTERNS = {
    "deleted_reference": rf"^Error: Deleted reference {PLUG} \[REFR:(?P<fid>[0-9A-F]{{8}})\]",
    "fnf_mesh": rf"^Warning: File not found (?P<asset>meshes\\.+?\.nif)\. Used by {PLUG} {REC}",
    "fnf_script": rf"^Error: File not found (?P<asset>scripts\\\S+\.pex) {PLUG} {REC}",
    "fnf_texture": rf"^Warning: File not found (?P<asset>textures\\.+?\.dds)\. Used by (?P<mesh>meshes\\.+?\.nif) {PLUG} {REC}",
    "invalid_script": r"^Error: Invalid script (?P<asset>scripts\\\S+\.pex)$",
    "property_not_found": rf"^Warning: Property not found (?P<prop>\w+) in (?P<asset>scripts\\\S+\.pex) {PLUG} {REC}",
    "wrong_cell": rf"^Warning: Reference attached to wrong cell\. Should be \[(?P<x>-?\d+),(?P<y>-?\d+)\] {PLUG} \[REFR:(?P<fid>[0-9A-F]{{8}})\] "
                  rf"\(Places (?P<base>.+?) \[(?P<basetype>[A-Z]{{4}}):[0-9A-F]{{8}}\] in .*?\[CELL:(?P<cellfid>[0-9A-F]{{8}})\] "
                  rf"\(in \S+ .*?\[WRLD:(?P<wrldfid>[0-9A-F]{{8}})\] at (?P<cx>-?\d+),(?P<cy>-?\d+)\)\)$",
    "root_block": rf"^Warning: Root block is NiNode in (?P<asset>meshes\\.+?\.nif) {PLUG} {REC}",
    "unresolved_formid": rf"^Error: Unresolved FormID \[(?P<target>[0-9A-F]{{8}})\] Error in {PLUG} {REC}",
    "duplicate_reference": rf"^Warning: Duplicate reference ignored for LOD\. {PLUG} \[REFR:(?P<fid>[0-9A-F]{{8}})\] .*? as (?P<other>[^\[\]]+?\.es[mpl]) \[REFR:(?P<otherfid>[0-9A-F]{{8}})\]",
    "wild_edit_cell": rf"^Warning: Potentially wild edit cell {PLUG} \[CELL:(?P<fid>[0-9A-F]{{8}})\] \(in \S+ .*? at (?P<cx>-?\d+),(?P<cy>-?\d+)\)$",
    "navmesh_triangle": rf"^Warning: <Warning: Navmesh triangle \[(?P<tri>\d+)\] not found in \"\[NAVM:(?P<navm>[0-9A-F]{{8}})\].*?\"> {PLUG} \[REFR:(?P<fid>[0-9A-F]{{8}})\]",
    "target_not_persistent": rf"^Warning: Target is not persistent {PLUG} (?:\S+ )?\[REFR:(?P<fid>[0-9A-F]{{8}})\]",
    "large_refs_non_master": rf"^Warning: Large references found in non master plugin {PLUG} \S+ .*\[WRLD:(?P<fid>[0-9A-F]{{8}})\]$",
    "filename_convention": rf"^Warning: Filename (?P<asset>textures\\.+?\.dds) does not adhere to file naming conventions\. Used by (?P<user>meshes\\.+?\.nif|.+?\[[A-Z]{{4}}:[0-9A-F]{{8}}\]) {PLUG} {REC}$",
    "lod_model_folder": rf"^Warning: LOD model not in 'LOD' folder: (?P<asset>meshes\\.+?\.nif) {PLUG} {REC}$",
    "light_radius": rf"^Warning: <Hint: Light Radius \[(?P<radius>-?[\d.]+)\] is less then minimum of 20> {PLUG} \[REFR:(?P<fid>[0-9A-F]{{8}})\]",
    "invalid_base_signature": rf"^Warning: Invalid base record signature (?P<sig>\w+) for {PLUG} \[REFR:(?P<fid>[0-9A-F]{{8}})\]",
    "zero_bounds_large_ref": rf"^Warning: Base record used by large references has 0 object bounds {PLUG} {REC}$",
}
COMPILED = {group: re.compile(pattern, re.I) for group, pattern in PATTERNS.items()}

# Typos repaired inside NIF texture sets: (mesh, wrong path, right path, evidence). Each right path is a
# file the same mod ships, and the mod's sibling meshes pair the same diffuse with it.
NIF_TEXTURE_TYPOS = [
    ("meshes\\dlc02\\landscape\\trees\\treepineforestdead04_red_ash_sa.nif",
     "textures\\landscape\\trees\\s3dtrees_bark1_n.dds", "textures\\landscape\\trees\\s3dtrees_bark11_n.dds",
     "diffuse is s3dtrees_bark11.dds; the mod's other three bark11 meshes pair it with s3dtrees_bark11_n.dds, which the mod ships"),
    ("meshes\\dlc02\\landscape\\trees\\treepineforestdead05_wintergreen_ash_sa.nif",
     "textures\\landscape\\trees\\s3dtrees_ash1_n.dds", "textures\\landscape\\trees\\s3dtrees_ash01_n.dds",
     "sibling treepineforestdead04_wintergreen_ash_sa.nif pairs the same volcanic_ash_01.dds diffuse with s3dtrees_ash01_n.dds, which the mod ships"),
]

# Skip reasons settled by evidence this script cannot rerun cheaply (archive listings and Nexus file lists,
# checked 2026-12-03). Keyed by group and asset.
ASSET_NOTES = {
    "scripts\\aaahousevendorscript.pex": "Zulfardin 2.2 (Nexus 33889) ships it in Zulfardin, the Wretched Hive.bsa. Run tools/fix/dyndolod_scripts.py to restore that member. This intentionally adds the working Tribute vendor that 1.5.3 never had.",
    "scripts\\ffibbarrierscript.pex": "Ice Blade of the Monarch 2.6 (Nexus 13972, the current release) never shipped it; its BSA has eight other ffib scripts. The script (doOnce, isOpen) is the barrier's whole function, so dropping the reference is not optional-script removal. Needs a new script.",
    "scripts\\cwhcm_setchangeonquestprog_03.pex": "OCW 1.6.1 (Nexus 20514, file 134566) ships a compiler log over a truncated PEX, but includes the original PSC. Run tools/fix/dyndolod_scripts.py to compile it with the Steam Creation Kit and Classic.flg.",
}


def wj_hash(data: bytes) -> str:
    return base64.b64encode(xxhash.xxh64(data).intdigest().to_bytes(8, "little")).decode()


def norm(name: str) -> str:
    return re.sub(r"\s+", " ", name).casefold()


# --- inputs -------------------------------------------------------------------------------------------

def parse_log(log: Path):
    text = log.read_text(encoding="utf-8", errors="replace")
    messages = []
    for line in re.findall(r"^\[[0-9:]+\] <((?:Error|Warning): .*)>$", text, re.M):
        group = next((g for g, rx in COMPILED.items() if rx.search(line)), None)
        if group is None:
            raise ValueError(f"Unclassified DynDOLOD message: {line}")
        row = {k: v for k, v in COMPILED[group].search(line).groupdict().items() if v is not None}
        messages.append({"group": group, "text": line, **row})
    table = re.findall(r"^\[00:00\] \t\d+\t\d+\t(FE [0-9A-F]{3}|[0-9A-F]{2})\t[^\t]*\t([0-9A-F]{8})\t[^\t]*\t(.+\.es[mpl])$", text, re.M | re.I)
    return messages, [(index.replace(" ", ""), crc, name.strip()) for index, crc, name in table]


def summary_lines(folder: Path) -> list[str]:
    lines = []
    for page in sorted(folder.glob("DynDOLOD_Summary_*.html")):
        for block in re.findall(r"<pre[^>]*>(.*?)</pre>", page.read_text(encoding="utf-8", errors="replace"), re.S):
            lines += [line.strip() for line in html.unescape(re.sub(r"<[^>]+>", "", block)).splitlines() if line.strip()]
    return lines


class Lane:
    """The release profile's winning files: loose by MO2 priority, then BSAs by plugin load order."""

    def __init__(self, lane: Path, state: Path):
        self.root, self.state = lane, state
        lines = (lane / "profiles" / PROFILE / "modlist.txt").read_text(encoding="utf-8-sig").splitlines()
        self.roots = [lane / "overwrite", *[lane / "mods" / l[1:] for l in lines if l.startswith("+")], lane / "Stock Game" / "Data"]
        active = [l.lstrip("*") for l in (lane / "profiles" / PROFILE / "plugins.txt").read_text(encoding="utf-8-sig").splitlines() if l.startswith("*")]
        self.plugins = [*VANILLA, *active]
        self.real = {norm(name): name for name in self.plugins}
        archives = sorted((lane / "Stock Game" / "Data").glob("Skyrim - *.bsa"))
        for name in self.plugins:
            stem = Path(name).stem.casefold()
            for root in self.roots:
                if root.is_dir():
                    archives += [p for p in root.glob("*.bsa") if p.stem.casefold() == stem or p.stem.casefold().startswith(stem + " - ")]
        self.bsas = list(dict.fromkeys(archives))  # ascending priority
        self.members = {}
        for archive in self.bsas:
            reader = BsaReader(archive)
            for member in reader.files:
                self.members.setdefault(member, []).append(archive)
            reader.close()

    def provider(self, rel: str) -> Path | None:
        return next((root / rel for root in self.roots if (root / rel).is_file()), None)

    def asset(self, rel: str):
        """(label, bytes) of the winning copy, or (None, None)."""
        rel = rel.casefold().replace("/", "\\")
        loose = self.provider(rel)
        if loose:
            return str(loose.relative_to(self.root)), self.original(loose).read_bytes()
        if rel in self.members:
            archive = self.members[rel][-1]
            reader = BsaReader(archive)
            try:
                return f"{archive.relative_to(self.root)} :: {rel}", reader.read(rel)
            finally:
                reader.close()
        return None, None

    def original(self, path: Path) -> Path:
        """The immutable pre-repair copy of a lane file once a run has kept one, else the lane file.
        Triage judges the unrepaired data, so a rerun after --apply plans the same repairs."""
        backup = self.state / "originals" / path.relative_to(self.root)
        return backup if backup.is_file() else path

    def mod_of(self, path: Path) -> str | None:
        rel = path.relative_to(self.root).parts
        return rel[1] if rel[0] == "mods" else rel[0]


class Original:
    """The 1.5.3 list's copies of each asset in enabled mods: loose directives and generated-BSA members
    carry their hashes; members of BSAs installed whole (and the 1.5.97 game BSAs) are read from the
    reconstructed instance, trusted only where the archive's bytes equal its directive."""

    def __init__(self, wabbajack: Path, instance: Path):
        with zipfile.ZipFile(wabbajack) as archive:
            directives = json.loads(archive.read("modlist"))["Directives"]
        backup = (ROOT / ".scratch" / "reconstruct" / "profile_backup" / "modlist.txt").read_text(encoding="utf-8-sig").splitlines()
        self.enabled = [l[1:] for l in backup if l.startswith("+")]
        enabled = {m.casefold() for m in self.enabled}
        self.by_to = {d["To"].casefold(): d for d in directives if d.get("To")}
        bsa_of = {d["TempID"]: d["To"] for d in directives if d["$type"].startswith("CreateBSA")}
        self.copies = {}  # asset path -> [(label, hash or None, archive or None)]
        for d in directives:
            to = d.get("To", "")
            if to.startswith("TEMP_BSA_FILES\\"):
                _, temp, member = to.split("\\", 2)
                if bsa_of[temp].split("\\")[1].casefold() in enabled:
                    self.copies.setdefault(member.casefold(), []).append((f"{bsa_of[temp]} :: {member}", d["Hash"], None))
            elif to.casefold().startswith("mods\\") and to.count("\\") >= 2 and to.split("\\")[1].casefold() in enabled:
                self.copies.setdefault(to.split("\\", 2)[2].casefold(), []).append((to, d.get("Hash"), None))
        archives = sorted((instance / "Stock Game" / "Data").glob("*.bsa"))
        for mod in self.enabled:
            for archive in (instance / "mods" / mod).glob("*.bsa"):
                d = self.by_to.get(str(archive.relative_to(instance)).casefold())
                if d and d["$type"].startswith("FromArchive") and d["Hash"] == wj_hash_file(archive):
                    archives.append(archive)
        for archive in archives:
            reader = BsaReader(archive)
            for member in reader.files:
                self.copies.setdefault(member, []).append((f"{archive.relative_to(instance)} :: {member}", None, archive))
            reader.close()

    def identity(self, rel: str, data: bytes | None) -> tuple[str, bool]:
        """Describe a Classic asset against 1.5.3; the flag is True when its presence and bytes are unchanged."""
        copies = self.copies.get(rel.casefold(), [])
        if data is None:
            return ("absent from Classic and from 1.5.3", True) if not copies else (f"absent from Classic; 1.5.3 had `{copies[0][0]}`", False)
        digest = wj_hash(data)
        for label, value, archive in copies:
            if value is None and archive is not None:
                reader = BsaReader(archive)
                value = wj_hash(reader.read(rel.casefold()))
                reader.close()
            if value == digest:
                return f"bytes equal 1.5.3 `{label}`", True
        return (f"differs from 1.5.3 `{copies[0][0]}`", False) if copies else ("absent from 1.5.3", False)

    def plugin(self, name: str):
        for mod in self.enabled:
            d = self.by_to.get(f"mods\\{mod}\\{name}".casefold())
            if d:
                return d["To"], d["Hash"]
        return None, None


# --- plugin structure ---------------------------------------------------------------------------------

def walk(data: bytes):
    """Yield (type, flags, file FormID, offset) for every record, descending into every group."""
    i = 0
    while i < len(data):
        tag, size = data[i:i + 4], struct.unpack_from("<I", data, i + 4)[0]
        if tag == b"GRUP":
            i += 24
            continue
        flags, fid = struct.unpack_from("<II", data, i + 8)
        yield tag.decode(), flags, fid, i
        i += 24 + size


def raw_records(path: Path) -> dict:
    """{(type, file FormID): (flags without compression, header bytes 16-24, decompressed body)}."""
    data, out = path.read_bytes(), {}
    for tag, flags, fid, i in walk(data):
        body = data[i + 24:i + 24 + struct.unpack_from("<I", data, i + 4)[0]]
        out[(tag, fid)] = (flags & ~0x40000, data[i + 16:i + 24], zlib.decompress(body[4:]) if flags & 0x40000 else body)
    return out


def masters_of(path: Path) -> list[str]:
    data = path.read_bytes()[:1 << 16]
    size = struct.unpack_from("<I", data, 4)[0]
    body, out, i = data[24:24 + size], [], 0
    while i + 6 <= len(body):
        tag, n = body[i:i + 4], struct.unpack_from("<H", body, i + 4)[0]
        if tag == b"MAST":
            out.append(body[i + 6:i + 6 + n].rstrip(b"\0").decode("cp1252"))
        i += 6 + n
    return out


def record_hits(paths: list[Path], keys: set[tuple[str, int]]) -> dict:
    """Which plugins (in the given order) contain a record for each (owner, local ID)."""
    hits = {key: [] for key in keys}
    for path in paths:
        masters = [m.casefold() for m in masters_of(path)]
        for _, _, fid, _ in walk(path.read_bytes()):
            index = fid >> 24
            key = (masters[index] if index < len(masters) else path.name.casefold(), fid & 0xFFFFFF)
            if key in hits:
                hits[key].append(path.name)
    return hits


def references_to(paths: list[Path], owner: str, local: int) -> list[str]:
    """Plugins whose records (other than the record itself) contain the FormID bytes of owner:local."""
    found = []
    for path in paths:
        masters = [m.casefold() for m in masters_of(path)]
        if owner.casefold() not in masters and path.name.casefold() != owner.casefold():
            continue
        index = masters.index(owner.casefold()) if owner.casefold() in masters else len(masters)
        needle = struct.pack("<I", (index << 24) | local)
        if any(needle in body for (_, fid), (_, _, body) in raw_records(path).items() if fid != (index << 24) | local):
            found.append(path.name)
    return found


def vmad_without(data: bytes, script: str, prop: str) -> bytes:
    """Drop one property from one script of a VMAD subrecord; bytes outside that property are kept."""
    version, _, count = struct.unpack_from("<hhH", data, 0)
    i, out = 6, [data[:6]]

    def text_end(j):
        return j + 2 + struct.unpack_from("<H", data, j)[0]

    def value_end(j, kind):
        fixed = {1: 8, 3: 4, 4: 4, 5: 1}
        if kind in fixed:
            return j + fixed[kind]
        if kind == 2:
            return text_end(j)
        n = struct.unpack_from("<I", data, j)[0]
        j += 4
        if kind == 12:
            for _ in range(n):
                j = text_end(j)
            return j
        return j + n * {11: 8, 13: 4, 14: 4, 15: 1}[kind]

    removed = 0
    for _ in range(count):
        start = i
        name = data[i + 2:text_end(i)].decode("cp1252")
        i = text_end(i) + (1 if version >= 4 else 0)
        props_at, kept, n = i, [], struct.unpack_from("<H", data, i)[0]
        i += 2
        for _ in range(n):
            p_start, p_name = i, data[i + 2:text_end(i)].decode("cp1252")
            i = text_end(i)
            kind = data[i]
            i = value_end(i + (2 if version >= 4 else 1), kind)
            if name.casefold() == script.casefold() and p_name.casefold() == prop.casefold():
                removed += 1
            else:
                kept.append(data[p_start:i])
        out += [data[start:props_at], struct.pack("<H", len(kept)), *kept]
    if removed != 1:
        raise ValueError(f"{script}.{prop} occurs {removed} times")
    return b"".join(out) + data[i:]


def _groups(nodes):
    for node in nodes:
        if isinstance(node, Group):
            yield node
            yield from _groups(node.children)


def _records(nodes):
    for node in nodes:
        if isinstance(node, Group):
            yield from _records(node.children)
        else:
            yield node


def edit_plugin(source: Path, output: Path, edits: list[dict]) -> None:
    """Apply the plan with byte-level edits: untouched records and groups keep their original bytes."""
    plugin = Plugin(source)
    masters = [m.casefold() for m in plugin.masters]
    parents, records = {}, {}

    def index(nodes, parent):
        for node in nodes:
            parents[id(node)] = parent
            if isinstance(node, Group):
                index(node.children, node)
            elif node.fid in records:
                raise ValueError(f"{source.name}: duplicate record {node.fid:08X}")
            else:
                records[node.fid] = node

    def fid(key):
        local, owner = key.split(":")
        return ((masters.index(owner.casefold()) if owner.casefold() in masters else len(masters)) << 24) | int(local, 16)

    kind = lambda group: struct.unpack_from("<i", group.header, 12)[0]
    label = lambda group: struct.unpack_from("<I", group.header, 8)[0]

    def detach(node):
        """Remove a node and any cell child group it leaves empty; return the number of groups removed."""
        parent, pruned = parents[id(node)], 0
        parent.children.remove(node)
        while isinstance(parent, Group) and not parent.children and kind(parent) in (6, 8, 9):
            grand = parents[id(parent)]
            grand.children.remove(parent)
            parent, pruned = grand, pruned + 1
        return pruned

    def group(cell_fid, group_type, stamp, parent):
        made = Group(b"GRUP" + struct.pack("<IIi", 24, cell_fid, group_type) + stamp, [])
        parents[id(made)] = parent
        return made

    index(plugin.nodes, None)
    delta = 0
    for edit in edits:
        record = records[fid(edit["record"])]
        if edit["op"] == "removeProperty":
            record.set(b"VMAD", vmad_without(record.get(b"VMAD"), edit["script"], edit["property"]))
        elif edit["op"] == "removeEmptyDeleted":
            if not record.flags & 0x20 or record.subs:
                raise ValueError(f"{edit['record']} is not an empty deleted record")
            delta -= 1 + detach(record)
        elif edit["op"] == "moveToCell":
            source_group = parents[id(record)]
            if kind(source_group) != 9:
                raise ValueError(f"{edit['record']} is not in a temporary cell group")
            world = next(g for g in _groups(plugin.nodes) if kind(g) == 1 and label(g) == fid(edit["world"]))
            cells = [r for r in _records(world.children) if r.type == "CELL" and (c := r.get(b"XCLC")) is not None
                     and struct.unpack_from("<ii", c) == (edit["x"], edit["y"])]
            if len(cells) != 1:
                raise ValueError(f"{source.name} has {len(cells)} cells at {edit['x']},{edit['y']}")
            target = cells[0]
            siblings = parents[id(target)].children
            at = siblings.index(target)
            stamp = source_group.header[16:24]
            following = siblings[at + 1] if at + 1 < len(siblings) else None
            children = following if isinstance(following, Group) and kind(following) == 6 and label(following) == target.fid else None
            if children is None:
                children = group(target.fid, 6, stamp, parents[id(target)])
                siblings.insert(at + 1, children)
                delta += 1
            temporary = next((g for g in children.children if isinstance(g, Group) and kind(g) == 9), None)
            if temporary is None:
                temporary = group(target.fid, 9, stamp, children)
                children.children.append(temporary)
                delta += 1
            delta -= detach(record)
            temporary.children.append(record)
            parents[id(record)] = temporary
        else:
            raise ValueError(f"Unknown edit {edit['op']}")
    if delta:
        hedr = bytearray(plugin.header.get(b"HEDR"))
        struct.pack_into("<I", hedr, 4, struct.unpack_from("<I", hedr, 4)[0] + delta)
        plugin.header.set(b"HEDR", bytes(hedr))
    pending = output.with_name(output.name + ".partial")
    plugin.save(pending)
    pending.replace(output)


# --- NIF and PEX --------------------------------------------------------------------------------------

def nif_layout(data: bytes) -> dict:
    i = data.index(b"\n") + 1
    _, _, _, count = struct.unpack_from("<IBII", data, i)
    i += 13 + 4
    for _ in range(3):  # BS header strings: author, process script, export script (BS version 100)
        i += 1 + data[i]
    types = []
    count_types = struct.unpack_from("<H", data, i)[0]
    i += 2
    for _ in range(count_types):
        n = struct.unpack_from("<I", data, i)[0]
        types.append(data[i + 4:i + 4 + n].decode("latin1"))
        i += 4 + n
    index = struct.unpack_from(f"<{count}H", data, i)
    i += 2 * count
    sizes_at = i
    sizes = list(struct.unpack_from(f"<{count}I", data, i))
    i += 4 * count
    strings, _ = struct.unpack_from("<II", data, i)
    i += 8
    for _ in range(strings):
        i += 4 + struct.unpack_from("<I", data, i)[0]
    i += 4 + 4 * struct.unpack_from("<I", data, i)[0]
    blocks = []
    for b in range(count):
        blocks.append((types[index[b] & 0x7FFF], i, sizes[b]))
        i += sizes[b]
    return {"blocks": blocks, "sizes_at": sizes_at, "end": i}


def texture_sets(data: bytes) -> dict[int, list[str]]:
    out = {}
    for b, (kind, offset, _) in enumerate(nif_layout(data)["blocks"]):
        if kind == "BSShaderTextureSet":
            j, textures = offset + 4, []
            for _ in range(struct.unpack_from("<i", data, offset)[0]):
                n = struct.unpack_from("<I", data, j)[0]
                textures.append(data[j + 4:j + 4 + n].decode("latin1"))
                j += 4 + n
            out[b] = textures
    return out


def retexture(data: bytes, wrong: str, right: str) -> bytes:
    """Replace one texture path in every BSShaderTextureSet; rewrite only those blocks and their sizes."""
    layout = nif_layout(data)
    sizes = [size for _, _, size in layout["blocks"]]
    pieces, cursor = [], 0
    for b, textures in texture_sets(data).items():
        if not any(t.casefold() == wrong.casefold() for t in textures):
            continue
        _, offset, size = layout["blocks"][b]
        new = [right if t.casefold() == wrong.casefold() else t for t in textures]
        block = struct.pack("<i", len(new)) + b"".join(struct.pack("<I", len(t)) + t.encode("latin1") for t in new)
        pieces += [data[cursor:offset], block]
        cursor, sizes[b] = offset + size, len(block)
    if not pieces:
        raise ValueError(f"{wrong} not found")
    out = bytearray(b"".join(pieces) + data[cursor:])
    struct.pack_into(f"<{len(sizes)}I", out, layout["sizes_at"], *sizes)
    return bytes(out)


OPCODE_ARGS = [0, 3, 3, 3, 3, 3, 3, 3, 3, 3, 2, 2, 2, 2, 2, 3, 3, 3, 3, 3, 1, 2, 2, 3, 2, 3, 1, 3, 3, 3, 2, 2, 3, 3, 4, 4]


def pex_objects(data: bytes) -> list[dict]:
    """Script objects with their parent and property names; raises on a malformed PEX."""
    pos = 0

    def take(fmt):
        nonlocal pos
        value = struct.unpack_from(">" + fmt, data, pos)
        pos += struct.calcsize(">" + fmt)
        return value[0]

    def skip(n):  # called as skip(k * take(...)) so the count is read before pos moves on
        nonlocal pos
        pos += n

    def text():
        n = take("H")
        skip(n)
        return data[pos - n:pos].decode("cp1252")

    def variable():
        skip({0: 0, 1: 2, 2: 2, 3: 4, 4: 4, 5: 1}[take("B")])

    def function():
        skip(9)
        skip(4 * take("H"))
        skip(4 * take("H"))
        for _ in range(take("H")):
            op = take("B")
            for _ in range(OPCODE_ARGS[op]):
                variable()
            if op in (23, 24, 25):
                if take("B") != 3:
                    raise ValueError("bad vararg count")
                for _ in range(take("i")):
                    variable()

    if take("I") != 0xFA57C0DE:
        raise ValueError("not a compiled Papyrus script")
    skip(12)
    for _ in range(3):
        text()
    strings = [text() for _ in range(take("H"))]
    if take("B"):
        skip(8)
        for _ in range(take("H")):
            skip(7)
            skip(2 * take("H"))
    skip(3 * take("H"))
    objects = []
    for _ in range(take("H")):
        name, size = strings[take("H")], take("I")
        end = pos + size - 4
        parent = strings[take("H")]
        pos += 8
        for _ in range(take("H")):
            pos += 8
            variable()
        properties = []
        for _ in range(take("H")):
            properties.append(strings[take("H")])
            pos += 8
            flags = take("B")
            if flags & 4:
                pos += 2
            else:
                if flags & 1:
                    function()
                if flags & 2:
                    function()
        objects.append({"name": name, "parent": parent, "properties": properties})
        pos = end
    return objects


def script_properties(lane: Lane, script: str) -> tuple[set[str], list[str]]:
    """Property names a script and its parent chain declare, and the files read."""
    names, chain = set(), []
    while script and script.casefold() not in {"", "form", "objectreference", "activemagiceffect", "actor", "quest", "alias", "referencealias"}:
        label, data = lane.asset(f"scripts\\{script}.pex")
        if data is None:
            break
        chain.append(label)
        objects = pex_objects(data)
        names |= {p.casefold() for o in objects for p in o["properties"]}
        script = objects[0]["parent"] if objects else ""
    return names, chain


# --- Mutagen bridge -----------------------------------------------------------------------------------

def mutagen(command: str, request, state: Path, name: str):
    source, result = state / f"{name}-request.json", state / f"{name}.json"
    source.write_text(json.dumps(request, indent=1), encoding="utf-8")
    subprocess.run(["dotnet", "run", "-c", "Release", "--project", str(TOOL), "--", command, str(source), str(result)], check=True)
    return json.loads(result.read_text(encoding="utf-8"))


# --- triage -------------------------------------------------------------------------------------------

def triage(args):
    lane, state = Lane(args.lane, args.state), args.state
    messages, table = parse_log(args.log)
    missing = set(summary_lines(args.summary)) - {m["text"] for m in messages}
    if missing:
        raise ValueError(f"Summary lines absent from the log: {sorted(missing)[:3]}")
    index = {i: lane.real.get(norm(name), name) for i, _, name in table}
    crc_at_run = {lane.real.get(norm(name), name).casefold(): crc for _, crc, name in table}

    def key(fid: str) -> str:
        fid = fid.upper()
        return f"{fid[5:].zfill(6)}:{index[fid[:5]]}" if fid.startswith("FE") else f"{fid[2:]}:{index[fid[:2]]}"

    original = Original(args.wabbajack, args.original)
    order = [lane.real.get(norm(name), name) for _, _, name in table]
    providers = {name.casefold(): lane.provider(name) for name in order}
    load = [lane.original(providers[n.casefold()]) for n in order if providers[n.casefold()] and n.casefold() not in LOD_OUTPUTS]
    lod_outputs = [providers[n.casefold()] for n in order if providers[n.casefold()] and n.casefold() in LOD_OUTPUTS]

    plugins = {}
    for name in sorted({m[k] for m in messages for k in ("plugin", "other") if k in m}, key=str.casefold):
        lane_path = providers.get(name.casefold()) or lane.provider(name)
        path = lane.original(lane_path)
        data = path.read_bytes()
        old_rel, old_hash = original.plugin(name)
        plugins[name] = {"lane": str(lane_path.relative_to(lane.root)), "laneHash": wj_hash(data), "original": old_rel,
                         "originalHash": old_hash, "same": wj_hash(data) == old_hash,
                         "crcAtRun": crc_at_run.get(name.casefold()), "crcNow": f"{zlib.crc32(data):08X}",
                         "masters": masters_of(path), "path": path, "lanePath": lane_path}

    for m in messages:
        for field in ("fid", "cellfid", "wrldfid", "otherfid", "target"):
            if field in m:
                m[field + "Key"] = key(m[field])

    # Records named by the messages, as stored in the plugin that DynDOLOD named.
    wanted = {}
    for m in messages:
        if "plugin" in m and "fidKey" in m and m["group"] != "large_refs_non_master":
            wanted.setdefault(m["plugin"], set()).add(m["fidKey"])
    inspected = mutagen("inspect", [{"plugin": str(plugins[p]["path"]), "keys": sorted(k)} for p, k in wanted.items()], state, "inspect")
    records = {(r["plugin"].casefold(), r["key"]): r for r in inspected if "key" in r}
    headers = {r["plugin"].casefold(): r for r in inspected if "masters" in r}

    # Plugins whose bytes changed since 1.5.3 (the 1.6.1170 masters, Group B rebuilds): compare the named
    # records with the 1.5.3 copy, the 1.5.97 masters or the reconstructed instance's verified file.
    old_copies = {"skyrim.esm": args.original / "Stock Game" / "Data" / "Skyrim.esm",
                  **{n.casefold(): args.original / "mods" / "Cleaned Vanilla ESMs" / n for n in VANILLA[1:]}}
    for name, p in plugins.items():
        copy = args.original / p["original"] if p["original"] else None
        if not p["same"] and name.casefold() not in old_copies and copy and copy.is_file() and wj_hash(copy.read_bytes()) == p["originalHash"]:
            old_copies[name.casefold()] = copy
    changed_keys = {p: k for p, k in wanted.items() if not plugins[p]["same"] and p.casefold() in old_copies}
    old_inspected = mutagen("inspect", [{"plugin": str(old_copies[p.casefold()]), "keys": sorted(k)} for p, k in changed_keys.items()], state, "inspect-1.5.3")
    old_records = {(r["plugin"].casefold(), r["key"]): r for r in old_inspected if "key" in r}

    def record_unchanged(plugin, rec_key):
        strip = lambda dump: re.sub(r"^\s*(FormVersion|VersionControl|Version2) => .*$", "", dump or "", flags=re.M)
        new, old = records.get((plugin.casefold(), rec_key)), old_records.get((plugin.casefold(), rec_key))
        return new is not None and old is not None and strip(new["dump"]) == strip(old["dump"])

    # Wrong-cell targets, and who else holds the records a fix would touch.
    moves = [m for m in messages if m["group"] == "wrong_cell"]
    cells = mutagen("cells", {"plugins": [str(p) for p in load],
                              "queries": [{"world": m["wrldfidKey"], "x": int(m["x"]), "y": int(m["y"])} for m in moves]}, state, "cells")
    touched = {(k.split(":")[1].casefold(), int(k.split(":")[0], 16)) for m in messages for k in [m.get("fidKey")] if k}
    holders = record_hits(load + lod_outputs, touched)

    def plugin_evidence(name):
        p = plugins[name]
        if p["same"]:
            text = f"pre-existing: plugin bytes equal 1.5.3 `{p['original']}` (xxHash64 {p['laneHash']})"
        elif name in VANILLA:
            text = "the 1.6.1170 master differs from 1.5.97"
        else:
            text = f"plugin differs from 1.5.3 `{p['original'] or 'absent'}`"
        if p["crcAtRun"] and p["crcAtRun"] != p["crcNow"]:
            text += f"; changed since the DynDOLOD run (CRC32 {p['crcAtRun']} then, {p['crcNow']} now)"
        return text

    rows = []
    for m in messages:
        group, plugin = m["group"], m.get("plugin")
        title, page, severity, basis = GROUPS[group]
        row = {"group": group, "message": m["text"], "plugin": plugin, "severity": severity, "page": page,
               "basis": basis, "action": "skipped", "lod": False}
        evidence = plugin_evidence(plugin) if plugin else ""
        rec = records.get((plugin.casefold(), m["fidKey"])) if plugin and "fidKey" in m else None
        if plugin and not plugins[plugin]["same"]:
            base = "the 1.5.97 and 1.6.1170 " + plugin if plugin in VANILLA else f"1.5.3 and Classic {plugin}"
            if "fidKey" in m and plugin.casefold() in old_copies:
                cause = "new (1.6.1170 master change)" if plugin in VANILLA else "new (successor or Group B rebuild)"
                missing = old_records.get((plugin.casefold(), m["fidKey"])) is None
                evidence = (f"{cause}: record absent from the 1.5.3-era {plugin}" if missing else
                            f"pre-existing: record identical in {base}" if record_unchanged(plugin, m["fidKey"])
                            else f"{cause}: record differs between {base}") + "; " + evidence
            else:
                evidence = "new: " + evidence

        if group in ("fnf_mesh", "fnf_texture", "fnf_script", "invalid_script", "root_block", "lod_model_folder"):
            label, data = lane.asset(m["asset"])
            asset_text, unchanged = original.identity(m["asset"], data)
            asset_text = f"`{m['asset']}` {asset_text}" if data is None else f"`{label}` {asset_text}"
            if group == "fnf_texture":
                mesh_label, mesh = lane.asset(m["mesh"])
                mesh_text, mesh_unchanged = original.identity(m["mesh"], mesh)
                asset_text += f"; referencing mesh `{mesh_label}` {mesh_text}"
                unchanged = unchanged and mesh_unchanged
            if plugin is None:
                evidence = ("pre-existing: " if unchanged else "new: ") + asset_text
            elif not unchanged:
                evidence = f"new: {asset_text} ({evidence})"
            else:
                evidence = f"{evidence}; {asset_text}"

        # --- decisions ---
        if group == "deleted_reference":
            owner, local = m["fidKey"].split(":")[1], int(m["fidKey"].split(":")[0], 16)
            others = [n for n in holders[(owner.casefold(), local)] if n.casefold() != plugin.casefold()]
            refs = references_to(load + lod_outputs, owner, local)
            empty = rec is not None and rec["deleted"] and "Base =>" not in rec["dump"] and "Placement" not in rec["dump"]
            if empty and owner.casefold() == plugin.casefold() and not others and not refs:
                row.update(action="fixed", edit={"op": "removeEmptyDeleted", "record": m["fidKey"]},
                           detail="removed the plugin's own deleted reference: it kept no base, position or other data to undelete, and no plugin overrides or links it")
            else:
                row["detail"] = f"not an unreferenced empty own record (overrides: {others}, links: {refs})"
        elif group == "wrong_cell":
            answer = cells[moves.index(m)]
            owners = [o["plugin"] for o in answer["owners"]]
            held = holders[(m["fidKey"].split(":")[1].casefold(), int(m["fidKey"].split(":")[0], 16))]
            winner = next((n for n in reversed(held) if n.casefold() not in LOD_OUTPUTS), None)
            lod_override = [n for n in held if n.casefold() in LOD_OUTPUTS]
            large = [e for e in headers[plugin.casefold()]["largeReferences"] if e["key"] == m["fidKey"]]
            intact = rec is not None and not rec["deleted"] and "Base =>" in rec["dump"] and rec["cell"]["list"] == "Temporary"
            reasons = []
            if not intact:
                reasons.append("record is not an intact temporary reference")
            if plugin.casefold() not in [o.casefold() for o in owners]:
                reasons.append(f"{plugin} has no cell {m['x']},{m['y']}; adding a cell override could revert other plugins' edits to it ({', '.join(owners)})")
            if winner is None or winner.casefold() != plugin.casefold():
                reasons.append(f"{winner} overrides the reference later")
            if large or (m["fidKey"].split(":")[1].casefold() != plugin.casefold() and m["basetype"] in ("STAT", "MSTT")):
                reasons.append("large reference: moving it can trigger large reference bugs")
            if reasons:
                row["detail"] = "; ".join(reasons)
            else:
                row.update(action="fixed", lod=True, edit={"op": "moveToCell", "record": m["fidKey"], "world": m["wrldfidKey"],
                                                          "x": int(m["x"]), "y": int(m["y"])},
                           item=f"{m['fidKey'].split(':')[0]} {m['cx']},{m['cy']} to {m['x']},{m['y']}"
                           + (f" (the installed {', '.join(lod_override)} also overrides it)" if lod_override else ""),
                           detail=f"moved each reference into {plugin}'s existing correct cell; record data unchanged")
        elif group in ("property_not_found", "unresolved_formid"):
            if group == "property_not_found":
                script_name, prop = Path(m["asset"]).stem, m["prop"]
                declared, chain = script_properties(lane, script_name)
                label, data = lane.asset(m["asset"])
                script_mod = lane.mod_of(lane.root / label.split(" :: ")[0])
                plugin_mod = lane.mod_of(plugins[plugin]["lanePath"])
                script_text, script_unchanged = original.identity(m["asset"], data)
                evidence = (evidence if script_unchanged else evidence.replace("pre-existing", "new", 1)) + f"; script `{label}` {script_text}"
                if prop.casefold() in declared:
                    row["detail"] = f"{prop} is declared in the script chain {chain}; DynDOLOD's report does not reproduce"
                elif script_mod != plugin_mod:
                    row["detail"] = f"script comes from {script_mod}, not {plugin_mod}: a script conflict, not stale record data"
                else:
                    real = next((p["Name"] for s in (rec or {}).get("scripts") or [] if s["Name"].casefold() == script_name.casefold()
                                 for p in s["properties"] if p["Name"].casefold() == prop.casefold()), prop)
                    row.update(action="fixed", edit={"op": "removeProperty", "record": m["fidKey"], "script": script_name, "property": real},
                               detail=f"removed the stale property from each record's script entry; {' -> '.join(chain)} and its parents do not declare it, so the game already skips it")
            else:
                target_owner = index[m["target"][:2]] if not m["target"].startswith("FE") else index[m["target"][:5]]
                target_local = int(m["target"][2:], 16) if not m["target"].startswith("FE") else int(m["target"][5:], 16)
                props = [(s["Name"], p["Name"]) for s in (rec or {}).get("scripts") or [] for p in s["properties"]
                         if p["value"] == f"{target_local:06X}:{target_owner}"]
                injected = record_hits(load, {(target_owner.casefold(), target_local)})[(target_owner.casefold(), target_local)]
                if len(props) == 1 and not injected:
                    row.update(action="fixed", edit={"op": "removeProperty", "record": m["fidKey"], "script": props[0][0], "property": props[0][1]},
                               item=f"{m.get('edid')} {props[0][0]}.{props[0][1]} = {target_local:06X}:{target_owner}",
                               detail="removed the property that points at a record no plugin defines; the game already resolves it to None")
                else:
                    row["detail"] = f"not a single VMAD property with an unresolvable target (properties {props}, defined by {injected})"
        elif group == "fnf_texture":
            fix = next((t for t in NIF_TEXTURE_TYPOS if t[0] == m["mesh"].casefold() and t[1] == m["asset"].casefold()), None)
            if fix:
                row.update(action="fixed", lod=True, nif=fix,
                           detail=f"pointed the mesh's normal map at `{fix[2]}`: {fix[3]}. The tree model feeds TexGen's billboards")
            else:
                row["detail"] = texture_skip(m)
        elif group in ("fnf_script", "invalid_script"):
            row["detail"] = ASSET_NOTES[m["asset"].casefold()]
            if m["asset"].casefold() != "scripts\\ffibbarrierscript.pex" and lane.provider(m["asset"]) is not None:
                pex_objects(data)
                row.update(action="fixed", script=m["asset"],
                           detail="restored the mod's own script with tools/fix/dyndolod_scripts.py. " + row["detail"])
        else:
            row["detail"] = SKIPS[group](m)
        row["evidence"] = evidence
        row["subgroup"] = subgroup(m)
        row.setdefault("item", m.get("edid") or m.get("fidKey") or m.get("asset") or "")
        if group == "root_block" and "\\grass\\" in m["asset"].casefold():
            row["severity"], row["basis"] = "negligible", "Certain types of models like grasses for example may be reported ... but are never used for dynamic LOD anyways."
        if group == "fnf_mesh" and m["asset"].casefold().startswith("meshes\\lod\\"):
            row["severity"], row["basis"] = "visual", "In the best case it just means a missing LOD asset, so something won't have a LOD representation."
        rows.append(row)
    return rows, plugins, lane, original


def subgroup(m) -> str:
    group, asset = m["group"], m.get("asset", "")
    if group == "fnf_mesh":
        return m["plugin"] + " " + (asset.rsplit("\\", 1)[0] + "\\*" if asset.casefold().startswith("meshes\\lod\\") else asset)
    if group in ("fnf_texture", "fnf_script", "invalid_script"):
        return f"{m.get('plugin', '')} {asset}".strip()
    if group == "property_not_found":
        return f"{m['plugin']} {asset} {m['prop']}"
    if group == "root_block":
        return f"{m['plugin']} {asset.rsplit(chr(92), 1)[0]}\\*" if "\\grass\\" in asset.casefold() else f"{m['plugin']} {asset}"
    return m.get("plugin", "")


def texture_skip(m) -> str:
    return {
        "textures\\dlc02\\lod\\volcanic_ash_01_lod.dds": "LOD-only meshes of Dark Forests - Solstheim Apocalypse; the mod never ships this texture and no mesh in it or DynDOLOD Resources names the similar volcanic_ash_01lod.dds, so the right file is not provable. Needs the asset.",
        "textures\\landscape\\trees\\treeaspenbranchcomp2.dds": "Third texture slot of an RLG aspen; no file of that name exists and the nearest name is a different texture. Needs the asset.",
        "textures\\ors\\lavagate.dds": "No file of that name or a close name exists. Needs the asset.",
        "textures\\plants\\s3dplants_blackoxalis.dds": "No file of that name or a close name exists (neither does its _n). Needs the asset.",
        "textures\\stroti\\old mill\\stone\\rocksmooth0015_n.dds": "Two candidates (rocksmooth0016_n.dds beside it, rocksmooth0015_n.dds under stroti\\dragonstone\\wall) and seven other arnima texture sets use the same pairing, so the intended file is not provable. Interior only.",
    }[m["asset"].casefold()]


SKIPS = {
    "fnf_mesh": lambda m: ("LOD model paths of arnima.esm statics; no arnimameshlod file exists in Classic or 1.5.3. Needs a LOD asset pack (dyndolod.info points to DynDOLOD TexGen Fixes for Beyond Reach), which is a new asset."
                           if m["asset"].casefold().startswith("meshes\\lod\\") else
                           "SWIFT 3.2.3 (its archive's WayshrinesIFT.bsa has two swift meshes, not this one) never shipped it; a same-named vanilla file is a guess at the author's intent and would make an object visible that 1.5.3 never showed. Needs the asset."
                           if "\\swift\\" in m["asset"].casefold() else
                           "No file of that name exists; the nearest files are different models. Needs the asset."),
    "root_block": lambda m: ("Grass model; dyndolod.info says grasses are never used for dynamic LOD. Converting the root would change a 1.5.3 asset for no effect."
                             if "\\grass\\" in m["asset"].casefold() else
                             "Windhelm ground mesh that renders today; only dynamic LOD ignores it. Converting the root to BSFadeNode changes how a 1.5.3 asset fades, an asset rewrite outside the safe list."),
    "duplicate_reference": lambda m: "LOD already uses only the first copy. Removing or disabling a placed reference needs a per-record check that no script, enable parent or patch uses it; not in the safe list.",
    "wild_edit_cell": lambda m: "Empty cell inside the normal grid; dyndolod.info calls it harmless at these coordinates.",
    "navmesh_triangle": lambda m: "Fixing it means editing a navmesh or the door's navmesh link, which is gameplay judgment.",
    "target_not_persistent": lambda m: "Making a reference persistent changes save-game and loading behavior; gameplay judgment.",
    "large_refs_non_master": lambda m: "The game ignores this data in a non-ESM plugin, so removing it changes nothing in play.",
    "filename_convention": lambda m: "Naming only; the texture loads.",
    "lod_model_folder": lambda m: "DynDOLOD found and used the LOD model; the path only breaks a naming convention.",
    "light_radius": lambda m: "Choosing a radius for the author's light is a visual judgment.",
    "invalid_base_signature": lambda m: "Removing or disabling the reference is gameplay judgment; the record shipped this way in 1.5.3.",
    "zero_bounds_large_ref": lambda m: "Vanilla base record; DynDOLOD's large reference workarounds handle it. Editing object bounds of a Skyrim.esm static is outside the safe list.",
}


# --- repair -------------------------------------------------------------------------------------------

def immutable_original(lane_root: Path, state: Path, rel: str, expected: str) -> Path:
    """Keep the installed original under state/originals; both copies must equal the 1.5.3 directive."""
    backup = state / "originals" / rel
    if not backup.exists():
        source = lane_root / rel
        if wj_hash(source.read_bytes()) != expected:
            raise ValueError(f"Installed original changed: {rel}")
        backup.parent.mkdir(parents=True, exist_ok=True)
        pending = backup.with_name(backup.name + ".partial")
        shutil.copyfile(source, pending)
        pending.replace(backup)
    if wj_hash(backup.read_bytes()) != expected:
        raise ValueError(f"Original backup changed: {backup}")
    return backup


def verify_plugin_bytes(before: Path, after: Path, edits: list[dict]) -> dict:
    """Independent of Mutagen: every record outside the plan keeps its exact (decompressed) bytes."""
    old, new = raw_records(before), raw_records(after)
    vmad = {e["record"] for e in edits if e["op"] == "removeProperty"}
    removed = {e["record"] for e in edits if e["op"] == "removeEmptyDeleted"}
    masters = [m.casefold() for m in masters_of(before)]

    def key(fid):
        index = fid >> 24
        return f"{fid & 0xFFFFFF:06X}:{(masters[index] if index < len(masters) else before.name.casefold())}"

    def fields(body):
        out, i = [], 0
        while i + 6 <= len(body):
            tag, n = body[i:i + 4], struct.unpack_from("<H", body, i + 4)[0]
            out.append((tag, body[i + 6:i + 6 + n]))
            i += 6 + n
        return out

    # The header may only change its record count (HEDR bytes 4-8); flags, masters and the rest stay.
    head_old, head_new = old.pop(("TES4", 0)), new.pop(("TES4", 0))
    hedr_old, hedr_new = dict(fields(head_old[2]))[b"HEDR"], dict(fields(head_new[2]))[b"HEDR"]
    if head_old[:2] != head_new[:2] or hedr_old[:4] + hedr_old[8:] != hedr_new[:4] + hedr_new[8:] \
            or [f for f in fields(head_old[2]) if f[0] != b"HEDR"] != [f for f in fields(head_new[2]) if f[0] != b"HEDR"]:
        raise ValueError(f"{after.name}: plugin header changed beyond its record count")
    differ = []
    for (tag, fid), value in old.items():
        k = key(fid).casefold()
        if k in {r.casefold() for r in removed}:
            if (tag, fid) in new:
                raise ValueError(f"{after.name}: {key(fid)} was not removed")
            continue
        if (tag, fid) not in new:
            raise ValueError(f"{after.name}: lost {tag} {key(fid)}")
        if new[(tag, fid)] != value:
            if k not in {r.casefold() for r in vmad} or new[(tag, fid)][:2] != value[:2]:
                raise ValueError(f"{after.name}: unplanned byte change in {tag} {key(fid)}")
            differ.append(key(fid))
    if set(new) - set(old):
        raise ValueError(f"{after.name}: unplanned new records {sorted(set(new) - set(old))[:3]}")
    count = lambda hedr: struct.unpack_from("<I", hedr, 4)[0]
    return {"records": len(old), "recordsAfter": len(new), "headerCount": [count(hedr_old), count(hedr_new)], "changedBytes": sorted(differ)}


def verify_nif(before: bytes, after: bytes, wrong: str, right: str) -> int:
    a, b = nif_layout(before), nif_layout(after)
    old_sets, new_sets = texture_sets(before), texture_sets(after)
    changed = 0
    for i, ((kind, offset, size), (kind2, offset2, size2)) in enumerate(zip(a["blocks"], b["blocks"], strict=True)):
        if kind != kind2:
            raise ValueError("block types changed")
        if i in old_sets and old_sets[i] != new_sets[i]:
            if new_sets[i] != [right if t.casefold() == wrong.casefold() else t for t in old_sets[i]]:
                raise ValueError(f"texture set {i} differs from the plan")
            changed += 1
        elif before[offset:offset + size] != after[offset2:offset2 + size2]:
            raise ValueError(f"block {i} changed")
    if before[a["end"]:] != after[b["end"]:] or before[:a["sizes_at"]] != after[:b["sizes_at"]]:
        raise ValueError("NIF header or footer changed")
    return changed


def stage(args, rows, plugins, lane: Lane, original: Original) -> list[dict]:
    state = args.state
    plans, nifs = {}, {}
    for row in rows:
        if row["action"] != "fixed":
            continue
        if "edit" in row:
            edits = plans.setdefault(plugins[row["plugin"]]["lane"], [])
            if row["edit"] not in edits:
                edits.append(row["edit"])
        if "nif" in row:
            mesh, wrong, right, _ = row["nif"]
            path = lane.provider(mesh)
            if path is None:
                raise ValueError(f"{mesh} is not a loose file; extracting a BSA member is outside this repair")
            fixes = nifs.setdefault(str(path.relative_to(lane.root)), [])
            if (wrong, right) not in fixes:
                fixes.append((wrong, right))
    expected = {}
    for rel in [*plans, *nifs]:
        directive = original.by_to.get(rel.casefold())
        if directive is None or "Hash" not in directive:
            raise ValueError(f"No 1.5.3 directive identifies the original of {rel}")
        expected[rel] = directive["Hash"]
    sources = {rel: immutable_original(lane.root, state, rel, expected[rel]) for rel in expected}
    staged = {rel: state / "staged" / rel for rel in expected}
    for path in staged.values():
        path.parent.mkdir(parents=True, exist_ok=True)

    results = []
    if plans:
        for rel, edits in plans.items():
            edit_plugin(sources[rel], staged[rel], edits)
        verified = mutagen("verify", {"plugins": [{"name": Path(rel).name, "input": str(sources[rel]), "output": str(staged[rel]), "edits": edits}
                                                  for rel, edits in plans.items()]}, state, "verify")
        by_name = {v["plugin"].casefold(): v for v in verified}
        for rel, edits in plans.items():
            raw = verify_plugin_bytes(sources[rel], staged[rel], edits)
            results.append({"path": rel, "kind": "plugin", "edits": edits, "mutagen": by_name[Path(rel).name.casefold()], "bytes": raw})
    for rel, fixes in nifs.items():
        data = sources[rel].read_bytes()
        for wrong, right in fixes:
            patched = retexture(data, wrong, right)
            sets = verify_nif(data, patched, wrong, right)
            data = patched
        staged[rel].write_bytes(data)
        results.append({"path": rel, "kind": "nif", "edits": [{"wrong": w, "right": r} for w, r in fixes], "textureSets": sets})
    for result in results:
        rel = result["path"]
        current, target = wj_hash((lane.root / rel).read_bytes()), wj_hash(staged[rel].read_bytes())
        if current not in {expected[rel], target}:
            raise ValueError(f"Refusing to overwrite unrelated lane changes: {rel}")
        result.update(originalHash=expected[rel], stagedHash=target, laneHash=current, changed=current != target)
    if args.apply:
        if instance_processes(lane.root):
            raise ValueError("Close this lane through tools/dev/lane.py before applying")
        for result in results:
            if result["changed"]:
                target = lane.root / result["path"]
                pending = target.with_name(target.name + ".dyndolod-pending")
                shutil.copyfile(staged[result["path"]], pending)
                pending.replace(target)
    return results


# --- report -------------------------------------------------------------------------------------------

LOD_NOTE = {
    "moveToCell": "Yes: REFR placement (parent cell) in a worldspace",
    "removeEmptyDeleted": "No: DynDOLOD ignores deleted references, and the record had no base or position",
    "removeProperty": "No: script data on a base record or reference; no placement, enable state or model",
    "nif": "Yes: base model of a TREE placed in Solstheim; TexGen renders its billboards",
    "script": "No: script repair only; no LOD models or reference placement changed",
}


def cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def write_report(args, rows, results, plugins):
    groups = {}
    for row in rows:
        status = row["evidence"].split(":", 1)[0]
        groups.setdefault((row["group"], row["subgroup"], row["action"], row["detail"], status), []).append(row)
    groups = dict(sorted(groups.items(), key=lambda item: (list(GROUPS).index(item[0][0]), item[0][1].casefold(), item[0][2])))
    lod_plugins = {}
    for row in rows:
        if row["action"] == "fixed" and row["lod"]:
            lod_plugins.setdefault(row["plugin"], []).append(row)
    fixed_lod = [f"{name} ({len({r['item'] for r in found})} {'tree mesh normal maps' if 'nif' in found[0] else 'references moved'})"
                 for name, found in sorted(lod_plugins.items(), key=lambda item: item[0].casefold())]
    counts = {action: sum(1 for row in rows if row["action"] == action) for action in ("fixed", "skipped")}
    changed = [r for r in results if r["changed"]]
    lines = [
        "# DynDOLOD message triage for Elder Souls Classic",
        "",
        "Goal: settle every message from Classic's DynDOLOD 3 Alpha-222 run and repair the easy, safe findings. The curator-approved script restoration adds Zulfardin's working Tribute vendor, which 1.5.3 never had.",
        "",
        "Generated by `python tools/fix/dyndolod_messages.py` from `.scratch/lod/DynDOLOD-complete.log`, the run's `DynDOLOD_Summary_*.html` pages, "
        "dyndolod.info message pages, the original `eldersouls.wabbajack` directives, the reconstructed 1.5.3 instance `lanes/original` and the Classic instance `MO2` "
        f"(profile `{PROFILE}`). Per-message evidence, edits and hashes are in `.scratch/dyndolod-messages/report.json`.",
        "",
        "## Result",
        "",
        f"- {len(rows)} messages in {len(GROUPS)} message types; every line of the summary pages is in the log. {counts['fixed']} messages are fixed and {counts['skipped']} are skipped with a reason.",
        f"- {len(results)} files are staged and verified; {'the lane holds all of them' if args.apply and not changed else str(len(changed)) + ' differ from the lane' if not args.apply else 'applied this run: ' + str(len(changed))}.",
        "- \"Pre-existing\" means the plugin's bytes equal the 1.5.3 directive (and, for assets, the asset's presence and bytes match 1.5.3). For the 1.6.1170 vanilla masters, the named record was compared with the 1.5.97 master.",
        "- Severity quotes the dyndolod.info page named in the row. Rows without a page are xEdit checks that DynDOLOD relays; their severity is this triage's reading.",
        "",
        "## Messages",
        "",
        "| Message | Plugin or asset | Pre-existing or new | Severity | Action | LOD-relevant |",
        "|---|---|---|---|---|---|",
    ]
    for (group, sub, action, detail, _), members in groups.items():
        title, page, _, _ = GROUPS[group]
        first = members[0]
        unique = list(dict.fromkeys(r["evidence"] for r in members))
        evidence = unique[0] + (f" (and {len(unique) - 1} more items with the same status; see report.json)" if len(unique) > 1 else "")
        source = f"[{page}]({PAGE}{page})" if page else "no page"
        severity = f"{first['severity']} ({source}: \"{first['basis']}\")"
        items = [r["item"] for r in members if r.get("item")]
        listing = f" Items: {', '.join(dict.fromkeys(items))}." if len(items) > 1 or action == "fixed" else ""
        act = f"{'Fixed' if action == 'fixed' else 'Skipped'} {len(members)}: {detail.rstrip('.')}.{listing}"
        if action == "fixed":
            kind = "nif" if "nif" in first else "script" if "script" in first else first["edit"]["op"]
            lod = LOD_NOTE[kind]
        else:
            lod = "No: nothing changed"
        lines.append("| " + " | ".join(cell(x) for x in [f"{title} ({len(members)})", sub, evidence, severity, act, lod]) + " |")
    regenerate = bool(fixed_lod)
    lines += [
        "",
        "## Files",
        "",
        "| File | Change | Records before, after | 1.5.3 original (xxHash64) | Staged (xxHash64) |",
        "|---|---|---|---|---|",
    ]
    for r in results:
        change = (f"{len(r['edits'])} edits; header flags {r['mutagen']['headerFlags']:#x} (ESM/ESL) and master list kept" if r["kind"] == "plugin"
                  else f"{r['textureSets']} texture set(s) retargeted")
        counts_text = f"{r['bytes']['records']}, {r['bytes']['recordsAfter']}" if r["kind"] == "plugin" else "n/a"
        lines.append(f"| `{cell(r['path'])}` | {change} | {counts_text} | `{r['originalHash']}` | `{r['stagedHash']}` |")
    lines += [
        "",
        "## Regenerate DynDOLOD",
        "",
        ("Yes. Once these repairs are applied, run TexGen and then DynDOLOD again. The applied repairs change LOD inputs: "
         + "; ".join(fixed_lod) + ". The installed DynDOLOD output was generated from the unrepaired plugins and meshes.")
        if regenerate else "No. None of the repairs touch REFR placement, enable state or base models in worldspaces.",
        "",
    ]
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text("\n".join(lines), encoding="utf-8")
    clean = [{k: v for k, v in row.items()} for row in rows]
    (args.state / "report.json").write_text(json.dumps({"applied": args.apply, "messages": clean, "files": results,
                                                       "plugins": {n: {k: v for k, v in p.items() if k not in ("path", "lanePath")} for n, p in plugins.items()}},
                                                      indent=2, default=str), encoding="utf-8")
    return regenerate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lane", type=Path, default=ROOT / "MO2")
    parser.add_argument("--original", type=Path, default=ROOT / "lanes" / "original", help="reconstructed 1.5.3 instance (read only)")
    parser.add_argument("--wabbajack", type=Path, default=WABBAJACK)
    parser.add_argument("--log", type=Path, default=ROOT / ".scratch" / "lod" / "DynDOLOD-complete.log")
    parser.add_argument("--summary", type=Path)
    parser.add_argument("--state", type=Path, default=ROOT / ".scratch" / "dyndolod-messages")
    parser.add_argument("--report", type=Path, default=ROOT / ".scratch" / "lod" / "dyndolod-messages.md")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    args.lane, args.state = args.lane.resolve(), args.state.resolve()
    args.summary = args.summary or args.lane / "tools" / "DynDOLOD" / "Summary"
    if args.apply and instance_processes(args.lane):
        raise SystemExit("Close this lane through tools/dev/lane.py before applying")
    args.state.mkdir(parents=True, exist_ok=True)
    rows, plugins, lane, original = triage(args)
    results = stage(args, rows, plugins, lane, original)
    regenerate = write_report(args, rows, results, plugins)
    changed = sum(r["changed"] for r in results)
    print(f"{len(rows)} messages: {sum(r['action'] == 'fixed' for r in rows)} fixed, {sum(r['action'] == 'skipped' for r in rows)} skipped")
    print(f"{'Applied' if args.apply else 'Prepared'} {changed} changed files of {len(results)} staged; regenerate DynDOLOD: {'yes' if regenerate else 'no'}")


if __name__ == "__main__":
    main()
