"""License and corresponding-source payloads shared by native release archives."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import zipfile

import package_assets as package

OWN_LICENSE = "LICENSE.md"
CONTENT_NOTICE = ("Only files authored by Elder Souls contributors carry the Elder Souls license.\n"
                  "Patched scripts, plugin records, dialogue, voices, meshes, and other content\n"
                  "derived from Skyrim or another author's mod retain their original terms.\n"
                  "This archive does not relicense that content or grant rights to its inputs.\n")


@dataclass(frozen=True)
class Plugin:
    target: str
    dll: str
    name: str
    source_paths: tuple[str, ...]
    build_inputs: tuple[str, ...]
    build_instructions: str
    required_cache: tuple[str, ...] = ()
    third_party_licenses: tuple[str, ...] = ()


def add_license_files(staged: Path, root: Path, notices: str, source: Path) -> None:
    commonlib = root / "plugins/extern/CommonLibSSE-NG"
    text = ((root / OWN_LICENSE).read_text() + "\n\nCombined DLL license: GPL-3.0 with the following CommonLibSSE-NG exceptions.\n\n"
            + (commonlib / "COPYING.txt").read_text() + "\n\n" + (commonlib / "EXCEPTIONS.md").read_text())
    (staged / "LICENSE").write_text(text, encoding="utf-8")
    (staged / "THIRD_PARTY_NOTICES").write_text(notices, encoding="utf-8")
    shutil.copyfile(source, staged / "SOURCE.zip")


def git(root: Path, *args: str) -> bytes:
    return subprocess.check_output(["git", "-C", str(root), *args])


def committed_build(root: Path, commit: str, plugin: Plugin) -> str:
    sha = git(root, "rev-parse", "--verify", commit + "^{commit}").decode().strip()
    if git(root, "diff", "--name-only", sha, "--", *plugin.build_inputs).strip():
        raise ValueError(plugin.name + " build inputs differ from source commit " + sha)
    submodule = root / "plugins/extern/CommonLibSSE-NG"
    pinned = git(root, "ls-tree", sha, "plugins/extern/CommonLibSSE-NG").decode().split()[2]
    if git(submodule, "rev-parse", "HEAD").decode().strip() != pinned or git(submodule, "status", "--porcelain").strip():
        raise ValueError("CommonLib checkout differs from the pinned submodule commit")
    return sha


def zip_entry(archive: zipfile.ZipFile, name: str, data: bytes):
    info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
    info.compress_type = zipfile.ZIP_DEFLATED
    info.create_system = 3
    info.external_attr = 0o100644 << 16
    archive.writestr(info, data)


def dependency_notices(root: Path, build: Path, plugin: Plugin) -> tuple[str, dict]:
    manifest = json.loads((root / "plugins/vcpkg.json").read_text(encoding="utf-8"))
    shares = build / "vcpkg_installed/x64-windows-static-md/share"
    evidence = {"plugin": plugin.name, "target": plugin.target, "vcpkg_manifest": manifest, "packages": {}}
    text = [plugin.name + " third-party libraries\n",
            "The DLL's link inputs are recorded in third-party/build-evidence.json.\n"
            "The manifest's header libraries are included below as well.\n"
            "Windows SDK and MSVC runtime libraries are system/toolchain dependencies.\n"]
    for license_path in plugin.third_party_licenses:
        text += ["\n===== " + license_path + " =====\n",
                 (root / license_path).read_text(encoding="utf-8")]
    ninja = (build / "build.ninja").read_text(encoding="utf-8")
    block = next((block for block in ninja.split("\n\n")
                  if block.startswith(f"build {plugin.target}\\{plugin.dll.replace(' ', '$ ')} ")), None)
    if block is None:
        raise ValueError("Missing " + plugin.name + " DLL link inputs in build.ninja")
    evidence["link_inputs"] = next(line.strip() for line in block.splitlines() if "LINK_LIBRARIES =" in line)
    cache = (build / "CMakeCache.txt").read_text(encoding="utf-8")
    for required in plugin.required_cache:
        if required not in cache:
            raise ValueError("Missing required native build setting: " + required)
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


def corresponding_source(root: Path, sha: str, tag: str, out: Path, evidence: dict, plugin: Plugin) -> tuple[Path, Path]:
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
    readme = (f"{plugin.name} corresponding source\n\nRepository commit: {sha}\n"
              f"CommonLibSSE-NG submodule commit: {pinned}\nCommonLib source: {url}\n"
              f"CommonLib source SHA-256: {package.sha256(common_archive)}\n\n"
              "Extract the CommonLib source ZIP into plugins/extern/CommonLibSSE-NG.\n"
              "The Elder Souls files retain their repository license. The combined DLL is\n"
              "distributed under GPL-3.0 with CommonLib's modding/linking exceptions.\n"
              "Third-party input mods retain their original terms and are not included here.\n"
              + plugin.build_instructions +
              "Dependency source and build/license evidence are in third-party/.\n")
    with zipfile.ZipFile(source, "w") as archive:
        raw = git(root, "archive", "--format=zip", sha, *plugin.source_paths)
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