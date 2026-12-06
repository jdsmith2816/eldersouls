"""Install the validated Death artifacts into a closed Classic instance."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "tools/reconstruct"))
from paths import MO2, instance_processes
from build_plugin import OLD_STATUE, STATUES, VIGILANT
from verify import verify

PACKS = ROOT / "plugins/elder-souls-death/packs"
PACK_DIR = "SKSE/Plugins/ElderSoulsDeath"


def pack_plan() -> list[tuple[Path, str]]:
    if not PACKS.is_dir():
        raise ValueError("Missing realm packs: " + str(PACKS))
    packs = sorted(path for path in PACKS.glob("*.json") if path.is_file())
    if not packs:
        raise ValueError("Missing realm packs: " + str(PACKS))
    return [(path, PACK_DIR + "/" + path.name) for path in packs]


def stale_packs(installed: Path, planned: list[str]) -> list[str]:
    directory = installed / PACK_DIR
    if not directory.is_dir():
        return []
    keep = {Path(relative).name for relative in planned}
    return [PACK_DIR + "/" + path.name for path in sorted(directory.glob("*.json")) if path.name not in keep]

def replace_file(source: Path, destination: Path):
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
    artifacts = [(stage / "plugin/Elder Souls - Death.esp", "Elder Souls - Death.esp"),
                 (stage / "menu/eldersouls_training.swf", "interface/eldersouls_training.swf"),
                 (stage / "screen/Interface/ElderSouls/DeathScreen.swf", "interface/ElderSouls/DeathScreen.swf"),
                 (stage / "screen/textures/ElderSoulsDeath/youdied.dds", "textures/ElderSoulsDeath/youdied.dds"),
                 (ROOT / "plugins/dist/ElderSoulsDeath/SKSE/Plugins/ElderSoulsDeath.dll", "SKSE/Plugins/ElderSoulsDeath.dll"),
                 (ROOT / "plugins/dist/ElderSoulsDeath/SKSE/Plugins/ElderSoulsDeath.ini", "SKSE/Plugins/ElderSoulsDeath.ini")]
    artifacts += pack_plan()
    # The Statue of Mara's warning plugins and their silent voice files ship in the same mod.
    statue = json.loads((stage / "plugin/plugin.json").read_text())["statue"]
    for name in statue["plugins"]:
        if name not in STATUES:
            raise ValueError("Unexpected statue plugin: " + name)
        artifacts.append((stage / "plugin" / name, name))
    artifacts += [(stage / "plugin" / row["path"], row["path"]) for row in statue["voice"]]
    artifacts.append((stage / "plugin" / VIGILANT, VIGILANT))
    retired = [OLD_STATUE,
               "sound/voice/elder souls - statue warning.esp/femaleuniqueazura/arthlalcha_esdeathwarncell_00000801_1.fuz",
               "sound/voice/elder souls - statue warning.esp/femaleuniqueazura/arthlalcha_esdeathwarnhere_00000803_1.fuz",
               "sound/voice/elder souls - statue warning.esp/femaleuniqueazura/arthlalcha_esdeathhelgen_00000805_1.fuz",
               "meshes/ElderSoulsDeath/DeathMarker.new.nif"]
    for name in ("GoldGrantToken", "Immortality", "Resurrection", "Delay"):
        retired += ["Scripts/ElderSouls_Death_" + name + "Script.pex",
                    "Scripts/Source/ElderSouls_Death_" + name + "Script.psc"]
    retired += ["Scripts/DA01PortalofSoulsScript.pex", "Scripts/Source/DA01PortalofSoulsScript.psc"]
    for name in ("TIF__0004C437", "TIF__0004C425", "TIF__0004C428"):
        retired += ["Scripts/" + name + ".pex", "Scripts/Source/" + name + ".psc"]
    for row in compiled["scripts"]:
        if not isinstance(row.get("ship_source"), bool):
            raise ValueError("compile.json row has no ship_source rule: " + row["source"])
        source = ROOT / row["source"]
        if row["ship_source"]:
            artifacts.append((source, "Scripts/Source/" + source.name))
        else:
            retired.append("Scripts/Source/" + source.name)
        artifacts.append((stage / "compiled" / (source.stem + ".pex"), "Scripts/" + source.stem + ".pex"))
    return artifacts, retired


def install(stage: Path):
    if instance_processes(MO2):
        raise ValueError("Close this MO2 instance and its Skyrim before installing the Death update")
    verify(stage)
    target = MO2 / "mods/Elder Souls - Death"
    artifacts, retired = plan(stage)
    retired += stale_packs(target, [relative for _, relative in artifacts if relative.startswith(PACK_DIR + "/")])
    missing = [str(source) for source, _ in artifacts if not source.is_file()]
    if missing:
        raise ValueError("Missing artifacts: " + ", ".join(missing))
    backup = stage / "original"
    for relative in [relative for _, relative in artifacts] + retired:
        old = target / relative
        saved = backup / relative
        if old.is_file() and not saved.exists():
            saved.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(old, saved)
    rows = []
    for source, relative in artifacts:
        destination = target / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.suffix.casefold() != ".ini" or not destination.exists():
            replace_file(source, destination)
        rows.append({"path": destination.relative_to(ROOT).as_posix(),
                     "sha256": hashlib.sha256(destination.read_bytes()).hexdigest()})
    for relative in retired:
        (target / relative).unlink(missing_ok=True)
    (stage / "installed.json").write_text(json.dumps({"files": rows, "removed": retired}, indent=2), encoding="utf-8")
    print(f"Installed {len(rows)} artifacts; retired {len(retired)} unused files")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", type=Path, default=ROOT / ".scratch/death-fix")
    args = parser.parse_args()
    install(args.stage.resolve())


if __name__ == "__main__":
    main()
