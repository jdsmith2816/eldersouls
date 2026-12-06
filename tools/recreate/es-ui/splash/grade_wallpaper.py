"""Render the hash-pinned menu artwork with the saved banner grade."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
from pathlib import Path
import struct
import sys

import cv2
import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "reconstruct"))
from paths import MO2, ROOT

TEXTURE = "Elder Souls - Main Menu Replacer/textures/interface/objects/Mainmenuwallpaper.dds"
TEXTURE_SHA256 = "1267dbbd5f0877346556c1079fee42674d649eb6de2c388001c083da32487fc1"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def decode_texture(texture: bytes) -> np.ndarray:
    data = bytearray(texture)
    if hashlib.sha256(data).hexdigest() != TEXTURE_SHA256:
        raise ValueError("Wallpaper differs from the pinned original")
    if data[:4] != b"DDS " or struct.unpack_from("<I", data, 128)[0] != 72:
        raise ValueError("Expected BC1 sRGB DDS")
    struct.pack_into("<I", data, 128, 71)
    return np.asarray(Image.open(io.BytesIO(data)).convert("RGB"), dtype=np.float32) / 255


def features(rgb: np.ndarray) -> np.ndarray:
    r, g, b = np.moveaxis(rgb, -1, 0)
    return np.stack((r, g, b, r*r, g*g, b*b, r*g, r*b, g*b), axis=-1)


def spatial_basis(basis: np.ndarray, rgb: np.ndarray, radius: float,
                  threshold: float, blend: float, glow: float, vignette: float,
                  radial: np.ndarray) -> np.ndarray:
    luminance = rgb @ np.array([.2126, .7152, .0722], dtype=np.float32)
    weight = np.clip((luminance - threshold) / max(1 - threshold, .01), 0, 1)
    weight = weight * weight * (3 - 2 * weight)
    soft = cv2.GaussianBlur(basis, (0, 0), radius)
    halo = cv2.GaussianBlur(basis * weight[..., None], (0, 0), radius)
    result = basis + blend * weight[..., None] * (soft - basis) + glow * halo
    return result * (1 - vignette * radial[..., None])


def radial_field(shape: tuple[int, int]) -> np.ndarray:
    y, x = np.indices(shape, dtype=np.float32)
    # The artwork occupies rows 376:1384 of the padded 2048-square source.
    return np.clip(((x - 1024) / 1024)**2 + ((y - 880) / 504)**2, 0, 2) / 2


def base_grade(rgb: np.ndarray, parameters: dict) -> np.ndarray:
    p = parameters["spatial"]
    basis = spatial_basis(features(rgb), rgb, p["radius_source_pixels"],
                          p["threshold"], p["blend"], p["glow"], p["vignette"],
                          radial_field(rgb.shape[:2]))
    return np.clip(basis @ np.asarray(parameters["rgb_polynomial_coefficients"], dtype=np.float32), 0, 1)


def bernstein(values: np.ndarray, degree: int) -> np.ndarray:
    return np.stack([math.comb(degree, i) * values**i * (1 - values)**(degree-i)
                     for i in range(degree + 1)], axis=-1).astype(np.float32)


def colour_fields(shape: tuple[int, int], field: dict) -> tuple[np.ndarray, np.ndarray]:
    degree = field["degree"]
    count = (degree + 1)**2
    coefficients = np.asarray(field["coefficients"], dtype=np.float32)
    bx = bernstein(np.clip(np.arange(shape[1], dtype=np.float32) / 2048, 0, 1), degree)
    by = bernstein(np.clip((np.arange(shape[0], dtype=np.float32) - 376) / 1008, 0, 1), degree)
    return tuple(np.einsum("yi,xj,ijc->yxc", by, bx,
                          coefficients[start:start+count].reshape(degree+1, degree+1, 3),
                          optimize=True) for start in (0, count))


def grade(rgb: np.ndarray, parameters: dict) -> np.ndarray:
    p = parameters["preprocess"]
    clean = cv2.bilateralFilter(rgb, p["diameter"], p["sigma_colour_255"] / 255, p["sigma_space"])
    base = base_grade(clean, parameters)
    gain, offset = colour_fields(rgb.shape[:2], parameters["banner_field"])
    luminance = base @ np.array([.2126, .7152, .0722], dtype=np.float32)
    gate = np.clip(luminance / parameters["banner_field"]["black_gate"], 0, 1)
    gate = gate * gate * (3 - 2 * gate)
    return np.clip(base * gain + offset * gate[..., None], 0, 1)


def warp(image: np.ndarray, homography: np.ndarray, size: tuple[int, int]) -> np.ndarray:
    return cv2.warpPerspective(image, homography, size, flags=cv2.INTER_LINEAR)


def pixels(image: np.ndarray) -> np.ndarray:
    return np.clip(image * 255, 0, 255).astype(np.uint8)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--texture", type=Path, default=MO2 / "mods" / TEXTURE)
    parser.add_argument("--parameters", type=Path, default=HERE / "grade_parameters.json")
    parser.add_argument("--output", type=Path, default=ROOT / ".scratch/menu-grade2")
    args = parser.parse_args()
    if not args.output.resolve().is_relative_to(ROOT / ".scratch"):
        raise ValueError("Generated artwork must remain under .scratch")
    args.output.mkdir(parents=True, exist_ok=True)
    raw = decode_texture(args.texture.read_bytes())
    parameters = json.loads(args.parameters.read_text(encoding="utf-8"))
    Image.fromarray(pixels(grade(raw, parameters))).save(args.output / "graded-wallpaper.png")


if __name__ == "__main__":
    main()
