"""Build Classic's RoM backport in scratch. Never writes to an installed instance."""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools/reconstruct"))
from esp_edit import Group, Plugin
from script_edits import build_scripts
from verify import verify
from mechanics_check import check

ARCHIVE = "Reliquary of Myth - Artifacts of Skyrim-31612-4-8-3-1743090878.7z"
SHA256 = "832475c7a7cc1e8989eb81a565a2ee789f693c5c758026cdc305a2cab5bc3dc6"
MOD = "Reliquary of Myth - Artifact Overhaul"
SELECTION = {
    "Reliquary of Myth.esp": "01 ROM - Core Files",
    "RoM - Dragon Priest Masks Pack.esp": "01 ROM - DPM Files",
    "optional/RoM - ISC Patch.esp": "02 ROM - ISC Patch",
    "optional/RoM - Wintersun Patch.esp": "02 ROM - WIN Patch",
    "optional/RoM - WMA Patch.esp": "02 ROM - WMA DPM Patch",
}
VISUAL = {s.encode() for s in "OBND MODL MOD2 MOD3 MOD4 MOD5 MODT MO2T MO3T MO4T MODS MO2S MO3S MO4S ICON MICO ICO2 MIC2 MODD MODF MODC MODB".split()}
LATEST_TYPES = {"HDPT", "STAT", "ARTO", "IPDS", "EFSH", "NAVI"}
LATEST_QUESTS = {0x0403832D, 0x0468CA44, 0x040C0F19, 0x043FF7FA}
SKIP_REMOVED = {"SMBN", "SMQN", "GLOB"}


def run(command, **kwargs):
    subprocess.run([str(x) for x in command], check=True, **kwargs)


def reconcile(original: Path, latest: Path, destination: Path):
    old, new = Plugin(original), Plugin(latest)
    if original.parent.name == "optional":
        # Keep the list's integration record set. New ISC records reference an
        # unrelated ISC version; new WMA perks implement post-3.8 mechanics.
        new = Plugin(original)
    elif old.masters != new.masters:
        raise ValueError(f"Artifact master table changed: {latest}")
    previous = {r.fid: r for r in old.records()}
    current = {r.fid: r for r in new.records()}
    is_core = latest.name == "Reliquary of Myth.esp"
    if is_core:
        removed = {key for key, r in current.items() if key not in previous and
                   (r.type in {"DIAL", "INFO", "DLBR", "DLVW"} or
                    (key >> 24 < len(new.masters) and r.type not in {"KYWD", "GLOB", "EFSH", "PERK"}))}
        def remove(nodes):
            nodes[:] = [n for n in nodes if isinstance(n, Group) or n.fid not in removed]
            for n in nodes:
                if isinstance(n, Group):
                    remove(n.children)
        remove(new.nodes)
        current = {r.fid: r for r in new.records()}
    for fid, reference in previous.items():
        target = current.get(fid)
        if target is None:
            if reference.type in SKIP_REMOVED or reference.text(b"EDID") == "CRFExemptArtifactKeyword":
                continue
            group = next(n for n in new.nodes if isinstance(n, Group) and n.header[8:12] == reference.type.encode())
            group.children.append(copy.deepcopy(reference))
            continue
        if target.flags != reference.flags:
            target.dirty = True
        target.flags = reference.flags
        target.raw = target.raw[:8] + struct.pack("<I", reference.flags) + target.raw[12:]
        if reference.type in LATEST_TYPES | {"SMBN"} or fid in LATEST_QUESTS or reference.type == "RACE":
            continue
        tags = VISUAL | {b"VMAD"}
        # Use the old mechanical fields and the author's current models and bounds.
        target.subs = [(t, d) for t, d in reference.subs if t not in tags] + [(t, d) for t, d in target.subs if t in tags]
        if reference.type == "ARMA":
            # ARMA MODL is AdditionalRaces, after the models, not a model path.
            target.subs = [(t, d) for t, d in target.subs if t != b"MODL"]
            target.subs.extend((t, d) for t, d in reference.subs if t == b"MODL")
        target.dirty = True
    # Restored records can change the record count in the TES4 header.
    hedr = bytearray(new.header.get(b"HEDR"))
    struct.pack_into("<I", hedr, 4, sum(1 for _ in new.records()))
    new.header.set(b"HEDR", bytes(hedr))
    destination.parent.mkdir(parents=True, exist_ok=True)
    new.save(destination)


def providers(instance: Path):
    mods = [line[1:] for line in (instance / "profiles/1. Elder Souls/modlist.txt").read_text(encoding="utf-8-sig").splitlines() if line.startswith("+")]
    found = {}
    for mod in mods:
        for p in (instance / "mods" / mod).glob("*"):
            if p.suffix.lower() in {".esp", ".esm", ".esl"}:
                found.setdefault(p.name.lower(), p)
    for p in (instance / "Stock Game/Data").glob("*"):
        if p.suffix.lower() in {".esp", ".esm", ".esl"}:
            found.setdefault(p.name.lower(), p)
    order = ["Skyrim.esm", "Update.esm", "Dawnguard.esm", "HearthFires.esm", "Dragonborn.esm"]
    order += [line[1:] for line in (instance / "profiles/1. Elder Souls/plugins.txt").read_text(encoding="utf-8-sig").splitlines() if line.startswith("*")]
    result = [found[name.lower()] for name in dict.fromkeys(order) if name.lower() in found]
    result.extend(p for name, p in found.items() if p not in result)
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--instance", type=Path, default=ROOT / "MO2")
    ap.add_argument("--archive", type=Path, default=ROOT / "MO2/downloads" / ARCHIVE)
    ap.add_argument("--out", type=Path, default=ROOT / ".scratch/groupb/rom/out")
    ap.add_argument("--extracted", type=Path, help="Reuse an extracted copy of the hash-checked archive")
    ap.add_argument("--original", type=Path, help="Read-only installed 3.8.0 mod folder")
    ap.add_argument("--general-patch", type=Path, help="Current General Patch from the ordered scratch pass")
    ap.add_argument("--synthesis", type=Path, help="Current Synthesis plugin from the ordered scratch pass")
    ap.add_argument("--compiler", type=Path, default=ROOT / "lanes/original/Stock Game/Papyrus Compiler/PapyrusCompiler.exe")
    ap.add_argument("--imports", type=Path, default=ROOT / "lanes/original/Stock Game/Data/Scripts/Source")
    args = ap.parse_args()
    args.instance, args.out = args.instance.resolve(), args.out.resolve()
    if not args.out.is_relative_to(ROOT / ".scratch"):
        ap.error("--out must be below the repository's .scratch directory")
    if hashlib.sha256(args.archive.read_bytes()).hexdigest() != SHA256:
        raise ValueError("Not the selected Nexus 31612 file 610458 archive")
    meta = args.archive.with_name(args.archive.name + ".meta")
    if not meta.exists() or "fileID=610458" not in meta.read_text(encoding="utf-8-sig"):
        raise ValueError("Archive needs its Wabbajack Nexus .meta for file 610458")
    work = args.out.parent
    evidence = work / "verification"
    evidence.mkdir(parents=True, exist_ok=True)
    extracted = args.extracted or work / "archive"
    if args.extracted is None:
        extracted.mkdir(parents=True, exist_ok=True)
        run(["7z", "x", args.archive, "-y", f"-o{extracted}"], stdout=subprocess.DEVNULL)
    original = args.original or args.instance / "mods" / MOD
    target = args.out / MOD
    target.mkdir(parents=True, exist_ok=True)
    plan = []
    for relative, source in SELECTION.items():
        fresh = extracted / source / Path(relative).name
        intermediate = work / "records" / relative
        reconcile(original / relative, fresh, intermediate)
        plan.append(dict(kind="artifact", input=str(intermediate), original=str(original / relative), latest=str(fresh), output=str(target / relative)))
    for group, basename in [("01 ROM - Core Files", "Reliquary of Myth"), ("01 ROM - DPM Files", "RoM - Dragon Priest Masks Pack")]:
        for suffix in [".bsa", " - Textures.bsa"]:
            shutil.copyfile(extracted / group / (basename + suffix), target / (basename + suffix))
    for source, basename in [("02 ROM - SPID Patch", "Reliquary of Myth"), ("02 ROM - SPID DPM Patch", "RoM - Dragon Priest Masks Pack")]:
        text = (extracted / source / (basename + "_DISTR.ini")).read_text(encoding="utf-8-sig")
        if basename == "Reliquary of Myth":
            text += "\n;Classic retains the original NPC rune-limit perk.\nPerk = 0x696C56~Reliquary of Myth.esp|ActorTypeNPC|NONE|NONE|NONE|NONE|100\n"
        (target / (basename + "_DISTR.ini")).write_text(text, encoding="utf-8")
    # These selected visual files come from the new author's archive, not the deleted archive.
    for p in (extracted / "02 ROM - REB Patch").rglob("*.nif"):
        dest = target / p.relative_to(extracted / "02 ROM - REB Patch")
        if p.name not in {"reliquary_weapon_1stpersonebonyblade1h.nif", "reliquary_weapon_ebonyblade1h.nif"}:
            dest.unlink(missing_ok=True)
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(p, dest)
    active = providers(args.instance)
    for kind, name in [("general", "Elder Souls - General Patch.esp"), ("synthesis", "Synthesis.esp")]:
        override = args.general_patch if kind == "general" else args.synthesis
        path = override or next(p for p in active if p.name == name)
        plan.append(dict(kind=kind, input=str(path), original=str(path), latest=str(path), output=str(args.out / "Elder Souls - Patches" / name)))
    payload = dict(plugins=plan, providers=[str(p) for p in active], evidence=str(evidence))
    planfile = work / "plan.json"
    planfile.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    build_scripts(ROOT, extracted, target, work, args.compiler, args.imports)
    run(["dotnet", "run", "--project", ROOT / "tools/fix/rom/RomBackport", "--", planfile])
    verify(work, args.instance, args.compiler.parent / "PapyrusAssembler.exe", args.out)
    check(work, original, args.out)
    (work / "outputs.json").write_text(json.dumps([
        dict(path=str(p.relative_to(args.out)).replace("\\", "/"), sha256=hashlib.sha256(p.read_bytes()).hexdigest())
        for p in sorted(args.out.rglob("*")) if p.is_file()], indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
