"""Stage, verify and install Classic FaceGen. Dry-run is the default; CAO only edits scratch copies."""
from __future__ import annotations

import argparse
from configparser import ConfigParser
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "reconstruct"))
from paths import MO2, ORIGINAL, ROOT, instance_processes
from esp_edit import Plugin
from wjlib import BsaReader
sys.path.insert(0, str(Path(__file__).resolve().parent))
from loose import digest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dev"))
from lane import tool_processes

STATE = ROOT / ".scratch/facegen"
OUTPUT = "Elder Souls - FaceGen Output"
LOOSE = "Elder Souls - FaceGen Loose"
BASENAME = "Elder Souls - FaceGen"
MAX_BYTES = 1_960_000_000
TARGET_FILES = ("SynthNPCsWithFaces-targets.json", "FaceGenChildren-targets.json", "FaceGenAstridEnd-targets.json")


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = path.with_suffix(".pending")
    pending.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    pending.replace(path)


def closed():
    if MO2 == ORIGINAL or instance_processes() or tool_processes(MO2):
        raise ValueError("Select the closed Classic instance (not lanes/original); do not close another worker's session")


def collect(sample):
    decisions = json.loads((STATE / "children-decisions.json").read_text())["children"]
    kept = {(r["plugin"].casefold(), r["formId"]): r for r in decisions if r["decision"] == "keep"}
    targets = [r for name in TARGET_FILES for r in json.loads((STATE / name).read_text())]
    trait_file = STATE / "trait-template-chains.json"
    traits = {r["npc"] for r in json.loads(trait_file.read_text())} if trait_file.exists() else set()
    targets = [r for r in targets if r["key"] not in traits]
    if sample:
        targets = [r for r in targets if r["pass"] == "adult" and r["race"] == "ArgonianRace" and r["sex"] == "female"]
    files = []
    missing = []
    for target in targets:
        preserved = kept.get((target["plugin"].casefold(), target["formId"]))
        for kind in ("nif", "dds"):
            src = ROOT / preserved["files"][kind]["path"] if preserved else MO2 / "overwrite" / target[kind]
            if not src.is_file():
                missing.append(target[kind])
                continue
            sha = digest(src)
            if preserved and sha != preserved["files"][kind]["sha256"]:
                raise ValueError(f"Changed preserved child source: {src}")
            if kind == "dds":
                with src.open("rb") as stream:
                    header = stream.read(128)
                if header[:4] != b"DDS " or len(header) < 128:
                    raise ValueError(f"Invalid DDS: {src}")
                if not preserved and struct.unpack_from("<II", header, 12) != (2048, 2048):
                    raise ValueError(f"Generated tint is not 2048 square: {src}")
            else:
                tint = target["dds"].casefold().replace("\\", "/").encode()
                if tint not in src.read_bytes().lower().replace(b"\\", b"/"):
                    raise ValueError(f"NIF references a different tint: {src}")
            files.append({"path": target[kind], "source": src.relative_to(ROOT).as_posix(), "sha256": sha,
                          "bytes": src.stat().st_size, "loose": bool(target["loose"] or preserved), "key": target["key"]})
    if not sample:
        draba = "OCW_Obscure's_CollegeofWinterhold.esp/001C3B8A"
        for prefix, ext in (("meshes/actors/character/facegendata/facegeom", "nif"), ("textures/actors/character/facegendata/facetint", "dds")):
            relative = f"{prefix}/{draba}.{ext}"
            src = MO2 / "mods/Obscure's College of Winterhold - BeastHHBB Patch" / relative
            if not src.is_file():
                missing.append(str(src.relative_to(ROOT)))
            else:
                files.append({"path": relative, "source": src.relative_to(ROOT).as_posix(), "sha256": digest(src),
                              "bytes": src.stat().st_size, "loose": True, "key": "1C3B8A:OCW_Obscure's_CollegeofWinterhold.esp"})
    return files, missing


def configure_cao(stage):
    cao = stage / "CAO"
    if not cao.exists():
        shutil.copytree(MO2 / "tools/CAO", cao)
    profile = cao / "profiles/SSE"
    for filename, updates in {
        "profile.ini": {"BSA": {"maxBsaUncompressedSize": MAX_BYTES - 1_000_000, "bsaEnabled": "true", "bsaGame": 4},
                        "Meshes": {"meshesEnabled": "false"}, "Textures": {"texturesEnabled": "false"}, "Animations": {"animationsEnabled": "false"}},
        "settings.ini": {"General": {"bDryRun": "false", "bDebugLog": "true", "mode": 1, "userPath": (stage / "packed-input").as_posix()},
                         "BSA": {"bBsaExtract": "false", "bBsaCreate": "true", "bBsaDeleteBackup": "false", "bBsaMergeIncomp": "true", "bBsaMergeTexture": "false", "bBsaProcessContent": "false", "bBsaCreateDummies": "true", "bBsaCompress": "true", "bBsaDeleteSource": "false"},
                         "Textures": {"bTexturesNecessary": "false", "bTexturesCompress": "false", "bTexturesMipmaps": "false", "bTexturesResizeSize": "false", "bTexturesResizeRatio": "false"},
                         "Meshes": {"iMeshesOptimizationLevel": 0, "bMeshesHeadparts": "false", "bMeshesResave": "false"}, "Animations": {"bAnimationsOptimization": "false"}}
    }.items():
        path = profile / filename
        cfg = ConfigParser(interpolation=None)
        cfg.optionxform = str
        cfg.read(path)
        for section, values in updates.items():
            if not cfg.has_section(section):
                cfg.add_section(section)
            for key, value in values.items():
                cfg.set(section, key, str(value))
        with path.open("w", encoding="utf-8") as stream:
            cfg.write(stream, space_around_delimiters=False)
    # This is the original 128-byte CAO archive loader, not a reconstruction dummy.
    dummy = ROOT / "MO2/tools/CAO/profiles/SSE/DummyPlugin.esp"
    plugin = Plugin(dummy)
    if plugin.masters != ["Skyrim.esm", "Update.esm"] or list(plugin.records()):
        raise ValueError("Original CAO dummy is not an empty Skyrim/Update loader")
    shutil.copy2(dummy, profile / "DummyPlugin.esp")
    (cao / "profiles/common.ini").write_text("[General]\nprofile=SSE\nnotFirstStart=true\nshowTutorial=false\nbShowAdvancedSettings=false\n", encoding="utf-8")
    return cao / "Cathedral_Assets_Optimizer.exe"


def prepare(stage, files, sample=False):
    previous = stage / "plan.json"
    if previous.exists() and json.loads(previous.read_text())["files"] != files:
        raise ValueError(f"Existing stage has different inputs; choose a fresh --stage: {stage}")
    sizes = [0, 0]
    chunks = [0, 0]
    for row in files:
        if row["loose"]:
            dest = stage / LOOSE / row["path"]
        else:
            kind = int(row["path"].casefold().startswith("textures/"))
            if sizes[kind] + row["bytes"] > MAX_BYTES - 10_000_000:
                chunks[kind] += 1
                sizes[kind] = 0
            if row["bytes"] > MAX_BYTES - 10_000_000:
                raise ValueError(f"Single FaceGen file exceeds archive budget: {row['path']}")
            sizes[kind] += row["bytes"]
            folder = BASENAME + ("0" * chunks[kind])
            dest = stage / "packed-input" / folder / row["path"]
        if not dest.exists() or digest(dest) != row["sha256"]:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / row["source"], dest)
    save(previous, {"instance": MO2.relative_to(ROOT).as_posix(), "sample": sample, "files": files})
    exe = configure_cao(stage)
    print(f"CAO prepared: {exe}\nWorking directory: {exe.parent}\nScratch input: {stage / 'packed-input'}")
    return exe


def verify(stage):
    plan = json.loads((stage / "plan.json").read_text())
    expected = {r["path"].casefold().replace("/", "\\"): r for r in plan["files"] if not r["loose"]}
    found = set()
    archives = []
    for bsa in sorted((stage / "packed-input").rglob("*.bsa")):
        if bsa.stat().st_size >= MAX_BYTES:
            raise ValueError(f"BSA exceeds 1.96 GB: {bsa}")
        reader = BsaReader(bsa)
        try:
            if reader.version != 105:
                raise ValueError(f"Not an SSE BSA: {bsa}")
            for name in reader.files:
                if name not in expected or name in found:
                    raise ValueError(f"Unexpected/duplicate packed file {name}")
                if hashlib.sha256(reader.read(name)).hexdigest() != expected[name]["sha256"]:
                    raise ValueError(f"CAO changed FaceGen bytes: {name}")
                if name.startswith("textures\\") != (" - textures" in bsa.stem.casefold()):
                    raise ValueError(f"Meshes/textures are not separated: {bsa}")
                found.add(name)
            archives.append({"name": bsa.name, "path": bsa.relative_to(stage).as_posix(), "bytes": bsa.stat().st_size, "files": len(reader.files), "sha256": digest(bsa)})
        finally:
            reader.close()
    if found != set(expected):
        raise ValueError(f"CAO archives are incomplete: {len(set(expected) - found)} missing files")
    for row in plan["files"]:
        if row["loose"] and digest(stage / LOOSE / row["path"]) != row["sha256"]:
            raise ValueError(f"Loose staged file changed: {row['path']}")
    save(stage / "verified.json", {"archives": archives, "pairs": len(plan["files"]) // 2,
                                   "loosePairs": sum(r["loose"] for r in plan["files"]) // 2})
    return plan, archives


def install(stage):
    closed()
    plan, archives = verify(stage)
    if plan["instance"] != MO2.relative_to(ROOT).as_posix():
        raise ValueError("Stage belongs to another instance")
    if plan.get("sample", True):
        raise ValueError("A sample or unversioned plan cannot be installed")
    # Light-flagged empty loaders still load their BSAs and take no full plugin slot.
    dummy = bytearray((stage / "CAO/profiles/SSE/DummyPlugin.esp").read_bytes())
    dummy[8:12] = (int.from_bytes(dummy[8:12], "little") | 0x200).to_bytes(4, "little")
    loaders = set()
    for archive in archives:
        stem = Path(archive["name"]).stem
        loaders.add(stem.split(" - Textures")[0] + ".esp")
    for name in (OUTPUT, LOOSE):
        target = MO2 / "mods" / name
        backup = stage / "prior-install" / name
        if target.exists() and not backup.exists():
            backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(target, backup)
        target.mkdir(parents=True, exist_ok=True)
        accepted = {a["name"] for a in archives} | loaders if name == OUTPUT else {r["path"].casefold() for r in plan["files"] if r["loose"]}
        for path in target.rglob("*"):
            if path.is_file() and path.name != "meta.ini" and path.relative_to(target).as_posix().casefold() not in {a.casefold() for a in accepted}:
                if name != OUTPUT or path.suffix.casefold() not in {".esp", ".bsa"} or not path.name.startswith(BASENAME):
                    raise ValueError(f"Unmanaged old output requires review, retained in {backup}: {path}")
                path.unlink()
        if name == OUTPUT:
            for archive in archives:
                shutil.copy2(stage / archive["path"], target / archive["name"])
            for loader in loaders:
                (target / loader).write_bytes(dummy)
        else:
            shutil.copytree(stage / LOOSE, target, dirs_exist_ok=True)
        (target / "meta.ini").write_text("[General]\nversion=1.0\ncomments=Classic FaceGen generated from audited winning records\n", encoding="utf-8")
    # Loose FaceGen beats BSA contents in game, so other mods' loose pairs won over the
    # archived output in 1.5.3 as well. Keep them: removing them changes visible faces.
    hidden_index = STATE / "hidden" / MO2.relative_to(ROOT) / "manifest.json"
    hidden = json.loads(hidden_index.read_text()) if hidden_index.exists() else {}
    if hidden.get("status") == "hidden":
        subprocess.run([sys.executable, str(Path(__file__).with_name("loose.py")), "restore"], check=True)
    for profile in (MO2 / "profiles").iterdir():
        modlist = profile / "modlist.txt"
        backup = stage / "prior-profiles" / profile.name
        if not backup.exists():
            backup.mkdir(parents=True)
            for filename in ("modlist.txt", "plugins.txt", "loadorder.txt"):
                shutil.copy2(profile / filename, backup / filename)
        if not modlist.exists():
            continue
        lines = modlist.read_text(encoding="utf-8-sig").splitlines()
        lines = [line for line in lines if line[1:] != LOOSE]
        index = next(i for i, line in enumerate(lines) if line[1:] == OUTPUT)
        lines.insert(index, "+" + LOOSE)
        lines = ["+" + OUTPUT if line[1:] == OUTPUT else line for line in lines]
        modlist.write_text("\n".join(lines) + "\n", encoding="utf-8")
        for filename in ("plugins.txt", "loadorder.txt"):
            path = profile / filename
            lines = [line for line in path.read_text(encoding="utf-8-sig").splitlines()
                     if not line.lstrip("*").startswith(BASENAME)]
            lines.extend(("*" if filename == "plugins.txt" else "") + name for name in sorted(loaders))
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    for row in plan["files"]:
        source = MO2 / "overwrite" / row["path"]
        if source.is_file():
            if digest(source) != row["sha256"]:
                raise ValueError(f"Overwrite changed after staging: {source}")
            retained = stage / "consumed-overwrite" / row["path"]
            retained.parent.mkdir(parents=True, exist_ok=True)
            if not retained.exists():
                shutil.copy2(source, retained)
            source.unlink()
    save(stage / "installed.json", {"archives": archives, "loaders": sorted(loaders)})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", type=Path, default=STATE / "packaging")
    parser.add_argument("--sample-argonian-female", action="store_true", help="scratch-only 43-pair packing exercise")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--prepare", action="store_true")
    action.add_argument("--verify", action="store_true")
    action.add_argument("--install", action="store_true")
    action.add_argument("--dry-run", action="store_true")
    action.add_argument("--open-cao", action="store_true", help="open the isolated configured GUI; press Run once to pack all parts")
    args = parser.parse_args()
    stage = args.stage.resolve()
    if not stage.is_relative_to(STATE.resolve()):
        raise ValueError("Packaging stage must be under .scratch/facegen")
    if args.install:
        if args.sample_argonian_female:
            raise ValueError("The sample must never be installed")
        install(stage)
    elif args.verify:
        print(json.dumps(verify(stage)[1], indent=2))
    elif args.open_cao:
        exe = stage / "CAO/Cathedral_Assets_Optimizer.exe"
        if not (stage / "plan.json").is_file() or not exe.is_file():
            raise ValueError("Prepare the scratch stage before opening CAO")
        startup = subprocess.STARTUPINFO()
        startup.dwFlags = subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = 7
        process = subprocess.Popen([str(exe)], cwd=exe.parent, startupinfo=startup,
                                   creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)
        print(f"Opened isolated CAO PID {process.pid}; one background Run packs {stage / 'packed-input'}")
    else:
        files, missing = collect(args.sample_argonian_female)
        print(json.dumps({"pairs": len(files) // 2, "loosePairs": sum(r["loose"] for r in files) // 2,
                          "sourceBytes": sum(r["bytes"] for r in files), "missing": missing}, indent=2))
        if args.prepare:
            if missing:
                raise ValueError("Missing expected FaceGen; stage not prepared")
            if not args.sample_argonian_female:
                closed()
            prepare(stage, files, args.sample_argonian_female)


if __name__ == "__main__":
    main()
