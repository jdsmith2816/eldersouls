"""Plan or pack Classic release assets without uploading anything.

Default: inventory only. --pack creates independent 7z archives, never multipart
volumes. --stage-downloads also copies archives/metas to the configured downloads.
Use --source-folder for a small isolated packaging test. All destinations must be
outside the selected instance. GitHub URLs are future public prerelease URLs.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "reconstruct"))
from paths import DOWNLOADS, MO2, OUTPUTS, ROOT, SEVENZIP, instance_processes
from check_wj_meta import check_meta

GIB = 1024 ** 3
LIMIT = 2 * GIB
DEFAULT_BUDGET = 1900 * 1024 ** 2
PATCH_FIRST = {"Dear Diary - Custom Skills Fix"}
NEVER_HOST = {"Elder Souls - Death - Recovery Animations"}


@dataclass(frozen=True)
class Asset:
    name: str
    source: Path
    policy: str


def host_exclusions(manifest: dict) -> set[str]:
    excluded = {name.casefold() for name in NEVER_HOST}
    for mod in manifest.get("mod", []):
        for flag, default in (("host", True), ("never_host", False)):
            if type(mod.get(flag, default)) is not bool:
                raise ValueError(f"Manifest {flag} flag must be a boolean: {mod['name']}")
        if not mod.get("host", True) or mod.get("never_host", False):
            excluded.add(mod["name"].casefold())
    return excluded


def assets_for(instance: Path, apiaries_failed: bool) -> list[Asset]:
    names = ["Elder Souls - LOD Output", "Elder Souls - Grass Cache",
             "Elder Souls - Pandora Output", "Elder Souls - Pandora Patches",
             "Elder Souls - ALLGUD Output"]
    rows = [Asset(name, instance / "mods" / name, "host-generated") for name in names]
    profile = instance / "profiles" / "1. Elder Souls" / "modlist.txt"
    enabled = [line[1:] for line in profile.read_text(encoding="utf-8-sig").splitlines()
               if line.startswith("+")]
    for name in enabled:
        if name.casefold().startswith("elder souls - facegen"):
            rows.append(Asset(name, instance / "mods" / name, "host-facegen"))
    manifest = tomllib.loads((ROOT / "tools" / "upgrade" / "manifest.toml").read_text(encoding="utf-8"))
    excluded = host_exclusions(manifest)
    for mod in manifest.get("mod", []):
        if "source" in mod and mod["name"] in enabled and mod["name"] not in PATCH_FIRST:
            # Package the installed subset, not build intermediates or unused dist files.
            rows.append(Asset(mod["name"], instance / "mods" / mod["name"], "host-authored"))
    for name in ("Markarth HD Retexture", "Windhelm HD Retexture"):
        rows.append(Asset(name, instance / "mods" / name, "host-permitted-rehost"))
    if apiaries_failed:
        rows.append(Asset("Awesome Apiaries", instance / "mods" / "Awesome Apiaries", "host-permitted-rehost"))
    return list({row.name: row for row in rows if row.name.casefold() not in excluded}.values())


def patch_fallbacks(instance: Path, unresolved: set[str]) -> list[Asset]:
    """Only package patch failures from the curator-approved generated outputs."""
    mods = set()
    manifest = tomllib.loads((ROOT / "tools/upgrade/manifest.toml").read_text(encoding="utf-8"))
    excluded = host_exclusions(manifest)
    for path in unresolved:
        parts = path.split("/")
        if len(parts) < 3 or parts[0] != "mods":
            continue
        name = parts[1].casefold()
        if name in excluded:
            continue
        if name in {"dark souls 3 weapon pack", *(p.casefold() for p in PATCH_FIRST)} or (
                name.startswith("elder souls - ") and "dev" not in name):
            mods.add(name)
    return [Asset(p.name, p, "host-patch-fallback")
            for p in (instance / "mods").iterdir() if p.name.casefold() in mods]


def files_for(source: Path) -> list[Path]:
    if not source.is_dir():
        raise ValueError(f"Missing asset folder: {source}")
    result = []
    for file in sorted(source.rglob("*"), key=lambda p: str(p).casefold()):
        if file.is_symlink():
            raise ValueError(f"Asset contains a symlink: {file}")
        if not file.is_file():
            continue
        if file.name.casefold() == "meta.ini" or file.suffix.casefold() in (".pdb", ".log"):
            continue
        if file.name.startswith("WABBAJACK_"):
            continue
        if not file.resolve().is_relative_to(source.resolve()):
            raise ValueError(f"Asset escapes source folder: {file}")
        result.append(file)
    return result


def validate_lod_payload(asset: Asset, files: list[Path]) -> None:
    if asset.name != "Elder Souls - LOD Output":
        return
    manifest = json.loads((ROOT / "tools/upgrade/lod_loose_overrides.json").read_text(encoding="utf-8"))
    if not isinstance(manifest, dict) or manifest.get("schema") != 1 or not isinstance(manifest.get("files"), dict):
        raise ValueError("Unsupported pinned loose LOD manifest")
    pins = manifest["files"]
    loose = set()
    for file in files:
        relative = file.relative_to(asset.source)
        if file.suffix.casefold() == ".bsa" and file.stat().st_size >= 1_960_000_000:
            raise ValueError(f"LOD BSA must be below 1,960,000,000 bytes: {file}")
        if relative.parts[0].casefold() in {"meshes", "textures"}:
            key = relative.as_posix().casefold()
            if key not in pins:
                raise ValueError(f"Pack unpinned LOD meshes and textures into BSAs before release packaging: {file}")
            if sha256(file) != pins[key]:
                raise ValueError(f"Pinned loose LOD bytes changed: {file}")
            loose.add(key)
    missing = set(pins) - loose
    if missing:
        raise ValueError(f"Missing {len(missing)} pinned loose LOD files, including {min(missing)}")


def partition(files: list[Path], budget: int) -> list[list[Path]]:
    parts, current, size = [], [], 0
    for file in files:
        length = file.stat().st_size
        if length > budget:
            raise ValueError(f"Single file exceeds raw part budget ({budget} bytes): {file}. "
                             "Use a larger budget below 2 GiB, or supply an approved source archive.")
        if current and size + length > budget:
            parts.append(current)
            current, size = [], 0
        current.append(file)
        size += length
    if current:
        parts.append(current)
    return parts


def sha256(file: Path) -> str:
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def pack_part(asset: Asset, files: list[Path], number: int, out: Path,
              tag: str, budget: int) -> dict:
    records = []
    for file in files:
        before = file.stat()
        records.append({"path": file.relative_to(asset.source).as_posix(),
                        "bytes": before.st_size, "sha256": sha256(file)})
        after = file.stat()
        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            raise ValueError(f"Source changed while hashing: {file}")
    fingerprint = hashlib.sha256(json.dumps(records, sort_keys=True).encode()).hexdigest()
    # GitHub collapses repeated dots in asset names, so the stored URL would 404.
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", asset.name).strip("-")
    name = f"{slug}-{number:03}-{fingerprint[:16]}.7z"
    archive = out / name
    receipt = out / (name + ".json")
    previous = json.loads(receipt.read_text(encoding="utf-8")) if receipt.exists() else None
    if not (archive.exists() and previous and previous.get("fingerprint") == fingerprint
            and previous.get("sha256") == sha256(archive)):
        if not SEVENZIP or not SEVENZIP.is_file():
            raise ValueError("Configure Wabbajack's bundled 7z in tools/local.toml")
        with tempfile.TemporaryDirectory(prefix="pack-", dir=out) as work:
            work = Path(work)
            listing = work / "files.txt"
            listing.write_text("\n".join(row["path"] for row in records) + "\n", encoding="utf-8")
            pending = work / name
            subprocess.run([str(SEVENZIP), "a", "-t7z", "-mx=3", "-ms=off", "-mmt=2",
                            "-mtc=off", "-mta=off", "-mtm=off", "-scsUTF-8", "-spd",
                            str(pending), "@" + str(listing)], cwd=asset.source, check=True)
            if pending.stat().st_size >= LIMIT or pending.stat().st_size > budget + 16 * 1024 ** 2:
                raise ValueError(f"Archive exceeds the part limit: {pending}")
            subprocess.run([str(SEVENZIP), "t", str(pending)], check=True, stdout=subprocess.DEVNULL)
            # Verify the actual archive payload, not just 7z's exit status.
            extracted = work / "verify"
            subprocess.run([str(SEVENZIP), "x", "-y", f"-o{extracted}", str(pending)],
                           check=True, stdout=subprocess.DEVNULL)
            extracted_files = {p.relative_to(extracted).as_posix(): p
                               for p in extracted.rglob("*") if p.is_file()}
            if set(extracted_files) != {row["path"] for row in records}:
                raise ValueError(f"Archive members differ from the requested files: {name}")
            for row in records:
                if sha256(extracted_files[row["path"]]) != row["sha256"]:
                    raise ValueError(f"Archive payload changed during packing: {row['path']}")
            pending.replace(archive)
    if archive.stat().st_size >= LIMIT:
        raise ValueError(f"Existing archive exceeds 2 GiB: {archive}")
    url = f"https://github.com/jdsmith2816/eldersouls/releases/download/{quote(tag, safe='')}/{name}"
    meta = out / (name + ".meta")
    meta.write_text(f"[General]\ngameName=SkyrimSE\ndirectURL={url}\n"
                    "installed=true\nuninstalled=false\nremoved=false\n", encoding="ascii")
    kind, detail = check_meta(meta)
    if kind != "Http" or detail != url:
        raise ValueError(f"WJ meta failed validation: {meta}: {kind}, {detail}")
    record = {"asset": asset.name, "policy": asset.policy, "source": str(asset.source),
              "file": name, "bytes": archive.stat().st_size, "sha256": sha256(archive),
              "fingerprint": fingerprint, "url": url, "files": records, "meta_downloader": kind}
    temporary = receipt.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    temporary.replace(receipt)
    return record


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--tag", required=True, help="Future asset-only prerelease tag")
    ap.add_argument("--pack", action="store_true", help="Create archives; default is inventory only")
    ap.add_argument("--facegen-ready", action="store_true", help="Final FaceGen exports have been installed and checked")
    ap.add_argument("--apiaries-nexus-failed", action="store_true", help="Enable the permitted fallback only after Nexus fails")
    ap.add_argument("--source-folder", type=Path, help="Package only this isolated test folder")
    ap.add_argument("--output-dir", type=Path, default=OUTPUTS / "wabbajack output" / "assets")
    ap.add_argument("--max-archive-bytes", type=int, default=DEFAULT_BUDGET,
                    help="Raw partition budget; archive must also be strictly below 2 GiB")
    ap.add_argument("--stage-downloads", action="store_true", help="Copy this run's verified archives/metas to downloads")
    ap.add_argument("--unresolved", type=Path, help="Pack only approved asset files listed by compile.py unresolved.json")
    ap.add_argument("--only", action="append", default=[], metavar="MOD",
                    help="Include only these exact mod names; repeat for multiple regenerated outputs")
    ap.add_argument("--death-only", action="store_true", help="Package the enabled Death mods with licenses and committed source")
    ap.add_argument("--source-commit", help="Exact committed Death build; required with --death-only --pack")
    ap.add_argument("--death-stage", type=Path, default=ROOT / ".scratch/death-fix",
                    help="Validated Death installer stage and installed.json receipt")
    args = ap.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", args.tag):
        ap.error("Use a simple ASCII release tag without slashes or spaces")
    if not 1024 <= args.max_archive_bytes <= LIMIT - 16 * 1024 ** 2:
        ap.error("Part budget must be between 1024 bytes and 2 GiB minus 16 MiB")
    out = args.output_dir.resolve()
    if args.source_folder and args.source_folder.resolve().is_relative_to(MO2):
        ap.error("--source-folder is only for test inputs outside the selected instance")
    if out.is_relative_to(MO2) or (args.source_folder and out.is_relative_to(args.source_folder.resolve())):
        ap.error("Output must be outside the instance and outside the source folder")
    if args.stage_downloads and (not args.pack or args.source_folder):
        ap.error("--stage-downloads requires real asset packaging with --pack")
    if args.death_only:
        if args.source_folder or args.unresolved or args.only or not args.pack or not args.source_commit:
            ap.error("--death-only requires --pack --source-commit and cannot use test inputs, --only or --unresolved")
        from package_death import pack
        result = pack(MO2, args.death_stage.resolve(), args.source_commit, args.tag, out,
                      args.max_archive_bytes, args.stage_downloads)
        print(f"Packaged {len(result['archives'])} Death mods; manifest: {out / 'manifest.json'}")
        return 0
    assets = ([Asset(args.source_folder.name, args.source_folder.resolve(), "test")]
              if args.source_folder else assets_for(MO2, args.apiaries_nexus_failed))
    if args.only:
        if args.source_folder:
            ap.error("--only cannot be combined with --source-folder")
        requested = set(args.only)
        missing = requested - {asset.name for asset in assets}
        if missing:
            ap.error(f"Unknown release assets: {sorted(missing)}")
        assets = [asset for asset in assets if asset.name in requested]
    if args.pack and not args.source_folder:
        processes = instance_processes(MO2)
        if processes:
            ap.error(f"Instance must be closed before packaging: {processes}")
        if not args.facegen_ready:
            ap.error("Wait for FaceGen completion and pass --facegen-ready")
    unresolved = None
    if args.unresolved:
        if args.source_folder:
            ap.error("--unresolved applies to the selected instance, not an isolated test folder")
        unresolved = {row["path"].replace("\\", "/").casefold()
                      for row in json.loads(args.unresolved.read_text(encoding="utf-8"))["unresolved"]}
        known = {asset.name.casefold() for asset in assets}
        assets += [asset for asset in patch_fallbacks(MO2, unresolved)
                   if asset.name.casefold() not in known]
        if args.only:
            assets = [asset for asset in assets if asset.name in set(args.only)]
    out.mkdir(parents=True, exist_ok=True)
    rows, archives = [], []
    covered = set()
    for asset in assets:
        files = files_for(asset.source)
        if args.pack:
            validate_lod_payload(asset, files)
            if asset.name == "Elder Souls - Death" or asset.name.startswith("Elder Souls - Death - "):
                raise ValueError("Package Death with --death-only --source-commit to include its licenses and source")
            if asset.name == "Elder Souls - UI":
                raise ValueError("Package UI with tools/wabbajack/package_ui.py --source-commit to include its licenses and source")
            if any(file.suffix.casefold() == ".dll" for file in files):
                raise ValueError("Package native plugins with tools/wabbajack/package_plugins.py --source-commit to include their licenses and source")
        if args.pack and asset.policy == "host-facegen" and not any(
                p.suffix.casefold() in (".nif", ".bsa") for p in files):
            raise ValueError(f"FaceGen mod has no NIF or BSA files: {asset.source}")
        if unresolved is not None:
            files = [file for file in files if file.relative_to(MO2).as_posix().casefold() in unresolved]
            covered.update(file.relative_to(MO2).as_posix().casefold() for file in files)
        parts = partition(files, args.max_archive_bytes)
        row = {"asset": asset.name, "source": str(asset.source), "policy": asset.policy,
               "file_count": len(files), "raw_bytes": sum(p.stat().st_size for p in files),
               "parts": len(parts)}
        rows.append(row)
        print(f"{asset.name}: {row['file_count']} files, {row['raw_bytes']} bytes, {len(parts)} parts")
        if args.pack:
            for number, part in enumerate(parts, 1):
                archives.append(pack_part(asset, part, number, out, args.tag, args.max_archive_bytes))
    manifest = {"schema": 1, "tag": args.tag, "instance": str(MO2), "packed": args.pack,
                "raw_bytes": sum(row["raw_bytes"] for row in rows),
                "upload_bytes": sum(row["bytes"] for row in archives),
                "uncovered_unresolved": sorted((unresolved or set()) - covered),
                "assets": rows, "archives": archives}
    name = "manifest.json" if args.pack else "inventory.json"
    temporary = out / (name + ".tmp")
    temporary.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    temporary.replace(out / name)
    if args.stage_downloads:
        DOWNLOADS.mkdir(parents=True, exist_ok=True)
        for row in archives:
            for suffix in ("", ".meta"):
                source = out / (row["file"] + suffix)
                target = DOWNLOADS / source.name
                if target.exists() and sha256(target) == sha256(source):
                    continue
                pending = target.with_name(target.name + ".partial")
                shutil.copyfile(source, pending)
                pending.replace(target)
    print(f"Manifest: {out / name}; raw bytes: {manifest['raw_bytes']}; upload bytes: {manifest['upload_bytes']}")
    if manifest["uncovered_unresolved"]:
        print(f"Unresolved files outside approved packaging inputs: {len(manifest['uncovered_unresolved'])}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        raise SystemExit(str(exc)) from exc
