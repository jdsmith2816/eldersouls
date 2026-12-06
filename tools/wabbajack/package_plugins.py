"""Package built Classic native plugins with licenses and corresponding source."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import tempfile

import package_assets as package
import package_native as native


def specification(target: str, dll: str, name: str, licenses: tuple[str, ...] = ()) -> native.Plugin:
    shared = (native.OWN_LICENSE, ".gitmodules", "plugins/common", "plugins/cmake",
              "plugins/CMakeLists.txt", "plugins/CMakePresets.json", "plugins/vcpkg.json",
              "plugins/vcpkg-configuration.json")
    return native.Plugin(
        target=target, dll=dll, name=name,
        source_paths=(*shared, "plugins/" + target),
        build_inputs=(*shared, "plugins/" + target),
        build_instructions=(f"See plugins/{target}/README.md. From an x64 Visual Studio developer prompt:\n"
                            "cmake -S plugins --preset release\n"
                            f"cmake --build plugins/build --target {target}\n"
                            f"cmake --install plugins/build/{target} --prefix plugins/dist\n"),
        third_party_licenses=licenses)


PLUGINS = {row.target: row for row in (
    specification("better-stealing", "BetterStealing.dll", "Better Stealing (Recreation)"),
    specification("gameplay-tweaks", "GamePlayTweaks.dll", "Gameplay Tweaks (Recreation)"),
    specification("miscfix", "MiscFix.dll", "MiscFix (Recreation)"),
    specification("simple-lockon", "SimpleLockOn.dll", "Simple Lock-On (Recreation)"),
    specification("spell-perk-item-distributor", "po3_SpellPerkItemDistributor.dll",
                  "Spell Perk Item Distributor (1.6.1170)", ("plugins/spell-perk-item-distributor/LICENSE",)),
    specification("stagger-direction-fix", "MaxsuStaggerDirFix.dll", "Stagger Direction Fix (Recreation)"),
    specification("water-material-fix", "ElderSoulsWaterMaterialFix.dll", "Elder Souls - Water Material Fix"),
    specification("zxlice-backstab-parry", "zxlice backstab and parry.dll", "zxlice BackStab and Parry (Recreation)"),
    specification("zxlice-hitstop", "zxlice hitstop.dll", "zxlice hitStop (Recreation)"),
)}


def verify_installed(root: Path, instance: Path, plugin: native.Plugin) -> dict[str, str]:
    installed = instance / "mods" / plugin.name
    files = {path.relative_to(installed).as_posix(): package.sha256(path)
             for path in package.files_for(installed)}
    dll = "SKSE/Plugins/" + plugin.dll
    if dll not in files:
        raise ValueError("Missing installed native DLL: " + dll)
    if package.sha256(root / "plugins/build" / plugin.target / plugin.dll) != files[dll]:
        raise ValueError("Installed DLL differs from its native build: " + plugin.name)
    if {name for name in files if name.casefold().endswith(".dll")} != {dll}:
        raise ValueError("Unexpected native DLL in installed mod: " + plugin.name)
    return files


def pack(instance: Path, commit: str, tag: str, out: Path, plugin: native.Plugin,
         budget: int = package.DEFAULT_BUDGET, stage_downloads: bool = False) -> dict:
    root = package.ROOT
    sha = native.committed_build(root, commit, plugin)
    verification = verify_installed(root, instance, plugin)
    out.mkdir(parents=True, exist_ok=True)
    notices, evidence = native.dependency_notices(root, root / "plugins/build", plugin)
    source, common_archive = native.corresponding_source(root, sha, tag, out, evidence, plugin)
    installed = instance / "mods" / plugin.name
    with tempfile.TemporaryDirectory(prefix="native-license-", dir=out) as temporary:
        staged = Path(temporary) / plugin.name
        staged.mkdir()
        for relative, expected in verification.items():
            destination = staged / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(installed / relative, destination)
            if package.sha256(destination) != expected:
                raise ValueError("Installed native payload changed while staging: " + relative)
        (staged / "NOTICE").write_text(native.CONTENT_NOTICE, encoding="utf-8")
        native.add_license_files(staged, root, notices, source)
        files = package.files_for(staged)
        if len(package.partition(files, budget)) != 1:
            raise ValueError("The licensed native mod must fit in one archive")
        row = package.pack_part(package.Asset(plugin.name, staged, "host-authored"), files, 1, out, tag, budget)
        row["source"] = str(installed)
    if verify_installed(root, instance, plugin) != verification:
        raise ValueError("Installed native payload changed during packaging")
    native.committed_build(root, sha, plugin)
    result = {"schema": 1, "tag": tag, "commit": sha, "verify_gate": "passed", "installed": verification,
              "archives": [row], "commonlib_source": {"file": common_archive.name,
              "sha256": package.sha256(common_archive), "bytes": common_archive.stat().st_size,
              "url": f"https://github.com/jdsmith2816/eldersouls/releases/download/{tag}/{common_archive.name}"}}
    (out / "manifest.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    if stage_downloads:
        downloads = instance / "downloads"
        downloads.mkdir(parents=True, exist_ok=True)
        for suffix in ("", ".meta"):
            shutil.copyfile(out / (row["file"] + suffix), downloads / (row["file"] + suffix))
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plugin", choices=sorted(PLUGINS), action="append", required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--output-dir", type=Path, default=package.OUTPUTS / "wabbajack output/assets-native")
    parser.add_argument("--stage-downloads", action="store_true")
    args = parser.parse_args()
    out = args.output_dir.resolve()
    if out.is_relative_to(package.MO2.resolve()):
        parser.error("Output must stay outside the instance")
    results = [pack(package.MO2, args.source_commit, args.tag, out / target, PLUGINS[target],
                    stage_downloads=args.stage_downloads) for target in dict.fromkeys(args.plugin)]
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
