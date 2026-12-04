"""Point the compile's downloads at sources players can still reach.

Archives whose original Nexus file or Wabbajack CDN link is gone either move to the asset
prerelease (authors permit uploads with credit), switch to another live source, or lose their
.meta so the compiler sources those files elsewhere. Default: report only. --apply uploads the
rehosted archives with gh, rewrites their metas and parks the unusable metas as .meta.unavailable.
"""
from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "reconstruct"))
from paths import DOWNLOADS

REPO = "jdsmith2816/eldersouls"
TAG = "classic-assets-2026-12-03"
# Original archives whose authors permit uploads to other sites with credit; README.md credits them.
REHOST = {
    "BriDO - Cannibal Draugr Patch-26188-3-0-1604498185.7z": "Briraka; Cannibal Draugr meshes by opusGlass",
    "Sovngarde HD 2K-15891-3-0-1543961316.7z": "LoD7995",
    "Dwemer Gates Don't Reset-26331-1-2-5-1608318950.7z": "tarlazo",
    "Forceful Tongue - Dragonborn Perk Tree-41950-1-2-1611346630.7z": "Delta",
    "Nilheim-39498-1-0-0-1597663397.7z": "tarlazo",
    "Skyrim_Particle_Patch_for_ENB-SSE-27-04-2020.zip": "mindflux",
}
# The original file is still served by Nexus under another game domain (byte-identical).
NEXUS = {"Awesome Apiaries v2.7z": ("Skyrim", 66263, 1000199093)}
# Sources that answered 403 or 404, or dead Wabbajack CDN links; their files must come from elsewhere.
UNAVAILABLE = {
    (26188, 168584), (38480, 162682), (37956, 172319), (38480, 179706), (2246, 2926), (41950, 181112),
    (26331, 174984), (3036, 14609), (43866, 184025), (27333, 175536), (39498, 156103), (31612, 195409),
    (32161, 198097), (22551, 179977), (15891, 74162), (14352, 42387), (6837, 189152), (22551, 184005),
    (43188, 180233), (6414, 15009), (11626, 31757), (16804, 101629), (7688, 19309),
}
# Wabbajack CDN links that are unresolvable or serve wrong bytes; other CDN links still work.
DEAD_URLS = (
    "https://wabbajack.b-cdn.net/deorder_plugins-1.1.zip_bd9e64e9",
    "https://wabbajack.b-cdn.net/Netch%20&%20Siltstrider%20HD%202K%20v2.7z_2f3e8c8b",
    "https://wabbajack-mirror.b-cdn.net/7c26a992e538329c",
    "https://wabbajack.b-cdn.net/UHD Dragons 4-8K-58461-1-80.7z_7c7f454c",
    # Serves bytes that no longer match the archive; the packaged Windhelm HD assets replace it.
    "https://authored-files.wabbajack.org/Windhelm%20HD%20Retexture-86f19d85",
)


def asset_name(name: str) -> str:
    stem, dot, ext = name.rpartition(".")
    return re.sub(r"[^A-Za-z0-9_-]+", "-", stem).strip("-") + dot + ext


def meta_fields(path: Path) -> dict[str, str]:
    return dict(line.split("=", 1) for line in path.read_text(encoding="utf-8-sig").splitlines() if "=" in line)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    actions = []
    for meta in sorted(DOWNLOADS.glob("*.meta")):
        archive = meta.with_suffix("")
        fields = meta_fields(meta)
        if archive.name in REHOST:
            url = f"https://github.com/{REPO}/releases/download/{TAG}/{asset_name(archive.name)}"
            actions.append(("rehost", archive, url))
        elif archive.name in NEXUS:
            actions.append(("nexus", archive, NEXUS[archive.name]))
        elif (fields.get("modID", "").isdigit() and fields.get("fileID", "").isdigit()
              and (int(fields["modID"]), int(fields["fileID"])) in UNAVAILABLE) \
                or fields.get("directURL", "").startswith(DEAD_URLS):
            actions.append(("park", archive, None))
    for kind, archive, detail in actions:
        print(f"{kind:7} {archive.name}" + (f" -> {detail}" if detail else ""))
    if not args.apply:
        return
    for kind, archive, detail in actions:
        meta = archive.with_name(archive.name + ".meta")
        if kind == "rehost":
            asset = asset_name(archive.name)
            listed = subprocess.run(["gh", "release", "view", TAG, "--repo", REPO, "--json", "assets", "-q",
                                     ".assets[].name"], capture_output=True, text=True, check=True).stdout.split()
            if asset not in listed:
                # GitHub names an asset after the uploaded file, so upload a copy under the safe name.
                with tempfile.TemporaryDirectory() as tmp:
                    copy = Path(tmp) / asset
                    shutil.copyfile(archive, copy)
                    subprocess.run(["gh", "release", "upload", TAG, str(copy), "--repo", REPO], check=True)
                listed = subprocess.run(["gh", "release", "view", TAG, "--repo", REPO, "--json", "assets", "-q",
                                         ".assets[].name"], capture_output=True, text=True, check=True).stdout.split()
                if asset not in listed:
                    sys.exit(f"GitHub stored {archive.name} under another name; expected {asset}")
            meta.write_text(f"[General]\ngameName=SkyrimSE\ndirectURL={detail}\n"
                            "installed=true\nuninstalled=false\nremoved=false\n", encoding="utf-8")
        elif kind == "nexus":
            game, mod, file = detail
            meta.write_text(f"[General]\ngameName={game}\nmodID={mod}\nfileID={file}\n"
                            "installed=true\nuninstalled=false\nremoved=false\n", encoding="utf-8")
        else:
            meta.replace(meta.with_name(meta.name + ".unavailable"))


if __name__ == "__main__":
    main()
