"""Prefer generated FaceGen over other mods' loose FaceGen.

Generation exported every target from its winning record with the final load order's assets, so
a generated pair is the current face. Another mod's loose pair overrides it in game and is listed
for removal, except when no generated pair exists or the loose NIF uses textures that only its own
mod ships (a face the record cannot reproduce). The report names the plugin that introduced the
NPC's final appearance fields. Default: report only. --apply writes the [[remove]] block into
tools/upgrade/manifest.toml and removes the files, backing them up under .scratch.
"""
from __future__ import annotations

import argparse
import re
import json
import shutil
import struct
import sys
import zlib
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "reconstruct"))
from paths import GAME, MO2, ROOT, instance_processes

PROFILE = MO2 / "profiles" / "1. Elder Souls"
OWN = {"Elder Souls - FaceGen Output", "Elder Souls - FaceGen Loose"}
IMPLICIT = ["Skyrim.esm", "Update.esm", "Dawnguard.esm", "HearthFires.esm", "Dragonborn.esm"]
GEOM = "meshes/actors/character/facegendata/facegeom/"
TINT = "textures/actors/character/facegendata/facetint/"
# Appearance subrecords; the ones holding FormIDs are resolved to absolute keys before comparing.
LINKS = {b"RNAM", b"PNAM", b"HCLF", b"FTST", b"WNAM"}
LOOKS = LINKS | {b"QNAM", b"NAM9", b"NAMA", b"NAM6", b"NAM7", b"TINI", b"TINC", b"TINV", b"TIAS"}
STATE = ROOT / ".scratch" / "facegen" / "providers"
MARKER = "# FaceGen loose provider removals (tools/facegen/providers.py)"
END = "# End FaceGen loose provider removals"
STAGE = ROOT / ".scratch" / "facegen" / "packaging"

def subrecords(body: bytes):
    i, big = 0, None
    while i + 6 <= len(body):
        tag, size = body[i:i + 4], struct.unpack_from("<H", body, i + 4)[0]
        i += 6
        if tag == b"XXXX":
            big = struct.unpack_from("<I", body, i)[0]
            i += size
            continue
        if big is not None:
            size, big = big, None
        yield tag, body[i:i + size]
        i += size


def npc_records(path: Path):
    """Yield (masters, formid, subrecords) for the plugin's NPC_ records without parsing other groups."""
    data = path.read_bytes()
    size = struct.unpack_from("<I", data, 4)[0]
    masters = [d.rstrip(b"\0").decode("cp1252") for t, d in subrecords(data[24:24 + size]) if t == b"MAST"]
    i = 24 + size
    while i < len(data):
        gsize = struct.unpack_from("<I", data, i + 4)[0]
        if data[i + 8:i + 12] == b"NPC_":
            j, end = i + 24, i + gsize
            while j < end:
                rsize = struct.unpack_from("<I", data, j + 4)[0]
                flags, fid = struct.unpack_from("<II", data, j + 8)
                body = data[j + 24:j + 24 + rsize]
                if flags & 0x00040000:
                    body = zlib.decompress(body[4:])
                yield masters, fid, list(subrecords(body))
                j += 24 + rsize
        i += gsize


def absolute(masters: list[str], owner: str, fid: int) -> tuple[str, int]:
    index = fid >> 24
    return ((masters[index] if index < len(masters) else owner).casefold(), fid & 0xFFFFFF)


def looks(masters, owner, subs) -> tuple:
    out = []
    for tag, data in subs:
        if tag in LINKS and len(data) == 4:
            out.append((tag, absolute(masters, owner, struct.unpack("<I", data)[0])))
        elif tag in LOOKS:
            out.append((tag, data))
        elif tag == b"ACBS":
            out.append((tag, data[0] & 1))  # female flag
    return tuple(out)


def dds_refs(path: Path) -> set[str]:
    refs = set()
    for raw in re.findall(rb"[\x20-\x7e]{4,}\.dds", path.read_bytes(), re.I):
        ref = raw.decode().replace("\\", "/").casefold()
        ref = ref[ref.index("textures/"):] if "textures/" in ref else "textures/" + ref.lstrip("/")
        if "facegendata" not in ref:
            refs.add(ref)
    return refs


def own_textures(mod: str, nif: str, generated: Path | None) -> list[str]:
    """Textures the loose NIF uses, its own mod ships, and the generated face lacks, such as a
    replacer's custom eyes that the record cannot reproduce."""
    folder = MO2 / "mods" / mod
    shipped = {p.relative_to(folder).as_posix().casefold() for p in (folder / "textures").rglob("*.dds")} \
        if (folder / "textures").is_dir() else set()
    loose_nif = folder / nif if (folder / nif).is_file() else STATE / "removed" / mod / nif
    extra = dds_refs(loose_nif) - (dds_refs(generated) if generated else set())
    return sorted(extra & shipped)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    lines = (PROFILE / "modlist.txt").read_text(encoding="utf-8-sig").splitlines()
    enabled = [line[1:] for line in lines if line.startswith("+")]  # first line has the highest priority
    active = [line[1:] for line in (PROFILE / "plugins.txt").read_text(encoding="utf-8-sig").splitlines()
              if line.startswith("*")]
    order = IMPLICIT + [p for p in active if p not in IMPLICIT]

    def locate(plugin: str) -> tuple[str | None, Path]:
        for mod in enabled:
            path = MO2 / "mods" / mod / plugin
            if path.is_file():
                return mod, path
        return None, GAME / "Data" / plugin

    # Files already removed by an earlier --apply count as present, so the block stays complete.
    loose = defaultdict(set)  # (origin, id) -> {(mod, relative path)}
    for mod in enabled:
        if mod in OWN:
            continue
        for root in (MO2 / "mods" / mod, STATE / "removed" / mod):
            for prefix in (GEOM, TINT):
                folder = root / prefix
                for path in folder.rglob("*") if folder.is_dir() else ():
                    if path.is_file() and path.suffix.casefold() in (".nif", ".dds"):
                        try:
                            key = (path.parent.name.casefold(), int(path.stem, 16))
                        except ValueError:
                            continue
                        loose[key].add((mod, path.relative_to(root).as_posix()))
    chains = defaultdict(list)  # key -> [(plugin, providing mod, appearance)]
    for plugin in order:
        mod, path = locate(plugin)
        for masters, fid, subs in npc_records(path):
            key = absolute(masters, plugin, fid)
            if key in loose:
                chains[key].append((plugin, mod, looks(masters, plugin, subs)))
    rows, removals = [], defaultdict(list)
    staged = {}  # generated FaceGen as packaged: relative path -> staged file
    for base in [*STAGE.glob("packed-input/*"), STAGE / "Elder Souls - FaceGen Loose"]:
        for path in (base / GEOM).rglob("*.nif") if (base / GEOM).is_dir() else ():
            staged[path.relative_to(base).as_posix().casefold()] = path
    for key, files in sorted(loose.items()):
        chain = chains.get(key)
        if not chain:
            rows.append({"key": f"{key[1]:06X}:{key[0]}", "provider": None, "files": sorted(files), "decision": "keep: no active record"})
            continue
        final = chain[-1][2]
        provider = chain[-1]
        for entry in reversed(chain):
            if entry[2] != final:
                break
            provider = entry
        generated_nif = staged.get(f"{GEOM}{key[0]}/{key[1]:08x}.nif")
        generated_pair = generated_nif is not None
        nif = {mod: rel for mod, rel in files if rel.casefold().endswith(".nif")}
        for mod, rel in sorted(files):
            own = own_textures(mod, nif[mod], generated_nif) if mod in nif else []
            keep = not generated_pair or bool(own)
            rows.append({"key": f"{key[1]:06X}:{key[0]}", "provider": provider[0], "providerMod": provider[1],
                         "mod": mod, "file": rel, "generated": generated_pair, "ownTextures": own[:5],
                         "decision": "keep" if keep else "remove"})
            if not keep:
                removals[mod].append(rel)
    STATE.mkdir(parents=True, exist_ok=True)
    (STATE / "decisions.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    kept = sum(r["decision"] != "remove" for r in rows)
    print(f"{len(loose)} NPCs with loose FaceGen; {kept} files kept, {sum(map(len, removals.values()))} files to remove")
    for mod, names in sorted(removals.items()):
        print(f"  remove {len(names):4} from {mod}")
    if not args.apply:
        return
    if instance_processes(MO2):
        sys.exit(f"Close MO2 and Skyrim in {MO2} first.")
    block = [MARKER]
    for mod, names in sorted(removals.items()):
        block += ["[[remove]]", "mod = " + json.dumps(mod), "paths = ["]
        block += ["  " + json.dumps(name) + "," for name in sorted(names)]
        block += ["]", 'why = "A generated pair from the winning record exists; loose files override archives."', ""]
    block.append(END)
    manifest = ROOT / "tools" / "upgrade" / "manifest.toml"
    text = manifest.read_text(encoding="utf-8")
    if MARKER in text:
        start = text.index(MARKER)
        text = text[:start] + "\n".join(block) + text[text.index(END, start) + len(END):]
    else:
        text = text.rstrip() + "\n\n" + "\n".join(block) + "\n"
    manifest.write_text(text, encoding="utf-8")
    for mod, names in removals.items():
        for name in names:
            path = MO2 / "mods" / mod / name
            if path.is_file():
                backup = STATE / "removed" / mod / name
                backup.parent.mkdir(parents=True, exist_ok=True)
                if not backup.exists():
                    shutil.copy2(path, backup)
                path.unlink()


if __name__ == "__main__":
    main()
