"""Derive drawable, transparent menu logos without changing their geometry."""
from __future__ import annotations

import hashlib
from pathlib import Path
import sys

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "fix/monsters"))
from nif import patch_textures

SOURCE_SHA256 = "b2e3fb4d9c42f8360586a4fe86d718f0f79ec5a5f68142ac8eadc213b127dba7"
SOURCE_TEXTURE = r"textures\interface\objects\MAINMENUWALLPAPER.dds"
TEXTURE = r"textures\esui\menu-transparent.dds"
LOGOS = ("logo.nif", "logo01ae.nif", "logo02ae.nif")


def build(source: bytes, output: Path) -> dict[str, str]:
    if hashlib.sha256(source).hexdigest() != SOURCE_SHA256:
        raise ValueError("Main Menu Replacer logo differs from its pinned hash")
    mesh = patch_textures(source, [{"block": 4, "texture_slot": 0,
                                    "old": SOURCE_TEXTURE, "new": TEXTURE}])
    texture = output / Path(TEXTURE.replace("\\", "/"))
    texture.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGBA", (4, 4), (0, 0, 0, 0)).save(texture)
    files = [texture]
    for name in LOGOS:
        path = output / "meshes/interface/logo" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(mesh)
        files.append(path)
    return {path.relative_to(output).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in files}
