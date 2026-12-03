"""Generate Classic's Pandora compatibility overlay from installed mod files.

Run: python tools/upgrade/pandora_patches.py
Does not launch Pandora, change profiles, or modify the source mods.
"""
from __future__ import annotations

import re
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
    files = wolf_files(mods) | nar_files(mods) | tudm_files(mods, template)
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
