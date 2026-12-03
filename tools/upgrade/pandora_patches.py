"""Generate Classic's Pandora compatibility overlay from installed mod files.

Run: python tools/upgrade/pandora_patches.py
Run again after Pandora to refresh FNIS trigger overrides from its OAR slot map.
Does not launch Pandora, change profiles, or modify the source mods.
"""
from __future__ import annotations

import json
import re
import struct
import sys
import zlib
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "reconstruct"))
from paths import MO2  # noqa: E402

MODS = MO2 / "mods"
TARGET = MODS / "Elder Souls - Pandora Patches"
TEMPLATE = MODS / "Pandora Behaviour Engine+" / "Pandora_Engine/Skyrim/Template"
CacheEntry = tuple[int, int, int]
SetKey = tuple[str, str]
OAR = Path("meshes/actors/character/animations/OpenAnimationReplacer")
FNIS_TRIGGERS = "Elder Souls - FNIS Triggers"


def annotate_hkx(source: bytes, triggers: list[tuple[str, str]]) -> bytes:
    """Append FNIS T events without reserializing animation or motion data."""
    if source[:8] != bytes.fromhex("57e0e05710c0c010") or source[16] != 8:
        raise ValueError("Expected a 64-bit hk_2010 Havok animation")
    sections = {}
    for index in range(struct.unpack_from("<I", source, 20)[0]):
        header = 64 + index * 48
        name = source[header:header + 20].split(b"\0", 1)[0].decode("ascii")
        sections[name] = (header, struct.unpack_from("<7I", source, header + 20))
    header, (start, local, global_, virtual, exports, imports, end) = sections["__data__"]
    if start + end != len(source):
        raise ValueError("Animation data must be the final packfile section")
    class_start = sections["__classnames__"][1][0]
    animations = []
    for offset in range(start + virtual, start + exports - 11, 12):
        obj, _, name = struct.unpack_from("<III", source, offset)
        if obj == 0xFFFFFFFF:
            continue
        begin = class_start + name
        cls = source[begin:source.index(b"\0", begin)]
        if cls in (b"hkaSplineCompressedAnimation", b"hkaInterleavedUncompressedAnimation"):
            animations.append(obj)
    if len(animations) != 1:
        raise ValueError(f"Expected one supported animation, found {len(animations)}")
    obj = animations[0]
    duration = struct.unpack_from("<f", source, start + obj + 20)[0]
    fixups = {}
    for offset in range(start + local, start + global_ - 7, 8):
        src, dest = struct.unpack_from("<II", source, offset)
        if src != 0xFFFFFFFF:
            fixups[src] = dest
    data = bytearray(source[start:start + local])

    def append(payload: bytes) -> int:
        data.extend(b"\0" * (-len(data) % 16))
        offset = len(data)
        data.extend(payload)
        return offset

    tracks = struct.unpack_from("<I", data, obj + 48)[0]
    if tracks:
        track = fixups[obj + 40]
    else:
        track = append(bytes(24))
        fixups[obj + 40] = track
        struct.pack_into("<II", data, obj + 48, 1, 0x80000001)
    count = struct.unpack_from("<I", data, track + 16)[0]
    old = fixups.get(track + 8)
    if count and old is None:
        raise ValueError("Missing animation annotation-array fixup")
    entries = bytearray(source[start + old:start + old + count * 16]) if count else bytearray()
    # Negative FNIS times, including -0.0, are relative to the clip's end.
    for event, time in triggers:
        value = duration + float(time) if time.startswith("-") else float(time)
        entries.extend(struct.pack("<f4xQ", value, 0))
    array = append(entries)
    for index in range(count):
        fixups[array + index * 16 + 8] = fixups[old + index * 16 + 8]
    for index, (event, _) in enumerate(triggers, count):
        fixups[array + index * 16 + 8] = append(event.encode("ascii") + b"\0")
    fixups[track + 8] = array
    struct.pack_into("<II", data, track + 16, count + len(triggers),
                     0x80000000 | (count + len(triggers)))
    data.extend(b"\0" * (-len(data) % 16))
    new_local = len(data)
    for src, dest in sorted(fixups.items()):
        data.extend(struct.pack("<II", src, dest))
    data.extend(b"\xff" * (-len(data) % 16))
    new_global = len(data)
    data.extend(source[start + global_:start + end])
    delta = new_global - global_
    result = bytearray(source[:start]) + data
    struct.pack_into("<7I", result, header + 20, start, new_local, new_global,
                     virtual + delta, exports + delta, imports + delta, end + delta)
    return bytes(result)


def fnis_event_files() -> dict[Path, bytes]:
    """Register events that Nemesis added while compiling NAR's T overrides."""
    fx = [f"AttackPower{direction}_FXstart"
          for direction in ("Backward", "Forward", "Left", "Right", "Standing")]
    graphs = {
        "0_master": ("#0106", "#0108", fx),
        "1hm_behavior": ("#0085", "#0087", ["AttackPowerRight_FXstart"]),
        "bashbehavior": ("#0056", "#0058",
                         ["AttackPowerStanding_FXstart", "PowerAttackStop", "weaponLeftSwing"]),
    }
    result = {}
    for graph, (strings, data, events) in graphs.items():
        for node, cls, field, children in (
            (strings, "hkbBehaviorGraphStringData", "eventNames",
             "".join(f"<hkcstring>{event}</hkcstring>" for event in events)),
            (data, "hkbBehaviorGraphData", "eventInfos",
             '<hkobject><hkparam name="flags">0</hkparam></hkobject>' * len(events)),
        ):
            xml = (f'<hkobject name="{node}" class="{cls}">'
                   f'<hkparam name="{field}" numelements="{len(events)}">'
                   f'<!-- MOD_CODE ~nemesis~ OPEN -->{children}<!-- CLOSE -->'
                   '</hkparam></hkobject>\n')
            result[Path("Nemesis_Engine/mod/nemesis") / graph / f"{node}_fnis.txt"] = xml.encode()
    return result


def fnis_trigger_files(mods: Path) -> dict[Path, bytes]:
    """Override only T-listed OAR clips, using Pandora's actual FNIS slot bases."""
    result = {}
    output = mods / "Elder Souls - Pandora Output" / OAR
    providers = {
        "NAR": "Animated Armoury",
        "XPMSE": "XP32 Maximum Skeleton Special Extended",
    }
    for namespace, provider in providers.items():
        source = mods / provider / "meshes/actors/character/animations" / namespace
        lines = (source / f"FNIS_{namespace}_List.txt").read_text(encoding="latin-1").splitlines()
        prefix = next(line.split()[1].lower() for line in lines if line.startswith("AAprefix "))
        triggers = {}
        for line in lines:
            fields = line.split()
            if not fields or fields[0] != "T":
                continue
            if len(fields) < 4 or len(fields) % 2:
                raise ValueError(f"Malformed FNIS trigger line: {line}")
            triggers[fields[1].lower()] = list(zip(fields[2::2], fields[3::2]))
        matched = set()
        for config_path in sorted((output / namespace).glob("*/config.json")):
            group = config_path.parent.name
            slot = int(group.rsplit("_", 1)[1]) - 1
            config = json.loads(config_path.read_text(encoding="utf-8-sig"))
            dest = OAR / FNIS_TRIGGERS / group
            clips = {}
            for clip in sorted(config_path.parent.rglob("*.hkx")):
                name = f"{prefix}{slot}_{clip.name}".lower()
                if name not in triggers:
                    continue
                original = source / name
                # Do not base generated patches on previously modified output bytes.
                if clip.read_bytes() != original.read_bytes():
                    raise ValueError(f"Pandora OAR clip differs from its FNIS source: {clip}")
                clips[dest / clip.relative_to(config_path.parent)] = annotate_hkx(
                    original.read_bytes(), triggers[name])
                matched.add(name)
            if not clips:
                continue
            config["name"] = f"Classic FNIS triggers - {group}"
            config["description"] = "FNIS T timings, including end-relative events."
            # Pandora starts at INT_MAX - 1. These clips must win over its copies.
            config["priority"] = 2147483647
            config["triggersFromAnnotationsOnly"] = True
            config["ignoreDontConvertAnnotationsToTriggersFlag"] = True
            result[dest / "config.json"] = (json.dumps(config, indent=2) + "\n").encode()
            result.update(clips)
        if missing := triggers.keys() - matched:
            print(f"FNIS {namespace} trigger clips not in Pandora output; rerun this generator "
                  f"after Pandora: {', '.join(sorted(missing))}")
    if result:
        result[OAR / FNIS_TRIGGERS / "config.json"] = (
            json.dumps({"name": FNIS_TRIGGERS,
                        "description": "Preserves the 1.5.3 FNIS alternate-animation triggers."},
                       indent=2) + "\n").encode()
    return result


def animation_crc(value: str) -> int:
    """Bethesda CRC32, with zero initial state and no final XOR."""
    return (zlib.crc32(value.lower().encode("ascii"), 0xFFFFFFFF) ^ 0xFFFFFFFF) & 0xFFFFFFFF


def read_animation_sets(path: Path) -> dict[SetKey, Counter[CacheEntry]]:
    """Read cached animation triples by project path and set filename."""
    lines = iter(path.read_text(encoding="utf-8-sig").splitlines())

    def count() -> int:
        value = int(next(lines))
        if value < 0:
            raise ValueError(f"Negative record count in {path}")
        return value

    def take(size: int) -> list[str]:
        return [next(lines) for _ in range(size)]

    projects = take(count())
    result = {}
    for project in projects:
        sets = take(count())
        for name in sets:
            version = next(lines)
            if version != "V3":
                raise ValueError(f"Unknown animation set version {version!r} in {path}")
            take(count())  # Trigger names.
            take(count() * 3)  # Condition variable and two values.
            for _ in range(count()):
                next(lines)  # Attack trigger.
                int(next(lines))  # Unknown integer field.
                take(count())  # Clip names.
            entries = Counter(tuple(int(v) for v in take(3)) for _ in range(count()))
            key = (project.replace("\\", "/").lower(), name.lower())
            if key in result:
                raise ValueError(f"Duplicate animation set {key} in {path}")
            result[key] = entries
    if any(line.strip() for line in lines):
        raise ValueError(f"Unexpected trailing animation set data in {path}")
    return result


def wolf_files(mods: Path) -> dict[Path, bytes]:
    result = {}
    providers = {
        "flinch": ("Flinching - Behavior Patch", "Flinching"),
        "msdf": ("Stagger Direction Fix",),
    }
    for code, names in providers.items():
        relative = Path("Nemesis_Engine/mod") / code
        sources = [mods / name / relative / "wolfbehavior" for name in names]
        source = next((p for p in sources if p.is_dir()), None)
        if source is None:
            raise FileNotFoundError(f"No installed wolf patch for {code}: {sources}")
        files = sorted(p for p in source.rglob("*") if p.is_file())
        if not files:
            raise ValueError(f"Empty wolf patch folder: {source}")
        for path in files:
            dest = relative / "wolfproject~wolfbehavior" / path.relative_to(source)
            result[dest] = path.read_bytes()
    return result


def nar_files(mods: Path) -> dict[Path, bytes]:
    relative = Path("meshes/actors/character/animations/NAR/FNIS_NAR_List.txt")
    source = mods / "Animated Armoury" / relative
    # Keep every other byte, including the original line endings and encoding.
    patched = re.sub(rb"(?m)^\t+(?=')", b"", source.read_bytes())
    return {relative: patched}


def tudm_files(mods: Path, template: Path) -> dict[Path, bytes]:
    source = mods / "Nemesis/Nemesis_Engine/mod/tudm/animationsetdatasinglefile"
    vanilla = read_animation_sets(template / "animationsetdatasinglefile.txt")
    owner = mods / "The Ultimate Dodge Mod"
    animations = {}
    for path in sorted((owner / "meshes/actors/character").rglob("*.hkx")):
        relative = path.relative_to(owner)
        entry = (animation_crc(str(relative.parent).replace("/", "\\")),
                 animation_crc(path.stem), 7891816)
        animations[entry] = relative.as_posix().replace("/", "\\")
    # Nemesis 0.84 itself ships XPMSE entries in its TUDM set patches.
    xpmse_folder = animation_crc("meshes\\actors\\character\\animations\\xpmse")
    unresolved = set()
    result = {}
    for folder in sorted(source.iterdir()):
        if not folder.is_dir():
            continue
        project = folder.name.split("~", 1)[1].lower()
        keys = {key[1]: key for key in vanilla if Path(key[0]).stem == project}
        for patch in sorted(folder.glob("*.txt")):
            key = keys[patch.name.lower()]
            blocks = re.findall(r"<!-- MOD_CODE ~tudm~ OPEN -->(.*?)<!-- CLOSE -->",
                                patch.read_text(encoding="utf-8-sig"), re.S)
            if not blocks:
                raise ValueError(f"No TUDM insertion in {patch}")
            paths = []
            seen = set()
            for block in blocks:
                values = [int(value) for value in block.split()]
                if len(values) % 3:
                    raise ValueError(f"Incomplete cached animation triple in {patch}")
                for index in range(0, len(values), 3):
                    entry = tuple(values[index:index + 3])
                    if entry[0] == xpmse_folder:
                        continue
                    if entry not in animations:
                        unresolved.add(entry)
                        continue
                    if entry not in vanilla[key] and entry not in seen:
                        paths.append(animations[entry])
                        seen.add(entry)
            if not paths:
                raise ValueError(f"No new TUDM animation entries in {patch}")
            dest = Path("Nemesis_Engine/mod/tudm/animationsetdatasinglefile") / project / patch.name
            result[dest] = ("\r\n".join(paths) + "\r\n").encode("ascii")
    if not result:
        raise ValueError(f"No TUDM animation sets found in {source}")
    if unresolved:
        print("TUDM source contains unresolved cache entries, not animation paths: "
              + ", ".join(str(entry) for entry in sorted(unresolved)))
    return result


def generate(mods: Path = MODS, target: Path = TARGET, template: Path = TEMPLATE) -> int:
    files = (wolf_files(mods) | nar_files(mods) | tudm_files(mods, template)
             | fnis_event_files() | fnis_trigger_files(mods))
    files[Path("meta.ini")] = (
        "[General]\ngameName=SkyrimSE\nmodid=0\nversion=1.0\n"
        "installationFile=\nrepository=\n"
        "notes=Generated by tools/upgrade/pandora_patches.py from installed mods.\n"
    ).encode("utf-8")
    changed = 0
    for relative, data in sorted(files.items()):
        path = target / relative
        if path.is_file() and path.read_bytes() == data:
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        pending = path.with_name(path.name + ".tmp")
        pending.write_bytes(data)
        pending.replace(path)
        changed += 1
    # This directory belongs exclusively to the generator, never to a source mod.
    for path in sorted(target.rglob("*"), reverse=True):
        if path.is_file() and path.relative_to(target) not in files:
            path.unlink()
            changed += 1
        elif path.is_dir() and not any(path.iterdir()):
            path.rmdir()
    print(f"{target.name}: {len(files)} files, {changed} changed")
    return changed


if __name__ == "__main__":
    generate()
