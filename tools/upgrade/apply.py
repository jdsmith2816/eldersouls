"""Apply tools/upgrade/manifest.toml to the MO2 instance. Safe to rerun; MO2 must be closed.

Usage: python tools/upgrade/apply.py
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import tomllib
from configparser import ConfigParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "reconstruct"))
import download  # noqa: E402
from paths import DOWNLOADS, MO2, SEVENZIP  # noqa: E402

import requests  # noqa: E402

MANIFEST = Path(__file__).with_name("manifest.toml")
OVERLAY = Path(__file__).with_name("overlay")
API = "https://api.nexusmods.com/v1/games/skyrimspecialedition/mods"


def mo2_running() -> bool:
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq ModOrganizer.exe"], capture_output=True, text=True).stdout
    return "ModOrganizer.exe" in out


def read_meta(path: Path) -> ConfigParser:
    meta = ConfigParser(interpolation=None, strict=False)
    if path.exists():
        meta.read(path, encoding="utf-8")
    return meta


def find_archive(mod: int, file: int) -> Path | None:
    for meta_path in DOWNLOADS.glob("*.meta"):
        meta = read_meta(meta_path)
        if meta.get("General", "modID", fallback="") == str(mod) and meta.get("General", "fileID", fallback="") == str(file):
            archive = meta_path.with_suffix("")
            if archive.exists():
                return archive
    return None


def fetch_archive(mod: int, file: int) -> Path:
    headers = {"Authorization": f"Bearer {download.nexus_token()}",
               "Application-Name": "Wabbajack", "Application-Version": "4.3.2.2"}
    info = requests.get(f"{API}/{mod}/files/{file}.json", headers=headers, timeout=30).json()
    link = requests.get(f"{API}/{mod}/files/{file}/download_link.json", headers=headers, timeout=30).json()[0]["URI"]
    archive = DOWNLOADS / info["file_name"]
    download.fetch(link, archive)
    archive.with_name(archive.name + ".meta").write_text(
        f"[General]\ngameName=SkyrimSE\nmodID={mod}\nfileID={file}\n"
        f"url=\"https://www.nexusmods.com/skyrimspecialedition/mods/{mod}\"\nname={info['name']}\n"
        f"version={info['version']}\ninstalled=true\nuninstalled=false\nremoved=false\n", encoding="utf-8")
    return archive


def install(entry: dict) -> None:
    name, mod, file = entry["name"], entry["nexus"]["mod"], entry["nexus"]["file"]
    target = MO2 / "mods" / name
    if read_meta(target / "meta.ini").get("installedFiles", "1\\fileid", fallback="") == str(file):
        print(f"ok        {name}")
        return
    archive = find_archive(mod, file) or fetch_archive(mod, file)
    version = read_meta(archive.with_name(archive.name + ".meta")).get("General", "version", fallback="")
    with tempfile.TemporaryDirectory(dir=MO2 / "mods") as tmp:
        subprocess.run([str(SEVENZIP), "x", "-y", f"-o{tmp}", str(archive)], check=True, capture_output=True)
        shutil.rmtree(target, ignore_errors=True)
        shutil.copytree(tmp, target)
    (target / "meta.ini").write_text(
        f"[General]\ngameName=SkyrimSE\nmodid={mod}\nversion={version}\nnewestVersion={version}\n"
        f"installationFile={archive.name}\nrepository=Nexus\n"
        f"url=https://www.nexusmods.com/skyrimspecialedition/mods/{mod}\n\n"
        f"[installedFiles]\nsize=1\n1\\modid={mod}\n1\\fileid={file}\n", encoding="utf-8")
    print(f"installed {name} from {archive.name}")


def apply_overlay() -> None:
    """Copy overlay/<mod>/... over the installed mods. {MO2} becomes the instance path,
    JSON-escaped, because tools such as Pandora need absolute paths."""
    mo2 = str(MO2).replace("\\", "\\\\")
    for src in OVERLAY.rglob("*"):
        if src.is_file():
            dst = MO2 / "mods" / src.relative_to(OVERLAY)
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(src.read_text(encoding="utf-8").replace("{MO2}", mo2), encoding="utf-8")
            print(f"overlay   {src.relative_to(OVERLAY)}")


def update_modlist(path: Path, mods: list[dict], disabled: list[str]) -> None:
    lines = path.read_text(encoding="utf-8").splitlines()
    for entry in mods:
        lines = [l for l in lines if l[1:] != entry["name"]]
        anchor = next((i for i, l in enumerate(lines) if l[1:] == entry["above"]), None)
        if anchor is None:
            sys.exit(f"{path}: '{entry['above']}' not found for {entry['name']}")
        lines.insert(anchor, "+" + entry["name"])
    lines = ["-" + l[1:] if l[1:] in disabled else l for l in lines]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\r\n")


def main() -> None:
    if mo2_running():
        sys.exit("Close MO2 first; it rewrites modlist.txt on exit.")
    manifest = tomllib.loads(MANIFEST.read_text(encoding="utf-8"))
    mods, disabled = manifest.get("mod", []), [d["name"] for d in manifest.get("disable", [])]
    for entry in mods:
        install(entry)
    apply_overlay()
    for modlist in sorted((MO2 / "profiles").glob("*/modlist.txt")):
        update_modlist(modlist, mods, disabled)
        print(f"updated   {modlist.parent.name}")


if __name__ == "__main__":
    main()
