"""Build or assemble Classic's 1.6.1170 Stock Game.

Build verified inputs from Skyrim Runtime Swapper's extracted Nexus 189855 packages:
    python tools/upgrade/stock_game.py build --boaw <dir> --boaw-clean <dir> --out <dir> --cleaned <dir>
This needs `steam_game` in tools/local.toml and hpatchz on PATH. Outputs must not exist.

Assemble a closed instance from those inputs, the original list's root extras, and manifest.toml:
    python tools/upgrade/stock_game.py assemble --stock .scratch/stock-1170 --cleaned .scratch/cleaned-esms-1170
ES_MO2 selects the instance, as with apply.py. Editor files, Creation Club content, source
scripts and caches are not game content. Only changed files are written; unowned files are removed.
Every root extra the manifest does not replace gets its exact 1.5.3 bytes: the instance copy when its
hash matches the original list, otherwise rebuilt from the list's archive in downloads and its patch.
ENB_PINS then writes the ENB 0.499 features that 1.5.3's ENB 0.452 lacked as off, and the pinned files
are checked against their recorded hashes; an instance copy already at that hash is kept as is.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "reconstruct"))
from paths import DOWNLOADS, MO2, ROOT, SEVENZIP, WABBAJACK, editor_deployment, instance_processes, local_path  # noqa: E402
from wjlib import octodiff_apply, wj_hash_file  # noqa: E402

import apply as upgrade  # noqa: E402

# Steam files that are not game content: Creation Club and editor caches stay out of Stock Game.
EXCLUDE_DATA = ("cc", "_resourcepack.", "sseedit cache")
CLEANED_MASTERS = ("Data/Update.esm", "Data/Dawnguard.esm", "Data/HearthFires.esm", "Data/Dragonborn.esm")
VANILLA_ROOT = {
    "bink2w64.dll", "high.ini", "installscript.vdf", "low.ini", "medium.ini",
    "skyrimse.exe", "skyrimselauncher.exe", "skyrim_default.ini", "steam_api64.dll", "ultra.ini",
}

# CK64Fixes and CKPE use WinHTTP proxies. Skyrim 1.6.1170 imports WINHTTP itself,
# so editor payload from Steam or the original list is never installed. A Creation Kit
# that creation_kit.py deployed into the instance is kept unchanged.
EDITOR_PAYLOAD = (
    "creationkit", "creation kit", "ck64fixes", "ckpe", "winhttp.dll", "vmm-x64.dll",
    "skyrim64_test.ini", "data/creationkit", "data/creation kit", "data/ck64fixes", "data/ckpe",
)


class PinnedFile(NamedTuple):
    hash: str  # WJ hash of the 1.5.3 bytes with every key in `off` written as false
    off: tuple[tuple[str, str, str], ...]  # (section, key, reason)


# ENB 0.499 features that 1.5.3's ENB 0.452 lacked and that 0.499 turns on when the preset omits the key.
# Classic keeps them off (curator ruling, .scratch/enb-parity/pins.md). Versions and dates are from enbdev's
# Skyrim SE news archive, https://www.enbdev.com/newsarch_en.html.
ENB_PINS = {
    "enbseries.ini": PinnedFile("orGuGCc/XPY=", (
        ("EFFECT", "EnableTerrainBlending", "terrain blending, 0.483 (November 2022)"),
        ("EFFECT", "EnableDynamicCubemap", "dynamic cubemaps, 0.494 (July 2023)"),
        ("EFFECT", "EnableComplexGrassCollisions", "grass collisions, 0.475 (May 2022)"),
        ("EFFECT", "EnableComplexParallaxShadows", "complex parallax shadows, 0.481 (November 2022)"),
        ("EFFECT", "EnableComplexTerrainParallaxShadows", "complex terrain parallax shadows, 0.482 (November 2022)"),
        ("WATER", "EnableCloudsShadow", "cloud shadows on water, 0.460 (August 2021)"),
        ("WATER", "EnableLighting", "water lighting, 0.460 (August 2021)"),
        ("COMPLEXFIRELIGHTS", "OptimizeSmallRange", "small light range cap; off scales lights as before, 0.466 (December 2021)"),
        ("COMPLEXPARTICLELIGHTS", "OptimizeSmallRange", "small light range cap; off scales lights as before, 0.466 (December 2021)"),
        ("COMPLEXGRASS", "ApplyToBasicGrass", "complex grass lighting on grass without normal maps, 0.473 (February 2022)"),
        ("COMPLEXGRASS", "EnablePointLights", "complex grass point lights, 0.473 (February 2022)"),
        ("COMPLEXGRASS", "EnableSpecular", "complex grass specular, 0.473 (February 2022)"),
        ("COMPLEXGRASS", "EnableSubSurfaceScattering", "complex grass subsurface scattering, 0.473 (February 2022)"),
        ("SNOW", "Enable", "snow lighting, 0.465 (October 2021)"),
        ("SNOW", "EnableCloudShadows", "cloud shadows on snow, 0.465 (October 2021)"),
        ("SNOW", "EnableShadows", "snow particle shadows, 0.466 (December 2021)"),
    )),
}


def editor_file(rel: str) -> bool:
    return rel.replace("\\", "/").casefold().startswith(EDITOR_PAYLOAD)


def vanilla_files(stock: Path) -> dict[str, Path]:
    """Relative path -> source file, excluding Steam's editor and creation tooling."""
    result = {}
    for path in sorted(stock.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(stock).as_posix()
        low = rel.casefold()
        if editor_file(rel):
            continue
        if (low in VANILLA_ROOT or low == "skyrim/skyrimprefs.ini"
                or low.startswith("data/video/")
                or (path.parent == stock / "Data" and path.suffix.casefold() in {".bsa", ".esm"}
                    and not path.name.casefold().startswith(EXCLUDE_DATA))):
            result[rel] = path
    if not (stock / "SkyrimSE.exe").is_file() or not (stock / "Data" / "Skyrim.esm").is_file():
        sys.exit(f"{stock}: needs a verified 1.6.1170 game, including SkyrimSE.exe and Data/Skyrim.esm")
    return result


def list_extras(wabbajack: Path) -> dict[str, dict]:
    """List-owned root path -> its 1.5.3 directive.
    The 1.5.3 list called its root payload 'Game Folder Files'; newer lists use 'Stock Game'."""
    with zipfile.ZipFile(wabbajack) as archive:
        modlist = json.loads(archive.read("modlist"))
    game_sources = {a["Hash"] for a in modlist["Archives"]
                    if a["State"]["$type"].split(",")[0] == "GameFileSourceDownloader"}
    extras = {}
    for directive in modlist["Directives"]:
        dest = directive.get("To", "").replace("\\", "/")
        prefix, _, rel = dest.partition("/")
        if prefix.casefold() not in {"stock game", "game folder files"}:
            continue
        source = directive.get("ArchiveHashPath", [])
        if source and source[0] in game_sources:
            continue
        if not rel or Path(rel).is_absolute() or ".." in Path(rel).parts:
            sys.exit(f"Unsafe Stock Game destination: {dest}")
        extras[rel] = directive
    if not extras:
        sys.exit(f"{wabbajack}: no list-owned root extras")
    return extras


def original_extras(wabbajack: Path, extras: dict[str, dict], game: Path, stage: Path) -> dict[str, Path]:
    """Root path -> a file holding its exact 1.5.3 bytes. Fails before any instance write when one cannot be rebuilt."""
    sources, rebuild = {}, {}
    for rel, directive in extras.items():
        if (game / rel).is_file() and wj_hash_file(game / rel) == directive["Hash"]:
            sources[rel] = game / rel
        else:
            rebuild[rel] = directive
    if not rebuild:
        return sources
    with zipfile.ZipFile(wabbajack) as wj:
        archives = {a["Hash"]: a for a in json.loads(wj.read("modlist"))["Archives"]}
        unpacked: dict[str, Path] = {}
        for rel, directive in sorted(rebuild.items()):
            kind = directive["$type"].split(",")[0]
            path = directive.get("ArchiveHashPath", [])
            if kind not in {"FromArchive", "PatchedFromArchive"} or len(path) != 2:
                sys.exit(f"{game / rel}: not the 1.5.3 file, and its {kind} directive cannot be rebuilt")
            if path[0] not in unpacked:
                archive = DOWNLOADS / archives[path[0]]["Name"]
                if not archive.is_file() or wj_hash_file(archive) != path[0]:
                    sys.exit(f"{game / rel}: not the 1.5.3 file, and {archive} is missing or differs from the list's")
                unpacked[path[0]] = stage / str(len(unpacked))
                subprocess.run([str(SEVENZIP), "x", "-y", f"-o{unpacked[path[0]]}", str(archive)],
                               check=True, capture_output=True)
            basis = unpacked[path[0]] / path[1].replace("\\", "/")
            out = stage / "extras" / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            if kind == "PatchedFromArchive":
                with basis.open("rb") as b, out.open("wb") as o:
                    octodiff_apply(b, wj.read(directive["PatchID"]), o)
            else:
                shutil.copyfile(basis, out)
            if wj_hash_file(out) != directive["Hash"]:
                sys.exit(f"{rel}: rebuilt bytes differ from the 1.5.3 list's")
            sources[rel] = out
    return sources


def pin_ini(data: bytes, keys: list[tuple[str, str]]) -> bytes:
    """Write each (section, key) as false: in place, else at the end of its section, else in a new section.
    Keeps the file's line endings and its trailing newline or lack of one."""
    eol = "\r\n" if b"\r\n" in data else "\n"
    lines = data.decode("latin-1").splitlines()
    for section, key in keys:
        start = next((i for i, line in enumerate(lines) if line.strip().casefold() == f"[{section}]".casefold()), None)
        if start is None:
            lines += ["", f"[{section}]"]
            start = len(lines) - 1
        end = next((i for i in range(start + 1, len(lines)) if lines[i].strip().startswith("[")), len(lines))
        found = next((i for i in range(start + 1, end)
                      if "=" in lines[i] and lines[i].partition("=")[0].strip().casefold() == key.casefold()), None)
        if found is None:
            lines.insert(max(i for i in range(start, end) if lines[i].strip()) + 1, f"{key}=false")
        else:
            lines[found] = f"{key}=false"
    return (eol.join(lines) + (eol if data.endswith(eol.encode()) else "")).encode("latin-1")


def final_extras(wabbajack: Path, extras: dict[str, dict], game: Path, stage: Path) -> dict[str, Path]:
    """Root path -> a file holding its final bytes: the 1.5.3 bytes with ENB_PINS written.
    Fails before any instance write when one cannot be rebuilt or a pinned file misses its recorded hash."""
    done = {rel: game / rel for rel in extras if rel in ENB_PINS and (game / rel).is_file()
            and wj_hash_file(game / rel) == ENB_PINS[rel].hash}
    sources = original_extras(wabbajack, {rel: d for rel, d in extras.items() if rel not in done}, game, stage)
    for rel, pinned in ENB_PINS.items():
        if rel not in sources:
            continue
        out = stage / "pinned" / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(pin_ini(sources[rel].read_bytes(), [(section, key) for section, key, _ in pinned.off]))
        if wj_hash_file(out) != pinned.hash:
            sys.exit(f"{rel}: the 1.5.3 bytes with ENB_PINS written differ from the recorded hash {pinned.hash}")
        sources[rel] = out
    return {**sources, **done}


def sync_files(sources: dict[str, Path], target: Path, *, prune: bool,
               keep: frozenset[str] = frozenset()) -> tuple[list[str], list[str]]:
    """Reconcile files by content; sibling temporaries are replaced atomically and pruned on retry."""
    changed = []
    wanted = {rel.casefold() for rel in sources} | keep
    for rel, source in sorted(sources.items()):
        dest = target / rel
        if source.resolve() == dest.resolve():
            continue
        if dest.is_file() and dest.stat().st_size == source.stat().st_size and sha256(dest) == sha256(source):
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=dest.parent, prefix=dest.name + ".", suffix=".tmp", delete=False) as tmp:
            temporary = Path(tmp.name)
        try:
            shutil.copyfile(source, temporary)
            temporary.replace(dest)
        finally:
            temporary.unlink(missing_ok=True)
        changed.append(rel)
    removed = []
    if prune:
        for path in sorted(target.rglob("*"), reverse=True):
            rel = path.relative_to(target).as_posix()
            if path.is_file() and rel.casefold() not in wanted:
                path.unlink()
                removed.append(rel)
            elif path.is_dir() and not any(path.iterdir()):
                path.rmdir()
    return changed, sorted(removed)


def assemble(stock: Path, cleaned: Path, wabbajack: Path, report: Path | None) -> None:
    """Assemble only MO2's selected instance, never its configured external gamePath."""
    if instance_processes(MO2):
        sys.exit(f"Close MO2 and Skyrim in {MO2} first.")
    game = MO2 / "Stock Game"
    clean_target = MO2 / "mods" / "Cleaned Vanilla ESMs"
    for source in (stock, cleaned):
        if source.resolve().is_relative_to(game.resolve()) or game.resolve().is_relative_to(source.resolve()):
            sys.exit(f"{source}: inputs must be separate from {game}")
    vanilla = vanilla_files(stock)
    masters = {Path(rel).name: cleaned / Path(rel).name for rel in CLEANED_MASTERS}
    for source in masters.values():
        if not source.is_file():
            sys.exit(f"Missing cleaned master: {source}")
    roots = upgrade.load_manifest().get("root", [])
    extras = list_extras(wabbajack)
    with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as rebuilt:
        root_stage = Path(tmp)
        for entry in roots:
            upgrade.install_root(entry, False, root_stage)
        replacements = {p.relative_to(root_stage).as_posix(): p for p in root_stage.rglob("*") if p.is_file()}
        superseded = {rel.casefold() for rel in replacements}
        superseded.update(name.replace("\\", "/").casefold() for entry in roots for name in entry.get("remove", []))
        vanilla_names = {rel.casefold() for rel in vanilla}
        kept = sorted(rel for rel in extras
                      if rel.casefold() not in superseded | vanilla_names and not editor_file(rel))
        originals = final_extras(wabbajack, {rel: extras[rel] for rel in kept}, game, Path(rebuilt))
        sources = {**vanilla, **originals, **replacements}
        # Root removals also apply to any obsolete vanilla path.
        sources = {rel: path for rel, path in sources.items()
                   if not editor_file(rel) and (rel.casefold() not in superseded or rel in replacements)}
        # CK rewrites its own INI files, so keep the deployed paths rather than their deployed bytes.
        deployed = frozenset(rel.casefold() for rel in editor_deployment(MO2))
        changed, removed = sync_files(sources, game, prune=True, keep=deployed)
    clean_changed, _ = sync_files(masters, clean_target, prune=False)
    result = {
        "instance": str(MO2),
        "vanilla": sorted(vanilla),
        "kept": kept,
        "replaced_or_removed": sorted(rel for rel in extras if rel.casefold() in superseded),
        "excluded_editor": sorted(rel for rel in set(extras) | set(replacements) if editor_file(rel)),
        "restored_1_5_3": sorted(rel for rel, path in originals.items() if path != game / rel),
        "root_installed": sorted(replacements),
        "dropped_junk": sorted(rel for rel in removed if rel.casefold() not in superseded),
        "excluded_stock_input": sorted(p.relative_to(stock).as_posix() for p in stock.rglob("*")
                                       if p.is_file() and p.relative_to(stock).as_posix() not in vanilla),
        "changed": changed,
        "removed": removed,
        "cleaned_changed": clean_changed,
    }
    if report:
        report.parent.mkdir(parents=True, exist_ok=True)
        report.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"Assembled {game}: {len(vanilla)} vanilla, {len(kept)} kept extras, {len(replacements)} root files")
    print(f"Changed {len(changed)} game files, removed {len(removed)} unowned files, changed {len(clean_changed)} cleaned masters")


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def copy_steam(steam: Path, out: Path) -> None:
    def ignore(directory: str, names: list[str]) -> list[str]:
        if Path(directory).resolve() == (steam / "Data").resolve():
            return [n for n in names if n.lower().startswith(EXCLUDE_DATA)]
        return []
    shutil.copytree(steam, out, ignore=ignore)


def apply_patches(package: Path, source_root: Path, dest_root: Path, only: tuple[str, ...] | None = None) -> None:
    manifest = json.loads((package / "RuntimeSwap" / "manifest.json").read_text(encoding="utf-8"))
    for entry in manifest["files"]:
        rel = entry["path"]
        if only is not None and rel not in only:
            continue
        src, dst = source_root / rel, dest_root / rel
        if sha256(src) != entry["sourceSha256"]:
            sys.exit(f"{src}: not the 1.7.104 file the package expects")
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_name(dst.name + ".patched")
        patch = package / "RuntimeSwap" / "patches" / entry["forwardPatch"]
        subprocess.run(["hpatchz", "-f", str(src), str(patch), str(tmp)], check=True, capture_output=True)
        if sha256(tmp) != entry["targetSha256"]:
            sys.exit(f"{rel}: patched result does not match the package's 1.6.1170 hash")
        tmp.replace(dst)
        print(f"patched {rel}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = ap.add_subparsers(dest="command", required=True)
    build = commands.add_parser("build", help="build verified 1.6.1170 inputs from the Steam game")
    build.add_argument("--boaw", type=Path, required=True)
    build.add_argument("--boaw-clean", type=Path, required=True)
    build.add_argument("--out", type=Path, required=True)
    build.add_argument("--cleaned", type=Path, required=True)
    assembly = commands.add_parser("assemble", help="assemble the closed ES_MO2 instance")
    assembly.add_argument("--stock", type=Path, default=ROOT / ".scratch" / "stock-1170")
    assembly.add_argument("--cleaned", type=Path, default=ROOT / ".scratch" / "cleaned-esms-1170")
    assembly.add_argument("--wabbajack", type=Path, default=WABBAJACK)
    assembly.add_argument("--report", type=Path, help="write the full file classification and changes as JSON")
    args = ap.parse_args()
    if args.command == "assemble":
        assemble(args.stock, args.cleaned, args.wabbajack, args.report)
        return
    steam = local_path("steam_game")
    for target in (args.out, args.cleaned):
        if target.exists():
            sys.exit(f"{target} exists; build into a new folder")
    copy_steam(steam, args.out)
    apply_patches(args.boaw, steam, args.out)
    apply_patches(args.boaw_clean, steam, args.cleaned, CLEANED_MASTERS)
    for rel in CLEANED_MASTERS:
        shutil.move(args.cleaned / rel, args.cleaned / Path(rel).name)
    (args.cleaned / "Data").rmdir()
    print(f"Stock Game: {args.out}\nCleaned masters: {args.cleaned}")


if __name__ == "__main__":
    main()
