"""Fit the pinned red lettering to an existing near=10 frame without launching Skyrim."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
from pathlib import Path
import struct

import cv2
import numpy as np
from PIL import Image

TEXTURE_SHA256 = "1cad56c5387af409ba284d93baf795e78ffb5bd1c16b4a5f4497d775b98e5e3d"


def texture_image(path: Path) -> Image.Image:
    data = bytearray(path.read_bytes())
    if hashlib.sha256(data).hexdigest() != TEXTURE_SHA256:
        raise ValueError("The death DDS differs from the pinned original")
    # BC1 sRGB uses the same blocks as UNORM, which Pillow can decode.
    struct.pack_into("<I", data, 128, 71)
    return Image.open(io.BytesIO(data)).convert("RGB")


def measure(texture: Path, frame: Path) -> dict:
    art = np.asarray(texture_image(texture), dtype=np.float32)[:, :, 0]
    bounds = Image.fromarray((art > 40).astype(np.uint8)).getbbox()
    left, top, right, bottom = bounds
    art = art[top:bottom, left:right]
    image = np.asarray(Image.open(frame).convert("RGB"), dtype=np.float32)
    excess = image[:, :, 0] - (image[:, :, 1] + image[:, :, 2]) / 2
    region = excess[300:570, 150:1110]
    best = (-1, None)
    for width in range(790, 891, 2):
        for height in range(125, 161, 2):
            template = cv2.resize(art, (width, height), interpolation=cv2.INTER_LINEAR)
            score = cv2.matchTemplate(region, template, cv2.TM_CCOEFF_NORMED)
            _, maximum, _, location = cv2.minMaxLoc(score)
            if maximum > best[0]:
                best = maximum, (location[0] + 150, location[1] + 300, width, height)
    x, y, width, height = best[1]
    scale_x, scale_y = width / (right - left), height / (bottom - top)
    return {
        "frame": frame.as_posix(), "frameSha256": hashlib.sha256(frame.read_bytes()).hexdigest(),
        "textureSha256": TEXTURE_SHA256, "textureRedBounds": list(bounds),
        "fitRedBounds": [x, y, x + width, y + height], "redCorrelation": best[0],
        "textureScreenSize": [1024 * scale_x, 1024 * scale_y],
        "originalTextCenter": [x + width / 2, y + height / 2],
        "method": "Normalized correlation of DDS red channel against frame red excess; 2 pixel search grid",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--texture", required=True, type=Path)
    parser.add_argument("--frame", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    result = measure(args.texture, args.frame)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
