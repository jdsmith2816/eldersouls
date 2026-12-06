"""Package installed Death mods with committed source and dependency licenses."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib

import package_assets as package
import package_native as native

CORE = "Elder Souls - Death"
NATIVE = native.Plugin(
    target="elder-souls-death", dll="ElderSoulsDeath.dll", name=CORE,
    source_paths=(native.OWN_LICENSE, ".gitmodules", "plugins/elder-souls-death", "plugins/common",
                  "plugins/cmake", "plugins/CMakeLists.txt", "plugins/CMakePresets.json",
                  "plugins/build.cmd", "plugins/vcpkg.json", "plugins/vcpkg-configuration.json", "tools"),
    build_inputs=(native.OWN_LICENSE, "plugins/elder-souls-death/src", "plugins/elder-souls-death/scripts",
                  "plugins/elder-souls-death/packs", "plugins/elder-souls-death/tools",
                  "plugins/elder-souls-death/CMakeLists.txt", "plugins/elder-souls-death/ElderSoulsDeath.ini",
                  "plugins/common", "plugins/cmake", "plugins/CMakeLists.txt", "plugins/CMakePresets.json",
                  "plugins/vcpkg.json", "plugins/vcpkg-configuration.json", "tools/recreate/death"),
    build_instructions="See plugins/elder-souls-death/README.md and tools/recreate/death/README.md.\n"
                       "Build only the elder-souls-death CMake target with ES_DEATH_DIAGNOSTICS=OFF.\n",
    required_cache=("ES_DEATH_DIAGNOSTICS:BOOL=OFF",))
NOTICE = native.CONTENT_NOTICE + "See the realm pack JSON for input mods and the core archive's SOURCE.zip for build recipes.\n"


def verify_installed(root: Path, instance: Path, stage: Path, artifacts: list[tuple[Path, str]],
                     assets: list[package.Asset]) -> dict:
    receipt = json.loads((stage / "installed.json").read_text(encoding="utf-8"))
    recorded = {row["path"].casefold(): row["sha256"] for row in receipt["files"]}
    planned = {relative.casefold(): source for source, relative in artifacts}
    checked = []
    for asset in assets:
        for path in package.files_for(asset.source):
            relative = path.relative_to(instance / "mods").as_posix()
            if relative.casefold() not in planned:
                raise ValueError("Installed file is not in the installer plan: " + relative)
            digest = package.sha256(path)
            key = path.relative_to(root).as_posix().casefold()
            if recorded.get(key) != digest or package.sha256(planned[relative.casefold()]) != digest:
                raise ValueError("Installed file differs from installer source or receipt: " + relative)
            if path.suffix.casefold() == ".hkx":
                raise ValueError("Never-host animation in Death asset: " + relative)
            if path.suffix.casefold() == ".esp" and b"RECONSTRUCTION DUMMY" in path.read_bytes():
                raise ValueError("Reconstruction dummy in Death asset: " + relative)
            checked.append({"path": key, "sha256": digest})
        expected = {relative for relative in planned if relative.startswith(asset.name.casefold() + "/")
                    and Path(relative).name != "meta.ini"}
        actual = {path.relative_to(instance / "mods").as_posix().casefold()
                  for path in package.files_for(asset.source)}
        if expected != actual:
            raise ValueError("Installed Death mod differs from its complete installer plan: " + asset.name)
    return {"receipt_sha256": package.sha256(stage / "installed.json"), "files": checked}


def pack(instance: Path, stage: Path, commit: str, tag: str, out: Path, budget: int,
         stage_downloads: bool) -> dict:
    root = package.ROOT
    sha = native.committed_build(root, commit, NATIVE)
    assets = [asset for asset in package.assets_for(instance, False)
              if asset.name == CORE or asset.name.startswith(CORE + " - ")]
    enabled = {line[1:] for line in (instance / "profiles/1. Elder Souls/modlist.txt").read_text(encoding="utf-8-sig").splitlines()
               if line.startswith("+" + CORE)}
    if CORE in enabled and not any(asset.name == CORE for asset in assets):
        assets.insert(0, package.Asset(CORE, instance / "mods" / CORE, "host-authored"))
    excluded = package.host_exclusions(tomllib.loads((root / "tools/upgrade/manifest.toml").read_text(encoding="utf-8")))
    if {asset.name for asset in assets} != {name for name in enabled if name.casefold() not in excluded}:
        raise ValueError("Not every enabled Death mod has an approved release asset policy")
    out.mkdir(parents=True, exist_ok=True)
    subprocess.run([sys.executable, str(root / "tools/recreate/death/verify.py"), "--stage", str(stage)], check=True)
    sys.path.insert(0, str(root / "tools/recreate/death"))
    from install import plan
    artifacts, _ = plan(stage)
    verification = verify_installed(root, instance, stage, artifacts, assets)
    notices, evidence = native.dependency_notices(root, root / "plugins/build", NATIVE)
    built_dll = root / "plugins/build/elder-souls-death/ElderSoulsDeath.dll"
    installed_dll = instance / "mods" / CORE / "SKSE/Plugins/ElderSoulsDeath.dll"
    if package.sha256(built_dll) != package.sha256(installed_dll):
        raise ValueError("Installed DLL differs from the build used for dependency/license evidence")
    source, common_archive = native.corresponding_source(root, sha, tag, out, evidence, NATIVE)
    archives = []
    verified_hashes = {row["path"]: row["sha256"] for row in verification["files"]}
    with tempfile.TemporaryDirectory(prefix="death-license-", dir=out) as temporary:
        for asset in assets:
            staged = Path(temporary) / asset.name
            staged.mkdir()
            for path in package.files_for(asset.source):
                destination = staged / path.relative_to(asset.source)
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, destination)
                key = path.relative_to(root).as_posix().casefold()
                if package.sha256(destination) != verified_hashes[key]:
                    raise ValueError("Installed file changed while staging: " + str(path))
            (staged / "NOTICE").write_text(NOTICE, encoding="utf-8")
            (staged / "LICENSE").write_text((root / native.OWN_LICENSE).read_text(), encoding="utf-8")
            if any(path.suffix.casefold() == ".dll" for path in package.files_for(staged)):
                native.add_license_files(staged, root, notices, source)
            packed_asset = package.Asset(asset.name, staged, asset.policy)
            parts = package.partition(package.files_for(staged), budget)
            if len(parts) != 1:
                raise ValueError("Death mod must fit in one licensed archive: " + asset.name)
            row = package.pack_part(packed_asset, parts[0], 1, out, tag, budget)
            row["source"] = str(asset.source)
            archives.append(row)
    if verify_installed(root, instance, stage, artifacts, assets) != verification:
        raise ValueError("Installed Death payload changed during packaging")
    native.committed_build(root, sha, NATIVE)
    result = {"schema": 1, "tag": tag, "commit": sha, "verify_gate": "passed",
              "installed": verification, "never_host_excluded": sorted(excluded), "archives": archives,
              "commonlib_source": {"file": common_archive.name, "sha256": package.sha256(common_archive),
                                   "bytes": common_archive.stat().st_size,
                                   "url": f"https://github.com/jdsmith2816/eldersouls/releases/download/{tag}/{common_archive.name}"}}
    (out / "manifest.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    if stage_downloads:
        for row in archives:
            for suffix in ("", ".meta"):
                shutil.copyfile(out / (row["file"] + suffix), package.DOWNLOADS / (row["file"] + suffix))
    return result
