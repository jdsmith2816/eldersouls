"""Install the validated Death artifacts into a closed Classic instance."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
import tomllib
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "tools/reconstruct"))
from paths import MO2, WABBAJACK, instance_processes
from build_plugin import OLD_STATUE, STATUES, VIGILANT, Plugin
from verify import verify
from build_marker import MODEL as MARKER_MODEL

PACKS = ROOT / "plugins/elder-souls-death/packs"
PACK_DIR = "SKSE/Plugins/ElderSoulsDeath"
CORE_MOD = "Elder Souls - Death"
# InlineFile entries in the original Elder Souls 1.5.3 archive.
RETAINED_MESHES = {
    "meshes/ElderSoulsDeath/DeathScreen.nif": (
        "6e9b5972-f99b-45f5-9c01-de1b4e16e462",
        "abd2aa59e7122db04ecd1b41de2c5f9837538ae6b1240fc1941c00423a26ec45"),
    "meshes/ElderSoulsDeath/NorRmSmMid01.nif": (
        "83511e88-749a-49ea-9d1e-4a88cb6741e3",
        "5f020c07b466cdeead2560570aed6d38787c2f42c6c202428aae0e7227eb7782"),
}


def pack_mod(pack: str) -> str:
    return CORE_MOD if pack == "core" else CORE_MOD + " - " + pack


def pack_plan() -> list[tuple[Path, str]]:
    if not PACKS.is_dir():
        raise ValueError("Missing realm packs: " + str(PACKS))
    packs = sorted(path for path in PACKS.glob("*.json") if path.is_file())
    if not packs:
        raise ValueError("Missing realm packs: " + str(PACKS))
    return [(path, pack_mod(path.stem) + "/" + PACK_DIR + "/" + path.name) for path in packs]


def retained_plan(stage: Path) -> list[tuple[Path, str]]:
    sources = {relative: stage / "retained" / relative for relative in RETAINED_MESHES}
    missing = [relative for relative, source in sources.items() if not source.is_file()]
    if missing:
        with zipfile.ZipFile(WABBAJACK) as archive:
            for relative in missing:
                source_id, digest = RETAINED_MESHES[relative]
                data = archive.read(source_id)
                if hashlib.sha256(data).hexdigest() != digest:
                    raise ValueError("Original retained mesh differs from its pin: " + relative)
                source = sources[relative]
                source.parent.mkdir(parents=True, exist_ok=True)
                pending = source.with_suffix(".nif.tmp")
                pending.write_bytes(data)
                pending.replace(source)
    for relative, source in sources.items():
        if hashlib.sha256(source.read_bytes()).hexdigest() != RETAINED_MESHES[relative][1]:
            raise ValueError("Staged retained mesh differs from its pin: " + relative)
    return [(source, CORE_MOD + "/" + relative) for relative, source in sources.items()]


def verify_model_plan(plugin: Path, artifacts: list[tuple[Path, str]]) -> None:
    planned = {relative.casefold() for _, relative in artifacts}
    for record in Plugin(plugin).records():
        for tag, data in record.subs:
            if tag not in (b"MODL", b"MOD2", b"MOD3", b"MOD4", b"MOD5"):
                continue
            model = data.rstrip(b"\0").decode("cp1252").replace("\\", "/")
            if model.casefold().startswith("eldersoulsdeath/"):
                destination = CORE_MOD + "/meshes/" + model
                if destination.casefold() not in planned:
                    raise ValueError("Record-referenced mesh is missing from the installer plan: " + model)


def stale_packs(installed: Path, planned: list[str]) -> list[str]:
    directory = installed / PACK_DIR
    if not directory.is_dir():
        return []
    keep = {Path(relative).name for relative in planned}
    return [PACK_DIR + "/" + path.name for path in sorted(directory.glob("*.json")) if path.name not in keep]

def replace_file(source: Path, destination: Path):
    if destination.is_file() and source.read_bytes() == destination.read_bytes():
        return
    with tempfile.NamedTemporaryFile(dir=destination.parent, prefix=destination.name + ".", suffix=".tmp", delete=False) as pending:
        temporary = Path(pending.name)
    try:
        shutil.copyfile(source, temporary)
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)


def plan(stage: Path) -> tuple[list[tuple[Path, str]], list[str]]:
    """Return the staged artifacts with their mod-relative destinations, and the mod-relative files to retire."""
    compiled = json.loads((stage / "compiled/compile.json").read_text())
    overrides = json.loads((ROOT / compiled["override_manifest"]).read_text(encoding="utf-8"))
    script_packs = {row["source"]: row["pack"] for row in overrides["scripts"]}
    artifacts = [(stage / "plugin/Elder Souls - Death.esp", "Elder Souls - Death.esp"),
                 (stage / "menu/eldersouls_training.swf", "interface/eldersouls_training.swf"),
                 (stage / "screen/Interface/ElderSouls/DeathScreen.swf", "interface/ElderSouls/DeathScreen.swf"),
                 (stage / "screen/textures/ElderSoulsDeath/youdied.dds", "textures/ElderSoulsDeath/youdied.dds"),
                 (stage / "marker" / MARKER_MODEL, MARKER_MODEL),
                 (ROOT / "plugins/dist/ElderSoulsDeath/SKSE/Plugins/ElderSoulsDeath.dll", "SKSE/Plugins/ElderSoulsDeath.dll"),
                 (ROOT / "plugins/dist/ElderSoulsDeath/SKSE/Plugins/ElderSoulsDeath.ini", "SKSE/Plugins/ElderSoulsDeath.ini")]
    artifacts = [(source, CORE_MOD + "/" + relative) for source, relative in artifacts]
    artifacts += pack_plan()
    artifacts += retained_plan(stage)
    statue = json.loads((stage / "plugin/plugin.json").read_text())["statue"]
    statue_packs = dict(zip(STATUES, ("lal", "new-beginnings")))
    for name in statue["plugins"]:
        if name not in statue_packs:
            raise ValueError("Unexpected statue plugin: " + name)
        artifacts.append((stage / "plugin" / name, pack_mod(statue_packs[name]) + "/" + name))
    for row in statue["voice"]:
        name = row["path"].split("/")[2]
        owner = next(plugin for plugin in statue_packs if plugin.casefold() == name.casefold())
        artifacts.append((stage / "plugin" / row["path"], pack_mod(statue_packs[owner]) + "/" + row["path"]))
    artifacts.append((stage / "plugin" / VIGILANT, pack_mod("vigilant") + "/" + VIGILANT))
    retired = [OLD_STATUE,
               "sound/voice/elder souls - statue warning.esp/femaleuniqueazura/arthlalcha_esdeathwarncell_00000801_1.fuz",
               "sound/voice/elder souls - statue warning.esp/femaleuniqueazura/arthlalcha_esdeathwarnhere_00000803_1.fuz",
               "sound/voice/elder souls - statue warning.esp/femaleuniqueazura/arthlalcha_esdeathhelgen_00000805_1.fuz",
               "meshes/ElderSoulsDeath/DeathMarker.new.nif",
               "meshes/ElderSoulsDeath/DeathMarker.nif"]
    for name in ("GoldGrantToken", "Immortality", "Resurrection", "Delay"):
        retired += ["Scripts/ElderSouls_Death_" + name + "Script.pex",
                    "Scripts/Source/ElderSouls_Death_" + name + "Script.psc"]
    retired += ["Scripts/DA01PortalofSoulsScript.pex", "Scripts/Source/DA01PortalofSoulsScript.psc"]
    for name in ("TIF__0004C437", "TIF__0004C425", "TIF__0004C428"):
        retired += ["Scripts/" + name + ".pex", "Scripts/Source/" + name + ".psc"]
    retired += [*STATUES, VIGILANT, *(row["path"] for row in statue["voice"])]
    retired = [CORE_MOD + "/" + relative for relative in retired]
    for row in compiled["scripts"]:
        if not isinstance(row.get("ship_source"), bool):
            raise ValueError("compile.json row has no ship_source rule: " + row["source"])
        source = ROOT / row["source"]
        pack = script_packs.get(row["source"], "core")
        if not (PACKS / (pack + ".json")).is_file():
            raise ValueError("Compiled script names an unknown pack: " + pack)
        destination = pack_mod(pack)
        psc = "Scripts/Source/" + source.name
        pex = "Scripts/" + source.stem + ".pex"
        if row["ship_source"]:
            artifacts.append((source, destination + "/" + psc))
        else:
            retired.append(destination + "/" + psc)
        artifacts.append((stage / "compiled" / (source.stem + ".pex"), destination + "/" + pex))
        if pack != "core":
            retired += [CORE_MOD + "/" + psc, CORE_MOD + "/" + pex]
    verify_model_plan(stage / "plugin/Elder Souls - Death.esp", artifacts)
    return artifacts, retired


def install(stage: Path):
    if instance_processes(MO2):
        raise ValueError("Close this MO2 instance and its Skyrim before installing the Death update")
    verify(stage)
    target = MO2 / "mods"
    artifacts, retired = plan(stage)
    core = target / CORE_MOD
    planned = [relative.removeprefix(CORE_MOD + "/") for _, relative in artifacts
               if relative.startswith(CORE_MOD + "/" + PACK_DIR + "/")]
    retired += [CORE_MOD + "/" + relative for relative in stale_packs(core, planned)]
    missing = [str(source) for source, _ in artifacts if not source.is_file()]
    if missing:
        raise ValueError("Missing artifacts: " + ", ".join(missing))
    names = {relative.split("/")[0] for _, relative in artifacts} - {CORE_MOD}
    sys.path.insert(0, str(ROOT / "tools/upgrade"))
    from apply import update_modlist
    manifest = tomllib.loads((ROOT / "tools/upgrade/manifest.toml").read_text(encoding="utf-8"))
    entries = [entry for entry in manifest["mod"] if entry["name"] in names]
    if {entry["name"] for entry in entries} != names:
        raise ValueError("Death pack mods are missing from the upgrade manifest")
    backup = stage / "original"
    for relative in [relative for _, relative in artifacts] + retired:
        old = target / relative
        saved = backup / relative.removeprefix(CORE_MOD + "/")
        if old.is_file() and not saved.exists():
            saved.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(old, saved)
    rows = []
    for source, relative in artifacts:
        packaged = stage / "mods" / relative
        packaged.parent.mkdir(parents=True, exist_ok=True)
        replace_file(source, packaged)
        destination = target / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        replace_file(packaged, destination)
        rows.append({"path": destination.relative_to(ROOT).as_posix(),
                     "sha256": hashlib.sha256(destination.read_bytes()).hexdigest()})
    for relative in retired:
        (target / relative).unlink(missing_ok=True)
        (stage / "mods" / relative).unlink(missing_ok=True)
    for profile in (MO2 / "profiles").iterdir():
        modlist = profile / "modlist.txt"
        if modlist.is_file() and ("+" + CORE_MOD) in modlist.read_text(encoding="utf-8").splitlines():
            update_modlist(modlist, entries, set(), False)
    (stage / "installed.json").write_text(json.dumps({"files": rows, "removed": retired}, indent=2), encoding="utf-8")
    print(f"Installed {len(rows)} artifacts; retired {len(retired)} unused files")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", type=Path, default=ROOT / ".scratch/death-fix")
    args = parser.parse_args()
    install(args.stage.resolve())


if __name__ == "__main__":
    main()
