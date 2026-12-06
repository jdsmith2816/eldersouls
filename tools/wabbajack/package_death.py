"""Package installed Death mods with committed source and dependency licenses."""
from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import zipfile

import package_assets as package

CORE = "Elder Souls - Death"
OWN_LICENSE = "LICENSE.md"
SOURCE_PATHS = [OWN_LICENSE, ".gitmodules", "plugins/elder-souls-death", "plugins/common",
                "plugins/cmake", "plugins/CMakeLists.txt", "plugins/CMakePresets.json",
                "plugins/build.cmd", "plugins/vcpkg.json", "plugins/vcpkg-configuration.json", "tools"]
BUILD_INPUTS = [OWN_LICENSE, "plugins/elder-souls-death/src", "plugins/elder-souls-death/scripts",
                "plugins/elder-souls-death/packs", "plugins/elder-souls-death/tools",
                "plugins/elder-souls-death/CMakeLists.txt", "plugins/elder-souls-death/ElderSoulsDeath.ini",
                "plugins/common", "plugins/cmake", "plugins/CMakeLists.txt", "plugins/CMakePresets.json",
                "plugins/vcpkg.json", "plugins/vcpkg-configuration.json", "tools/recreate/death"]
NOTICE = ("Only files authored by Elder Souls contributors carry the Elder Souls license.\n"
          "Patched scripts, plugin records, dialogue, voices, meshes, and other content\n"
          "derived from Skyrim or another author's mod retain their original terms.\n"
          "This archive does not relicense that content or grant rights to its inputs.\n"
          "See the realm pack JSON for input mods and the core archive's SOURCE.zip for build recipes.\n")


def git(root: Path, *args: str) -> bytes:
    return subprocess.check_output(["git", "-C", str(root), *args])


def committed_build(root: Path, commit: str) -> str:
    sha = git(root, "rev-parse", "--verify", commit + "^{commit}").decode().strip()
    if git(root, "diff", "--name-only", sha, "--", *BUILD_INPUTS).strip():
        raise ValueError("Death build inputs differ from source commit " + sha)
    submodule = root / "plugins/extern/CommonLibSSE-NG"
    pinned = git(root, "ls-tree", sha, "plugins/extern/CommonLibSSE-NG").decode().split()[2]
    if git(submodule, "rev-parse", "HEAD").decode().strip() != pinned or git(submodule, "status", "--porcelain").strip():
        raise ValueError("CommonLib checkout differs from the pinned submodule commit")
    return sha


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


def zip_entry(archive: zipfile.ZipFile, name: str, data: bytes):
    info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
    info.compress_type = zipfile.ZIP_DEFLATED
    info.create_system = 3
    info.external_attr = 0o100644 << 16
    archive.writestr(info, data)


def dependency_notices(root: Path, build: Path) -> tuple[str, dict]:
    manifest = json.loads((root / "plugins/vcpkg.json").read_text(encoding="utf-8"))
    shares = build / "vcpkg_installed/x64-windows-static-md/share"
    evidence = {"vcpkg_manifest": manifest, "packages": {}}
    text = ["ElderSoulsDeath third-party libraries\n",
            "The DLL statically links CommonLibSSE-NG, commonlib-shared, spdlog, and DirectXTK.\n"
            "The manifest's header libraries are included below as well.\n"
            "Windows SDK and MSVC runtime libraries are system/toolchain dependencies.\n"]
    ninja = (build / "build.ninja").read_text(encoding="utf-8")
    block = next((block for block in ninja.split("\n\n")
                  if block.startswith("build elder-souls-death\\ElderSoulsDeath.dll ")), None)
    if block is None:
        raise ValueError("Missing Death DLL link inputs in build.ninja")
    evidence["link_inputs"] = next(line.strip() for line in block.splitlines() if "LINK_LIBRARIES =" in line)
    cache = (build / "CMakeCache.txt").read_text(encoding="utf-8")
    if "ES_DEATH_DIAGNOSTICS:BOOL=OFF" not in cache:
        raise ValueError("Refusing to package without an explicit diagnostics-off build")
    for dependency in manifest["dependencies"]:
        name = dependency if isinstance(dependency, str) else dependency["name"]
        directory = next(path for path in shares.iterdir() if path.name.casefold() == name.casefold())
        spdx = json.loads((directory / "vcpkg.spdx.json").read_text(encoding="utf-8"))
        evidence["packages"][name] = spdx["packages"]
        text += ["\n===== " + name + " =====\n", (directory / "copyright").read_text(encoding="utf-8-sig")]
    commonlib = root / "plugins/extern/CommonLibSSE-NG"
    text += ["\n===== CommonLibSSE-NG =====\n", (commonlib / "COPYING.txt").read_text(),
             "\n", (commonlib / "EXCEPTIONS.md").read_text(),
             "\n===== OpenVR headers =====\n", (commonlib / "extern/openvr/LICENSE").read_text()]
    if "SKSE_SUPPORT_PATCH_SAFETY:BOOL=ON" in cache:
        text += ["\n===== MinHook hde64 =====\n", (build / "_deps/hde64-src/LICENSE.txt").read_text(encoding="utf-8-sig")]
    tweak = (build / "vcpkg_installed/x64-windows-static-md/include/spdlog/tweakme.h").read_text()
    if not re.search(r"^#define SPDLOG_USE_STD_FORMAT\b", tweak, re.MULTILINE):
        raise ValueError("spdlog no longer uses std::format; include fmt's license and source before packaging")
    text += ["\nspdlog uses C++ std::format in this build; bundled/external fmt is not linked.\n"]
    return "\n".join(text), evidence


def corresponding_source(root: Path, sha: str, tag: str, out: Path, evidence: dict) -> tuple[Path, Path]:
    commonlib = root / "plugins/extern/CommonLibSSE-NG"
    pinned = git(root, "ls-tree", sha, "plugins/extern/CommonLibSSE-NG").decode().split()[2]
    common_name = "CommonLibSSE-NG-Source-" + pinned + ".zip"
    common_archive = out / common_name
    with zipfile.ZipFile(common_archive, "w") as archive:
        raw = git(commonlib, "archive", "--format=zip", pinned)
        with zipfile.ZipFile(io.BytesIO(raw)) as exported:
            for name in exported.namelist():
                if not name.endswith("/"):
                    zip_entry(archive, name, exported.read(name))
        for line in git(commonlib, "ls-tree", "-r", pinned).decode().splitlines():
            if line.startswith("160000 "):
                _, _, child_sha, child_path = line.split(maxsplit=3)
                child_raw = git(commonlib / child_path, "archive", "--format=zip", child_sha)
                with zipfile.ZipFile(io.BytesIO(child_raw)) as child:
                    for name in child.namelist():
                        if not name.endswith("/"):
                            zip_entry(archive, child_path + "/" + name, child.read(name))
    source = out / "SOURCE.zip"
    url = f"https://github.com/jdsmith2816/eldersouls/releases/download/{tag}/{common_name}"
    readme = (f"Elder Souls - Death corresponding source\n\nRepository commit: {sha}\n"
              f"CommonLibSSE-NG submodule commit: {pinned}\nCommonLib source: {url}\n"
              f"CommonLib source SHA-256: {package.sha256(common_archive)}\n\n"
              "Extract the CommonLib source ZIP into plugins/extern/CommonLibSSE-NG.\n"
              "The Elder Souls files retain their repository license. The combined DLL is\n"
              "distributed under GPL-3.0 with CommonLib's modding/linking exceptions.\n"
              "Third-party input mods retain their original terms and are not included here.\n"
              "The build recipes identify those inputs. See plugins/elder-souls-death/README.md\n"
              "and tools/recreate/death/README.md for the native and asset build commands.\n"
              "From the extracted source root, run plugins/build.cmd --target elder-souls-death.\n"
              "Fresh build directories default to ES_DEATH_DIAGNOSTICS=OFF.\n"
              "Dependency source and build/license evidence are in third-party/.\n")
    with zipfile.ZipFile(source, "w") as archive:
        raw = git(root, "archive", "--format=zip", sha, *SOURCE_PATHS)
        with zipfile.ZipFile(io.BytesIO(raw)) as exported:
            for name in exported.namelist():
                if not name.endswith("/"):
                    zip_entry(archive, name, exported.read(name))
        zip_entry(archive, "README-SOURCE.txt", readme.encode())
        zip_entry(archive, "COMMIT.txt", (sha + "\n").encode())
        zip_entry(archive, "third-party/build-evidence.json", (json.dumps(evidence, indent=2) + "\n").encode())
        import requests
        for name, packages in evidence["packages"].items():
            resources = [row for row in packages if row["SPDXID"].startswith("SPDXRef-resource")]
            if not resources:
                raise ValueError("Missing pinned dependency source: " + name)
            for index, resource in enumerate(resources):
                location = resource["downloadLocation"]
                if location.startswith("git+"):
                    repository, revision = location.removeprefix("git+").rsplit("@", 1)
                    location = repository + "/archive/" + revision + ".tar.gz"
                    filename = name + "-" + revision + ".tar.gz"
                else:
                    filename = resource.get("packageFileName", name + "-" + str(index) + ".source")
                response = requests.get(location, timeout=120)
                response.raise_for_status()
                checksum = next(row["checksumValue"] for row in resource["checksums"] if row["algorithm"] == "SHA512")
                if hashlib.sha512(response.content).hexdigest() != checksum:
                    raise ValueError("Dependency source differs from its vcpkg resource hash: " + name)
                zip_entry(archive, "third-party/" + filename, response.content)
        build = root / "plugins/build"
        if "SKSE_SUPPORT_PATCH_SAFETY:BOOL=ON" in (build / "CMakeCache.txt").read_text():
            hde = build / "_deps/hde64-src"
            for path in [hde / "LICENSE.txt", *sorted((hde / "src/hde").glob("*64*")), hde / "src/hde/pstdint.h"]:
                zip_entry(archive, "third-party/minhook/" + path.relative_to(hde).as_posix(), path.read_bytes())
    return source, common_archive


def pack(instance: Path, stage: Path, commit: str, tag: str, out: Path, budget: int,
         stage_downloads: bool) -> dict:
    root = package.ROOT
    sha = committed_build(root, commit)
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
    notices, evidence = dependency_notices(root, root / "plugins/build")
    built_dll = root / "plugins/build/elder-souls-death/ElderSoulsDeath.dll"
    installed_dll = instance / "mods" / CORE / "SKSE/Plugins/ElderSoulsDeath.dll"
    if package.sha256(built_dll) != package.sha256(installed_dll):
        raise ValueError("Installed DLL differs from the build used for dependency/license evidence")
    source, common_archive = corresponding_source(root, sha, tag, out, evidence)
    commonlib = root / "plugins/extern/CommonLibSSE-NG"
    license_text = ((root / OWN_LICENSE).read_text() + "\n\nCombined DLL license: GPL-3.0 with the following CommonLibSSE-NG exceptions.\n\n"
                    + (commonlib / "COPYING.txt").read_text() + "\n\n" + (commonlib / "EXCEPTIONS.md").read_text())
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
            (staged / "LICENSE").write_text((root / OWN_LICENSE).read_text(), encoding="utf-8")
            if any(path.suffix.casefold() == ".dll" for path in package.files_for(staged)):
                (staged / "LICENSE").write_text(license_text, encoding="utf-8")
                (staged / "THIRD_PARTY_NOTICES").write_text(notices, encoding="utf-8")
                shutil.copyfile(source, staged / "SOURCE.zip")
            packed_asset = package.Asset(asset.name, staged, asset.policy)
            parts = package.partition(package.files_for(staged), budget)
            if len(parts) != 1:
                raise ValueError("Death mod must fit in one licensed archive: " + asset.name)
            row = package.pack_part(packed_asset, parts[0], 1, out, tag, budget)
            row["source"] = str(asset.source)
            archives.append(row)
    if verify_installed(root, instance, stage, artifacts, assets) != verification:
        raise ValueError("Installed Death payload changed during packaging")
    committed_build(root, sha)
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
