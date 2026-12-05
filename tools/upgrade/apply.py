"""Apply tools/upgrade/manifest.toml to the MO2 instance. Safe to rerun; MO2 must be closed.

Usage: python tools/upgrade/apply.py [--dry-run]
  --dry-run  print the planned changes; writes nothing under MO2 and downloads nothing.
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import importlib.util
import json
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from configparser import ConfigParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "reconstruct"))
import download  # noqa: E402
from paths import DOWNLOADS, GAME, MO2, ROOT, SEVENZIP, instance_processes  # noqa: E402

import requests  # noqa: E402

MANIFEST = Path(__file__).with_name("manifest.toml")
OVERLAY = Path(__file__).with_name("overlay")
API = "https://api.nexusmods.com/v1/games"


def read_meta(path: Path) -> ConfigParser:
    meta = ConfigParser(interpolation=None, strict=False)
    if path.exists():
        meta.read(path, encoding="utf-8")
    return meta


def load_manifest() -> dict:
    manifest = tomllib.loads(MANIFEST.read_text(encoding="utf-8"))
    for entry in manifest.get("mod", []):
        name = entry.get("name", "?")
        if sum(key in entry for key in ("nexus", "source", "http")) != 1 or ("above" in entry) == ("replaces" in entry) or "why" not in entry:
            sys.exit(f"manifest: {name} needs one of nexus/source/http, one of above/replaces, and why")
        if "hook" in entry:
            hook = Path(entry["hook"])
            if hook.is_absolute() or hook.suffix != ".py" or not (ROOT / hook).resolve().is_relative_to(ROOT.resolve()):
                sys.exit(f"manifest: {name} hook must be a Python file inside the repository")
    for entry in manifest.get("root", []):
        if sum(key in entry for key in ("nexus", "http")) != 1 or not {"files", "why"} <= entry.keys():
            sys.exit(f"manifest: [[root]] {entry.get('nexus', entry.get('http'))} needs nexus or http, files and why")
    for pin in manifest.get("pin", []):
        if pin.get("profile") not in {"Skyrim.ini", "SkyrimPrefs.ini"} or not {"set", "why"} <= pin.keys():
            sys.exit("manifest: [[pin]] needs profile = Skyrim.ini or SkyrimPrefs.ini, set and why")
    for entry in manifest.get("remove", []):
        if not {"mod", "paths", "why"} <= entry.keys() or not isinstance(entry["paths"], list):
            sys.exit("manifest: [[remove]] needs mod, paths and why")
    for entry in manifest.get("priority", []):
        if not {"name", "above", "why"} <= entry.keys():
            sys.exit("manifest: [[priority]] needs name, above and why")
    for entry in manifest.get("plugin", []):
        if not {"name", "enabled", "profiles", "why"} <= entry.keys() or type(entry["enabled"]) is not bool:
            sys.exit("manifest: [[plugin]] needs name, enabled = true/false, profiles and why")
        name = entry["name"]
        if Path(name).name != name or Path(name).suffix.lower() not in {".esp", ".esm", ".esl"} or any(c in name for c in "\r\n*"):
            sys.exit(f"manifest: invalid plugin name {name!r}")
        if not isinstance(entry["profiles"], list) or not entry["profiles"] or not all(isinstance(p, str) and p for p in entry["profiles"]):
            sys.exit(f"manifest: {name} needs explicit profile patterns")
    return manifest


def find_archive(mod: int, file: int, game: str) -> Path | None:
    game_name = "SkyrimSE" if game == "skyrimspecialedition" else game
    for meta_path in DOWNLOADS.glob("*.meta"):
        meta = read_meta(meta_path)
        if game == "site":
            matches = meta.get("General", "manualURL", fallback="") == f"https://www.nexusmods.com/site/mods/{mod}?tab=files&file_id={file}"
        else:
            matches = (meta.get("General", "gameName", fallback="").casefold() == game_name.casefold()
                       and meta.get("General", "modID", fallback="") == str(mod)
                       and meta.get("General", "fileID", fallback="") == str(file))
        if matches:
            archive = meta_path.with_suffix("")
            if archive.exists():
                return archive
    return None


def fetch_archive(mod: int, file: int, game: str) -> Path:
    headers = {"Authorization": f"Bearer {download.nexus_token()}",
               "Application-Name": "Wabbajack", "Application-Version": "4.3.2.2"}
    api = f"{API}/{game}/mods/{mod}/files/{file}"
    info = requests.get(f"{api}.json", headers=headers, timeout=30).json()
    link = requests.get(f"{api}/download_link.json", headers=headers, timeout=30).json()[0]["URI"]
    archive = DOWNLOADS / info["file_name"]
    download.fetch(link, archive)
    game_name = "SkyrimSE" if game == "skyrimspecialedition" else game
    if game == "site":
        text = (f"[General]\ngameName=SkyrimSE\n"
                f"manualURL=https://www.nexusmods.com/site/mods/{mod}?tab=files&file_id={file}\n"
                f"prompt=Download {info['file_name']} from the Nexus file page\n")
    else:
        text = (f"[General]\ngameName={game_name}\nmodID={mod}\nfileID={file}\n"
                f"url=\"https://www.nexusmods.com/{game}/mods/{mod}\"\nname={info['name']}\n"
                f"version={info['version']}\n")
    archive.with_name(archive.name + ".meta").write_text(
        text + "installed=true\nuninstalled=false\nremoved=false\n", encoding="utf-8")
    return archive


def fetch_http_archive(url: str, sha256: str, *, filename: str | None = None, headers: list[str] | None = None,
                       dry: bool = False) -> Path | None:
    """Fetch a pinned HTTP archive and its Wabbajack meta; dry runs only verify existing bytes.
    headers are "Name:value" strings that the host requires, such as enbdev.com's Referer."""
    name = filename or Path(unquote(urlsplit(url).path)).name
    if not name or Path(name).name != name or not re.fullmatch(r"[0-9a-fA-F]{64}", sha256):
        raise ValueError("HTTP archives need a basename and a SHA-256 digest")
    archive = DOWNLOADS / name
    if not archive.exists():
        if dry:
            print(f"fetch     http {url}")
            return None
        download.fetch(url, archive, dict(h.split(":", 1) for h in headers or []))
    with archive.open("rb") as stream:
        actual = hashlib.file_digest(stream, "sha256").hexdigest()
    if actual != sha256.lower():
        raise ValueError(f"SHA-256 mismatch for {name}: expected {sha256}, got {actual}")
    if not dry:
        extra = f"directURLHeaders={'|'.join(headers)}\n" if headers else ""
        archive.with_name(archive.name + ".meta").write_text(
            f"[General]\ngameName=SkyrimSE\ndirectURL={url}\n{extra}"
            "installed=true\nuninstalled=false\nremoved=false\n", encoding="utf-8")
    return archive


def unpack(entry: dict, tmp: Path, dry: bool) -> Path | None:
    """Directory holding the entry's source files: the local build, or the archive extracted into tmp."""
    if "source" in entry:
        return ROOT / entry["source"]
    if "http" in entry:
        archive = fetch_http_archive(**entry["http"], dry=dry)
        if archive is None:
            return None
    else:
        mod, file = entry["nexus"]["mod"], entry["nexus"]["file"]
        game = entry["nexus"].get("game", "skyrimspecialedition")
        archive = find_archive(mod, file, game)
        if archive is None:
            if dry:
                print(f"fetch     nexus {mod}/{file}")
                return None
            archive = fetch_archive(mod, file, game)
        expected = entry["nexus"].get("sha256")
        if expected:
            with archive.open("rb") as stream:
                actual = hashlib.file_digest(stream, "sha256").hexdigest()
            if actual != expected.lower():
                raise ValueError(f"SHA-256 mismatch for {archive.name}: expected {expected}, got {actual}")
    subprocess.run([str(SEVENZIP), "x", "-y", f"-o{tmp}", str(archive)], check=True, capture_output=True)
    return tmp


def select(src: Path, files: dict | None) -> dict[str, Path]:
    """Destination path -> source file. `files` maps an archive folder, file or glob to a destination folder
    (or, for a single file, to a destination file name with an extension); later keys win, as later FOMOD files do.
    Matching ignores case, as Windows does."""
    every = sorted(p for p in src.rglob("*") if p.is_file())
    if not files:
        return {p.relative_to(src).as_posix(): p for p in every}
    picked: dict[str, tuple[str, Path]] = {}
    for pattern, dest in files.items():
        pat = pattern.strip("/").casefold()
        glob = any(c in pat for c in "*?[")
        base = pat.rpartition("/")[0] if glob else pat
        hits = 0
        for p in every:
            rel = p.relative_to(src).as_posix()
            low = rel.casefold()
            if low == pat:
                renamed = "." in dest.rpartition("/")[2]
                out = dest.strip("/") if renamed else f"{dest.strip('/')}/{rel.rpartition('/')[2]}".lstrip("/")
            elif low.startswith(pat + "/") or (glob and fnmatch.fnmatchcase(low, pat)):
                out = f"{dest.strip('/')}/{rel[len(base) + 1:] if base else rel}".lstrip("/")
            else:
                continue
            picked[out.casefold()] = (out, p)
            hits += 1
        if not hits:
            sys.exit(f"{pattern!r} matches nothing in {src}")
    return dict(picked.values())


def spec(entry: dict, chosen: dict[str, Path]) -> str:
    digest = hashlib.sha1(json.dumps([entry.get("nexus", entry.get("http")), entry.get("files")], sort_keys=True).encode())
    if "source" in entry:
        for dest in sorted(chosen):
            digest.update(dest.encode() + chosen[dest].read_bytes())
    return digest.hexdigest()


def install(entry: dict, dry: bool) -> None:
    name = entry["name"]
    target = MO2 / "mods" / name
    local = select(ROOT / entry["source"], entry.get("files")) if "source" in entry else {}
    if read_meta(target / "meta.ini").get("General", "classicSpec", fallback="") == spec(entry, local):
        print(f"ok        {name}")
        apply_pins(entry, target, dry)
        return
    with tempfile.TemporaryDirectory(dir=None if dry else MO2 / "mods") as tmp:
        src = unpack(entry, Path(tmp) / "src", dry)
        if src is None:
            return
        chosen = select(src, entry.get("files"))
        stage = Path(tmp) / "stage" if dry else target
        if not dry:
            shutil.rmtree(target, ignore_errors=True)
        for dest, path in chosen.items():
            (stage / dest).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, stage / dest)
        if not dry:
            write_mod_meta(entry, target, spec(entry, chosen))
        print(f"{'install' if dry else 'installed'} {name}: {len(chosen)} files"
              + (f" from {entry['source']}" if "source" in entry else ""))
        apply_pins(entry, stage, dry, staged=dry)


def write_mod_meta(entry: dict, target: Path, key: str) -> None:
    if "source" in entry:
        text = f"[General]\ngameName=SkyrimSE\nmodid=0\nversion=\ninstallationFile=\nrepository=\nclassicSpec={key}\n"
    elif "http" in entry:
        archive = fetch_http_archive(**entry["http"], dry=True)
        assert archive is not None
        text = (f"[General]\ngameName=SkyrimSE\nmodid=0\nversion=\ninstallationFile={archive.name}\n"
                f"repository=\nurl={entry['http']['url']}\nclassicSpec={key}\n")
    else:
        mod, file = entry["nexus"]["mod"], entry["nexus"]["file"]
        game = entry["nexus"].get("game", "skyrimspecialedition")
        game_name = "SkyrimSE" if game == "skyrimspecialedition" else game
        archive = find_archive(mod, file, game)
        version = read_meta(archive.with_name(archive.name + ".meta")).get("General", "version", fallback="")
        text = (f"[General]\ngameName={game_name}\nmodid={mod}\nversion={version}\nnewestVersion={version}\n"
                f"installationFile={archive.name}\nrepository=Nexus\n"
                f"url=https://www.nexusmods.com/{game}/mods/{mod}\nclassicSpec={key}\n\n"
                f"[installedFiles]\nsize=1\n1\\modid={mod}\n1\\fileid={file}\n")
    (target / "meta.ini").write_text(text, encoding="utf-8")


def read_text(path: Path) -> tuple[str, str]:
    raw = path.read_bytes()
    encoding = "utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig" if raw[:3] == b"\xef\xbb\xbf" else "utf-8"
    return raw.decode(encoding), encoding


def scalar(value, kind: str) -> str:
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, str) and kind != "ini":
        return json.dumps(value)
    return str(value)


def pin_paths(settings: dict, kind: str) -> list[tuple[tuple[str, ...], object]]:
    """("Section", "key") paths from a pin's `set`: "Section.key" (TOML tables split at the last dot, INI sections
    at the first, JSON at every dot), "key" for top-level keys, or { "Section with.dots" = { key = value } }."""
    paths = []
    for name, value in settings.items():
        if isinstance(value, dict):
            paths += [((name, key), v) for key, v in value.items()]
        elif kind == "json":
            paths.append((tuple(name.split(".")), value))
        else:
            sep = name.rfind(".") if kind == "toml" else name.find(".")
            paths.append(((name[:sep], name[sep + 1:]) if sep >= 0 else ("", name), value))
    return paths


def pin_section(text: str, path: tuple[str, ...], value, kind: str) -> str:
    """INI or TOML: set key in [section], editing the line in place or adding it at the end of the section."""
    (section, key), lines = path, text.splitlines()
    same = (lambda a, b: a == b) if kind == "toml" else (lambda a, b: a.casefold() == b.casefold())
    current, insert_at, done = "", 0 if section == "" else None, False
    for i, line in enumerate(lines):
        head = re.fullmatch(r"\s*\[([^\]]+)\]\s*(?:[;#].*)?", line)
        if head:
            if same(current, section) and insert_at is not None:
                break
            current = head.group(1).strip()
            insert_at = i + 1 if same(current, section) else insert_at
            continue
        m = re.match(r"(\s*)([^=;#\s][^=]*?)(\s*=\s*)(.*?)(\s+[;#].*)?$", line)
        if m and same(current, section):
            if same(m.group(2), key):
                lines[i] = f"{m.group(1)}{m.group(2)}{m.group(3)}{scalar(value, kind)}{m.group(5) or ''}"
                done = True
                break
            insert_at = i + 1
    if not done:
        if insert_at is None:
            lines += ["", f"[{section}]"]
            insert_at = len(lines)
        lines.insert(insert_at, f"{key} = {scalar(value, kind)}")
    return "\n".join(lines) + ("\n" if text.endswith("\n") or not text else "")


JSON_TOKEN = re.compile(r'/\*.*?\*/|//[^\n]*|"(?:[^"\\]|\\.)*"|[{}\[\],:]|[^\s{}\[\],:"/]+', re.S)


def pin_json(text: str, path: tuple[str, ...], value) -> str:
    """JSON with comments: replace the value token at an object path, keeping the layout."""
    stack, key, after_colon = [], None, False
    for m in JSON_TOKEN.finditer(text):
        tok = m.group()
        if tok.startswith(("/*", "//")):
            continue
        if tok in "{[":
            stack.append(key if after_colon else None)
            key, after_colon = None, False
        elif tok in "}]":
            stack.pop()
        elif tok == ":":
            after_colon = True
        elif tok == ",":
            key, after_colon = None, False
        elif after_colon:
            if tuple(k for k in stack + [key] if k is not None) == path:
                return text[:m.start()] + json.dumps(value) + text[m.end():]
            after_colon = False
        else:
            key = json.loads(tok) if tok.startswith('"') else tok
    sys.exit(f"pin {'.'.join(path)!r}: no such JSON key")


def apply_pins(entry: dict, own: Path, dry: bool, staged: bool = False) -> None:
    """Set each pinned key in a file of the entry's mod (or of `mod`). Files keep their encoding and line endings;
    a dry run edits only staged copies."""
    for pin in entry.get("pins", []):
        folder = MO2 / "mods" / pin["mod"] if "mod" in pin else own
        path = folder / pin["file"]
        text, encoding = read_text(path) if path.exists() else ("", "utf-8")
        newline = "\r\n" if "\r\n" in text else "\n"
        new = text = text.replace("\r\n", "\n")
        kind = {".json": "json", ".toml": "toml"}.get(path.suffix.lower(), "ini")
        changed = []
        for keys, value in pin_paths(pin["set"], kind):
            edited = pin_json(new, keys, value) if kind == "json" else pin_section(new, keys, value, kind)
            if edited != new:
                changed.append(f"{'.'.join(k for k in keys if k)}={scalar(value, kind)}")
            new = edited
        if not changed:
            continue
        print(f"pin       {pin.get('mod', entry['name'])}/{pin['file']}: {', '.join(changed)}")
        if not dry or (staged and folder == own):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(new.replace("\n", newline), encoding=encoding, newline="")


def install_root(entry: dict, dry: bool, game: Path = GAME) -> None:
    """Copy archive files into the supplied game folder and delete obsolete ones."""
    with tempfile.TemporaryDirectory() as tmp:
        src = unpack(entry, Path(tmp), dry)
        for dest, path in (select(src, entry["files"]) if src else {}).items():
            target = game / dest
            if target.exists() and target.read_bytes() == path.read_bytes():
                continue
            print(f"root      {dest}")
            if not dry:
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, target)
    for name in entry.get("remove", []):
        if (game / name).exists():
            print(f"root rm   {name}")
            if not dry:
                (game / name).unlink()


def remove_files(entry: dict, dry: bool) -> None:
    """Delete only the named files inside one installed mod; missing files are already removed."""
    mod = entry["mod"]
    if not mod or mod in {".", ".."} or Path(mod).name != mod:
        raise ValueError(f"remove: invalid mod name {mod!r}")
    folder = (MO2 / "mods" / mod).resolve()
    targets = []
    for name in entry["paths"]:
        path = (folder / name).resolve()
        if not name or any(c in name for c in "*?[") or path == folder or not path.is_relative_to(folder):
            raise ValueError(f"remove: {name!r} is not a specific file inside {mod}")
        targets.append((name, path))
    for name, path in targets:
        if path.is_file():
            print(f"remove    {mod}/{name}")
            if not dry:
                path.unlink()


def apply_overlay(dry: bool) -> None:
    """Copy overlay/<mod>/... over the installed mods byte for byte, as UTF-8. {MO2} becomes the instance path,
    JSON-escaped, because tools such as Pandora need absolute paths."""
    mo2 = str(MO2).replace("\\", "\\\\")
    for src in OVERLAY.rglob("*"):
        if src.is_file():
            dst = MO2 / "mods" / src.relative_to(OVERLAY)
            data = src.read_bytes().decode("utf-8").replace("{MO2}", mo2).encode("utf-8")
            if dst.exists() and dst.read_bytes() == data:
                continue
            print(f"overlay   {src.relative_to(OVERLAY)}")
            if not dry:
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(data)


def matches_profile(entry: dict, profile: Path) -> bool:
    return any(fnmatch.fnmatchcase(profile.name, pattern) for pattern in entry.get("profiles", ["*"]))


def update_modlist(path: Path, mods: list[dict], disabled: set[str], dry: bool) -> None:
    mods = [entry for entry in mods if matches_profile(entry, path.parent)]
    old = path.read_text(encoding="utf-8").splitlines()
    lines = list(old)
    for entry in mods:
        lines = [l for l in lines if l[1:] != entry["name"]]
        anchor_name = entry.get("above") or entry["replaces"][0]
        anchor = next((i for i, l in enumerate(lines) if l[1:] == anchor_name), None)
        if anchor is None:
            sys.exit(f"{path}: '{anchor_name}' not found for {entry['name']}")
        lines.insert(anchor, "+" + entry["name"])
    lines = ["-" + l[1:] if l[1:] in disabled else l for l in lines]
    if lines == old:
        return
    if dry:
        changes = [f"{entry['name']} above {entry.get('above') or entry['replaces'][0]}" for entry in mods]
        changes.extend("-" + name for name in sorted(disabled) if "+" + name in old)
        print(f"modlist   {path.parent.name}: " + ", ".join(changes))
    else:
        path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\r\n")
        print(f"updated   {path.parent.name}")


def load_hook(entry: dict):
    path = ROOT / entry["hook"]
    name = "_classic_hook_" + hashlib.sha1(entry["hook"].encode()).hexdigest()
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ValueError(f"Cannot import manifest hook: {entry['hook']}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    if not all(callable(getattr(module, method, None)) for method in ("preflight", "apply")):
        raise ValueError(f"Manifest hook needs preflight(mo2, dry) and apply(mo2, dry): {entry['hook']}")
    return module


def update_plugins(profile: Path, entries: list[dict], dry: bool) -> None:
    selected = [entry for entry in entries if any(fnmatch.fnmatchcase(profile.name, pattern) for pattern in entry["profiles"])]
    if not selected:
        return
    prepared = []
    for filename in ("plugins.txt", "loadorder.txt"):
        path = profile / filename
        if not path.is_file():
            raise ValueError(f"Missing profile plugin file: {path}")
        original, encoding = read_text(path)
        lines = original.splitlines()
        for entry in selected:
            key = entry["name"].casefold()
            index = next((i for i, line in enumerate(lines) if line.lstrip("*").casefold() == key), None)
            if index is not None:
                if filename == "plugins.txt":
                    lines[index] = ("*" if entry["enabled"] else "") + lines[index].lstrip("*")
            elif entry["enabled"]:
                anchor = entry.get("after")
                if anchor is None:
                    index = len(lines)
                else:
                    found = next((i for i, line in enumerate(lines) if line.lstrip("*").casefold() == anchor.casefold()), None)
                    if found is None:
                        raise ValueError(f"{path}: insertion anchor {anchor!r} not found for {entry['name']}")
                    index = found + 1
                lines.insert(index, ("*" if filename == "plugins.txt" else "") + entry["name"])
        newline = "\r\n" if "\r\n" in original else "\n"
        text = newline.join(lines) + (newline if original.endswith(("\r", "\n")) or not original else "")
        if text != original:
            prepared.append((path, text, encoding))
    for path, text, encoding in prepared:
        if not dry:
            path.write_bytes(text.encode(encoding))
        print(f"{'plugins' if dry else 'updated'}   {profile.name}/{path.name}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="print the planned changes; touch nothing")
    parser.add_argument("--only", action="append", metavar="MOD", help="apply only this manifest mod or priority; skip global overlays, removals and pins")
    args = parser.parse_args()
    dry = args.dry_run
    manifest = load_manifest()
    if args.only:
        missing = set(args.only) - {entry["name"] for key in ("mod", "priority") for entry in manifest.get(key, [])}
        if missing:
            parser.error(f"Unknown manifest mods: {', '.join(sorted(missing))}")
        manifest = {"mod": [entry for entry in manifest.get("mod", []) if entry["name"] in args.only],
                    "priority": [entry for entry in manifest.get("priority", []) if entry["name"] in args.only],
                    "plugin": [entry for entry in manifest.get("plugin", []) if entry.get("mod") in args.only]}
    if not dry and instance_processes(MO2):
        sys.exit(f"Close MO2 and Skyrim in {MO2} first; MO2 rewrites modlist.txt on exit.")
    mods = []
    for entry in manifest.get("mod", []):
        if "source" in entry and not (ROOT / entry["source"]).is_dir():
            print(f"skipped   {entry['name']}: build {entry['source']} first (plugins\\build.cmd)")
        else:
            mods.append(entry)
    hooks = {entry["name"]: load_hook(entry) for entry in mods if "hook" in entry}
    for entry in mods:
        hook = hooks.get(entry["name"])
        if hook:
            hook.preflight(MO2, dry)
    for entry in mods:
        install(entry, dry)
        hook = hooks.get(entry["name"])
        if hook:
            hook.apply(MO2, dry)
    for entry in manifest.get("root", []):
        install_root(entry, dry)
    if not args.only:
        apply_overlay(dry)
        for entry in manifest.get("remove", []):
            remove_files(entry, dry)
    profile_pins = [{"file": pin["profile"], "set": pin["set"]} for pin in manifest.get("pin", [])]
    for modlist in sorted((MO2 / "profiles").glob("*/modlist.txt")):
        apply_pins({"name": modlist.parent.name, "pins": profile_pins}, modlist.parent, dry)
        profile_mods = [entry for entry in mods if matches_profile(entry, modlist.parent)]
        disabled = ({entry["name"] for entry in manifest.get("disable", []) if matches_profile(entry, modlist.parent)}
                    | {name for entry in profile_mods for name in entry.get("replaces", [])})
        update_modlist(modlist, profile_mods, disabled, dry)
        enabled = {line[1:] for line in modlist.read_text(encoding="utf-8").splitlines() if line.startswith("+")}
        priorities = [entry for entry in manifest.get("priority", []) if entry["name"] in enabled]
        update_modlist(modlist, priorities, set(), dry)
        update_plugins(modlist.parent, [entry for entry in manifest.get("plugin", [])
                                      if "mod" not in entry or entry["mod"] in {mod["name"] for mod in profile_mods}], dry)


if __name__ == "__main__":
    main()
