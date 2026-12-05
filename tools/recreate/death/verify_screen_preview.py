"""Check screenshots captured from Ruffle executing the built death-screen actions."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image

from build_screen import unpack_movie


def verify(directory: Path) -> dict:
    production = directory / "Interface/ElderSouls/DeathScreen.swf"
    production_tags = unpack_movie(production.read_bytes())[1]
    preview_tags = unpack_movie((directory / "preview.swf").read_bytes())[1]
    production_actions = next(payload for code, payload in production_tags if code == 12)
    preview_actions = next(payload for code, payload in preview_tags if code == 12)
    if production_actions != preview_actions:
        raise ValueError("The preview changed the production action bytes")
    if [tag for tag in production_tags if tag[0] in (36, 32, 39, 56)] != [tag for tag in preview_tags if tag[0] in (36, 32, 39, 56)]:
        raise ValueError("The preview changed the embedded lettering definitions")
    rows = []
    for width, height in ((1280, 720), (2560, 1080)):
        title = np.asarray(Image.open(directory / f"title-{width}x{height}.png").convert("RGB"))
        black = np.asarray(Image.open(directory / f"both-{width}x{height}.png").convert("RGB"))
        if title.shape != (height, width, 3) or black.shape != title.shape:
            raise ValueError("Screenshot viewport size differs")
        if np.any(black):
            raise ValueError("The fully opaque black layer left visible pixels")
        background = np.array([52, 86, 120])
        if not np.array_equal(title[0, 0], background) or not np.array_equal(title[height // 4, width // 2], background):
            raise ValueError("Embedded bitmap margins changed the preview scene")
        y, x = np.where(title[:, :, 0].astype(int) - background[0] > 40)
        bounds = [int(x.min()), int(y.min()), int(x.max() + 1), int(y.max() + 1)]
        expected = np.array([842, 147]) * height / 720
        actual = np.array([bounds[2] - bounds[0], bounds[3] - bounds[1]])
        center = np.array([(bounds[2] + bounds[0]) / 2, (bounds[3] + bounds[1]) / 2])
        if np.any(np.abs(actual - expected) > 3) or np.any(np.abs(center - [width / 2, height / 2]) > 2):
            raise ValueError(f"Title bounds differ at {width}x{height}: {bounds}")
        rows.append({"viewport": [width, height], "letterBounds": bounds,
                     "expectedLetterSize": expected.tolist(), "blackAllPixelsZero": True,
                     "additiveMarginsPreserveScene": True})
    result = {"renderer": "Ruffle 0.8.0 self-hosted, Chromium", "rows": rows,
              "productionActionsPreserved": True, "embeddedBitmapPreserved": True,
              "limitation": "Preview renders the production embedded bitmap against an in-movie blue backdrop; Skyrim's game-scene composition remains a runtime gate."}
    (directory / "preview-verification.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    print(json.dumps(verify(args.directory), indent=2))


if __name__ == "__main__":
    main()
