"""Package the installed UI with its native licenses and exact corresponding source."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import tempfile

import package_assets as package
import package_native as native

NAME = "Elder Souls - UI"
PUBLISHED_FILES = frozenset({
    "Elder Souls - UI.esp", "seq/Elder Souls - UI.seq",
    "SKSE/Plugins/ElderSoulsUI.dll", "SKSE/Plugins/ElderSoulsUI.ini",
    "scripts/ESUI_Player.pex", "scripts/source/ESUI_Player.psc",
})
LICENSE_FILES = frozenset({"NOTICE", "LICENSE", "THIRD_PARTY_NOTICES", "SOURCE.zip"})
NATIVE = native.Plugin(
    target="elder-souls-ui", dll="ElderSoulsUI.dll", name=NAME,
    source_paths=(native.OWN_LICENSE, ".gitmodules", "plugins/elder-souls-ui", "plugins/common",
                  "plugins/cmake", "plugins/CMakeLists.txt", "plugins/CMakePresets.json",
                  "plugins/vcpkg.json", "plugins/vcpkg-configuration.json", "tools"),
    build_inputs=(native.OWN_LICENSE, "plugins/elder-souls-ui", "plugins/common", "plugins/cmake",
                  "plugins/CMakeLists.txt", "plugins/CMakePresets.json", "plugins/vcpkg.json",
                  "plugins/vcpkg-configuration.json", "tools/recreate/es-ui"),
    build_instructions="See plugins/elder-souls-ui/README.md and tools/recreate/es-ui/README.md.\n"
                       "Build only the elder-souls-ui CMake target, install it, then build the UI package.\n")


def verify_installed(root: Path, instance: Path) -> dict:
    audit = root / "tools/recreate/es-ui/dist/build-audit.json"
    expected = json.loads(audit.read_text(encoding="utf-8"))["artifacts"]
    source = instance / "mods" / NAME
    files = {path.relative_to(source).as_posix(): path for path in package.files_for(source)}
    if files.keys() != expected.keys():
        raise ValueError("Installed UI payload differs from the complete build audit")
    for name, file in files.items():
        if package.sha256(file) != expected[name]:
            raise ValueError("Installed UI differs from its build audit: " + name)
    built = root / "plugins/build/elder-souls-ui/ElderSoulsUI.dll"
    if package.sha256(built) != expected["SKSE/Plugins/ElderSoulsUI.dll"]:
        raise ValueError("Installed UI DLL differs from the native build used for license evidence")
    return {"audit_sha256": package.sha256(audit), "files": expected}


def pack(instance: Path, commit: str, tag: str, out: Path, budget: int, stage_downloads: bool) -> dict:
    root = package.ROOT
    sha = native.committed_build(root, commit, NATIVE)
    verification = verify_installed(root, instance)
    out.mkdir(parents=True, exist_ok=True)
    notices, evidence = native.dependency_notices(root, root / "plugins/build", NATIVE)
    source, common_archive = native.corresponding_source(root, sha, tag, out, evidence, NATIVE)
    installed = instance / "mods" / NAME
    with tempfile.TemporaryDirectory(prefix="ui-license-", dir=out) as temporary:
        staged = Path(temporary) / NAME
        staged.mkdir()
        for name in sorted(PUBLISHED_FILES):
            relative = Path(name)
            file = installed / relative
            destination = staged / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(file, destination)
            if package.sha256(destination) != verification["files"][relative.as_posix()]:
                raise ValueError("Installed UI changed while staging: " + relative.as_posix())
        (staged / "NOTICE").write_text(native.CONTENT_NOTICE + "See SOURCE.zip for the UI build recipes.\n", encoding="utf-8")
        native.add_license_files(staged, root, notices, source)
        files = package.files_for(staged)
        unapproved = {path.relative_to(staged).as_posix() for path in files} - PUBLISHED_FILES - LICENSE_FILES
        if unapproved:
            raise ValueError("UI release archive contains third-party-derived or unplanned files: " + ", ".join(sorted(unapproved)))
        if len(package.partition(files, budget)) != 1:
            raise ValueError("The licensed UI mod must fit in one archive")
        row = package.pack_part(package.Asset(NAME, staged, "host-authored"), files, 1, out, tag, budget)
        row["source"] = str(installed)
    if verify_installed(root, instance) != verification:
        raise ValueError("Installed UI changed during packaging")
    native.committed_build(root, sha, NATIVE)
    result = {"schema": 1, "tag": tag, "commit": sha, "verify_gate": "passed", "installed": verification,
              "published_files": sorted(PUBLISHED_FILES),
              "patch_from_originals": sorted(verification["files"].keys() - PUBLISHED_FILES),
              "archives": [row], "commonlib_source": {"file": common_archive.name,
              "sha256": package.sha256(common_archive), "bytes": common_archive.stat().st_size,
              "url": f"https://github.com/jdsmith2816/eldersouls/releases/download/{tag}/{common_archive.name}"}}
    (out / "manifest.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    if stage_downloads:
        package.DOWNLOADS.mkdir(parents=True, exist_ok=True)
        for suffix in ("", ".meta"):
            shutil.copyfile(out / (row["file"] + suffix), package.DOWNLOADS / (row["file"] + suffix))
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--output-dir", type=Path, default=package.OUTPUTS / "wabbajack output/assets-ui")
    parser.add_argument("--stage-downloads", action="store_true")
    args = parser.parse_args()
    out = args.output_dir.resolve()
    if out.is_relative_to(package.MO2.resolve()):
        parser.error("Output must stay outside the instance")
    print(json.dumps(pack(package.MO2, args.source_commit, args.tag, out, package.DEFAULT_BUDGET, args.stage_downloads), indent=2))


if __name__ == "__main__":
    main()
