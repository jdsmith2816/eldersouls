"""Build the AS2 death screen with transparent lettering from the pinned Nexus archive."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
from pathlib import Path
import shutil
import struct
import sys
import subprocess
import tempfile
import zlib
import zipfile

from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
TEXTURE_SHA256 = "40422663d7f3dc7707c28940817a2742d545a0ede831b7e180997fb3d6986c12"
SOURCE_ARCHIVE_SHA256 = "4b26939635da3ad86525098a653a164b9c59fd190b6053fddb75d8671d9c0a31"
FFDEC_SHA256 = "3f1b1993a8ab34d4910192931236074d2c69db23e23d69cd16848c851b1995c3"
LIB_SHA256 = "4b18b5bcbe68fa3e2457bf5c67b15b2eb8092165062dc8063e675baaa3e198bb"
LINKAGE = "ESDeathLettering"
ARCHIVE_TEXTURE = "You Died v1.0 - Soulsborne Replacer/Data/textures/re deathscreen/redeathfx.dds"
ART_WIDTH = 1036.3076923076924
ART_HEIGHT = 1115.0222222222221
SYMBOLS = ("setLayer", "clear", "resize", "youDied", "black", "add", "attachMovie", LINKAGE,
           "DeathScreenReady", "DeathScreenLayerDone", "DeathScreenError", "ExternalInterface")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tag(code: int, data: bytes = b"") -> bytes:
    return struct.pack("<H", code * 64 + min(len(data), 63)) + (struct.pack("<I", len(data)) if len(data) >= 63 else b"") + data


def bits_bytes(bits: str) -> bytes:
    return int(bits.ljust((len(bits) + 7) // 8 * 8, "0"), 2).to_bytes((len(bits) + 7) // 8, "big")


def bitmap_assets(image: Image.Image) -> bytes:
    if image.size != (1024, 1024):
        raise ValueError("Expected the original 1024-square lettering")
    rgba = image.convert("RGBa").tobytes()
    argb = bytearray(len(rgba))
    for channel in range(4):
        argb[channel::4] = rgba[(channel - 1) % 4::4]
    bitmap = struct.pack("<HBHH", 1, 5, 1024, 1024) + zlib.compress(argb, 9)
    rect = bits_bytes("10000" + "".join(format(v, "016b") for v in (0, 20480, 0, 20480)))
    matrix = bits_bytes("1" + "10110" + format(20 << 16, "022b") * 2 + "0" + "00000")
    # One clipped bitmap fill and a clockwise square, in twips.
    records = "000011" + "00000" + "1"
    for vertical, delta in ((0, 20480), (1, 20480), (0, -20480), (1, -20480)):
        records += "11" + "1110" + "0" + str(vertical) + format(delta & 65535, "016b")
    shape = struct.pack("<H", 2) + rect + b"\x01\x41\x01\x00" + matrix + b"\x00\x10" + bits_bytes(records + "000000")
    sprite = struct.pack("<HH", 3, 1) + tag(26, b"\x06\x01\x00\x02\x00\x00") + tag(1) + tag(0)
    exports = struct.pack("<HH", 1, 3) + LINKAGE.encode() + b"\0"
    return tag(36, bitmap) + tag(32, shape) + tag(39, sprite) + tag(56, exports)


def shell(assets: bytes = b"") -> bytes:
    bits = "10000" + "".join(format(value, "016b") for value in (0, 25600, 0, 14400))
    rect = int(bits.ljust((len(bits) + 7) // 8 * 8, "0"), 2).to_bytes((len(bits) + 7) // 8, "big")
    body = rect + struct.pack("<HH", 30 * 256, 1)
    body += tag(69, struct.pack("<I", 0)) + assets + tag(12, b"\x07\x00") + tag(1) + tag(0)
    return b"FWS\x08" + struct.pack("<I", len(body) + 8) + body


def unpack_movie(data: bytes) -> tuple[bytes, list[tuple[int, bytes]]]:
    if data[:3] not in (b"FWS", b"CWS"):
        raise ValueError("Expected an uncompressed or zlib SWF")
    body = zlib.decompress(data[8:]) if data[:3] == b"CWS" else data[8:]
    if len(body) + 8 != struct.unpack_from("<I", data, 4)[0]:
        raise ValueError("SWF length mismatch")
    offset = (5 + 4 * (body[0] >> 3) + 7) // 8 + 4
    header = body[:offset]
    tags = []
    while offset < len(body):
        value = struct.unpack_from("<H", body, offset)[0]
        offset += 2
        code, size = value >> 6, value & 63
        if size == 63:
            size = struct.unpack_from("<I", body, offset)[0]
            offset += 4
        payload = body[offset:offset + size]
        if len(payload) != size:
            raise ValueError("Truncated SWF tag")
        tags.append((code, payload))
        offset += size
    if not tags or tags[-1][0] != 0:
        raise ValueError("Missing end tag")
    return header, tags


def verify_movie(path: Path) -> dict:
    raw = path.read_bytes()
    header, tags = unpack_movie(raw)
    if header != unpack_movie(shell())[0] or raw[3] != 8:
        raise ValueError("Expected a one-frame 1280x720, 30 fps, SWF8 movie")
    if [code for code, _ in tags] != [69, 36, 32, 39, 56, 12, 1, 0] or tags[0][1] != bytes(4):
        raise ValueError("Expected exactly one embedded bitmap, its shape/sprite export, and AS2 actions")
    bitmap = tags[1][1]
    if struct.unpack_from("<HBHH", bitmap) != (1, 5, 1024, 1024):
        raise ValueError("Unexpected embedded lettering bitmap header")
    pixels = zlib.decompress(bitmap[7:])
    if len(pixels) != 1024 * 1024 * 4 or min(pixels[0::4]) != 0 or max(pixels[0::4]) != 255:
        raise ValueError("Embedded lettering lost its transparent margins or opaque pixels")
    if tags[4][1] != struct.pack("<HH", 1, 3) + LINKAGE.encode() + b"\0":
        raise ValueError("Missing embedded lettering linkage")
    actions = tags[5][1]
    for symbol in SYMBOLS:
        if symbol.encode() + b"\0" not in actions:
            raise ValueError(f"Missing compiled API symbol {symbol}")
    if any(symbol in actions for symbol in (b"img://", b"loadClip\0", b"loadMovie\0", b"MovieClipLoader\0")):
        raise ValueError("The embedded movie still loads an external texture")
    return {"sha256": sha256(path), "bytes": len(raw), "stage": [1280, 720], "fps": 30,
            "swfVersion": 8, "embeddedAssets": 1, "bitmapPixelSha256": hashlib.sha256(pixels).hexdigest(),
            "bitmapSize": [1024, 1024], "symbols": list(SYMBOLS)}


def compile_source(ffdec: Path, source: str, output: Path, work: Path, assets: bytes = b"") -> None:
    work.mkdir(parents=True)
    seed = work / "seed.swf"
    seed.write_bytes(shell(assets))
    scripts = work / "scripts/frame_1"
    scripts.mkdir(parents=True)
    (scripts / "DoAction.as").write_text(source, encoding="utf-8", newline="\n")
    command = ["java", "-Djna.nosys=true", "-jar", str(ffdec.resolve()), "-config", "parallelSpeedUp=0", "-onerror", "abort"]
    result = subprocess.run(command + ["-importScript", str(seed), str(output.resolve()), str(scripts.parent)],
                            capture_output=True, text=True)
    (work / "compile.log").write_text(result.stdout + result.stderr, encoding="utf-8")
    if result.returncode:
        raise RuntimeError(result.stdout + result.stderr)

def resolve_archive(path: Path | None) -> Path:
    if path is not None:
        return path
    sys.path.insert(0, str(ROOT / "tools/upgrade"))
    from apply import fetch_archive, find_archive
    return find_archive(22463, 77757, "skyrimspecialedition") or fetch_archive(22463, 77757, "skyrimspecialedition")



def build(ffdec: Path, source_archive: Path | None, stage: Path, export: Path, preview: Path | None = None) -> dict:
    if sha256(ffdec) != FFDEC_SHA256 or sha256(ffdec.parent / "lib/ffdec_lib.jar") != LIB_SHA256:
        raise ValueError("Expected the pinned FFDec 26.6.0 jar and library")
    source_archive = resolve_archive(source_archive)
    if sha256(source_archive) != SOURCE_ARCHIVE_SHA256:
        raise ValueError("Expected Nexus 22463 file 77757, Soulsborne Replacer by butidigress")
    with zipfile.ZipFile(source_archive) as archive:
        texture_bytes = archive.read(ARCHIVE_TEXTURE)
    if hashlib.sha256(texture_bytes).hexdigest() != TEXTURE_SHA256:
        raise ValueError("The archive's source DDS differs from the pinned original")
    assets = bitmap_assets(Image.open(io.BytesIO(texture_bytes)).convert("RGBA"))
    output = stage / "Interface/ElderSouls/DeathScreen.swf"
    texture = stage / "textures/ElderSoulsDeath/youdied.dds"
    source = (HERE / "src/DeathScreen.as").read_text(encoding="utf-8")
    source = source.replace("ES_DEATH_ART_WIDTH", repr(ART_WIDTH)).replace("ES_DEATH_ART_HEIGHT", repr(ART_HEIGHT))
    output.parent.mkdir(parents=True, exist_ok=True)
    export.mkdir(parents=True, exist_ok=True)
    command = ["java", "-Djna.nosys=true", "-jar", str(ffdec.resolve()), "-config", "parallelSpeedUp=0", "-onerror", "abort"]
    with tempfile.TemporaryDirectory(prefix="es-death-screen-") as temporary:
        work = Path(temporary)
        compile_source(ffdec, source, output, work / "first", assets)
        second = work / "second.swf"
        compile_source(ffdec, source, second, work / "repeat", assets)
        if output.read_bytes() != second.read_bytes():
            raise ValueError("Repeated builds differ")
        audit = verify_movie(output)
        if [item for item in unpack_movie(output.read_bytes())[1] if item[0] in (36, 32, 39, 56)] != unpack_movie(shell(assets))[1][1:5]:
            raise ValueError("Compilation changed the pinned embedded lettering")
        subprocess.run(command + ["-export", "script", str(export.resolve()), str(output.resolve())], check=True,
                       stdout=subprocess.DEVNULL)
        exported = export / "scripts/frame_1/DoAction.as"
        result = subprocess.run(["node", str(HERE / "verify_screen.cjs"), str(exported.resolve())],
                                check=True, capture_output=True, text=True)
        audit["behaviorTests"] = result.stdout.strip()
        texture.parent.mkdir(parents=True, exist_ok=True)
        texture.write_bytes(texture_bytes)
        if preview is not None:
            preview.mkdir(parents=True, exist_ok=True)
            harness = work / "harness.swf"
            compile_source(ffdec, (HERE / "src/DeathScreenPreview.as").read_text(encoding="utf-8"), harness, work / "harness")
            header, tags = unpack_movie(output.read_bytes())
            production_tags = list(tags)
            harness_actions = next(payload for code, payload in unpack_movie(harness.read_bytes())[1] if code == 12)
            action_index = next(i for i, (code, _) in enumerate(tags) if code == 12)
            tags.insert(action_index + 1, (12, harness_actions))
            body = header + b"".join(tag(code, payload) for code, payload in tags)
            (preview / "preview.swf").write_bytes(b"FWS\x08" + struct.pack("<I", len(body) + 8) + body)
            shutil.copyfile(HERE / "screen-preview.html", preview / "index.html")
            preview_tags = unpack_movie((preview / "preview.swf").read_bytes())[1]
            audit["previewPreservesProductionTags"] = preview_tags[:action_index + 1] + preview_tags[action_index + 2:] == production_tags
    audit.update({"deterministic": True, "textureSha256": TEXTURE_SHA256, "runtimeTextureDependency": False,
                  "sourceArchiveSha256": SOURCE_ARCHIVE_SHA256, "sourceMod": 22463, "sourceFile": 77757,
                  "archiveTexture": ARCHIVE_TEXTURE, "stagedTexture": texture.relative_to(stage).as_posix(),
                  "publishableArtifacts": ["Interface/ElderSouls/DeathScreen.swf"],
                  "stagedTexturePurpose": "Unmodified FromArchive source asset makes Wabbajack acquire the Nexus archive at installation",
                  "sourceSha256": sha256(HERE / "src/DeathScreen.as"), "ffdecSha256": FFDEC_SHA256,
                  "ffdecLibrarySha256": LIB_SHA256, "artSizeAt720": [ART_WIDTH, ART_HEIGHT], "runtimeVerified": False})
    (output.parent / "screen-build.json").write_text(json.dumps(audit, indent=2) + "\n", encoding="utf-8")
    return audit


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ffdec", required=True, type=Path)
    parser.add_argument("--source-archive", type=Path, help="Use an existing pinned ZIP; otherwise reuse/fetch Nexus 22463 file 77757 in the selected MO2 downloads with its meta")
    parser.add_argument("--stage", type=Path, default=ROOT / ".scratch/death-swf")
    parser.add_argument("--export", type=Path)
    parser.add_argument("--preview", type=Path, help="Write a scratch preview with a separate AS2 host adapter and exported PNG")
    args = parser.parse_args()
    print(json.dumps(build(args.ffdec, args.source_archive, args.stage, args.export or args.stage / "export", args.preview), indent=2))


if __name__ == "__main__":
    main()
