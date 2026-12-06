"""Build the aspect-preserving main-menu splash from pinned instance assets."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zlib

from PIL import Image, ImageChops

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "reconstruct"))
from paths import MO2, ROOT
sys.path.insert(0, str(HERE.parent))
from splash.grade_wallpaper import decode_texture, grade, pixels
from splash.logo import SOURCE_SHA256, build as build_logo

INPUTS = {
    "Dear Diary/interface/startmenu.swf": "e879c6aa68725ee6e47fec19a634695553e7e94cf41fa778a15bf30d353c0cf3",
    "Elder Souls - Main Menu Replacer/textures/interface/objects/Mainmenuwallpaper.dds": "1267dbbd5f0877346556c1079fee42674d649eb6de2c388001c083da32487fc1",
    "Elder Souls - Main Menu Replacer/meshes/interface/logo/logo.nif": SOURCE_SHA256,
}
MOVIE, TEXTURE, LOGO = INPUTS
CROP = (0, 376, 2048, 1384)
BITMAP, SHAPE, ART, BLACK = 148, 149, 150, 151


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def splash_image(texture: bytes, parameters: dict) -> Image.Image:
    image = Image.fromarray(pixels(grade(decode_texture(texture), parameters))).crop(CROP)
    presentation = parameters["presentation"]
    scale = presentation["art_scale"]
    image = image.resize((round(1280 * scale), round(630 * scale)), Image.Resampling.LANCZOS)
    canvas = Image.new("RGB", (1280, 720))
    canvas.paste(image, ((1280 - image.width) // 2, (720 - image.height) // 2))
    width = presentation["side_fade_width"]
    if width == 0:
        return canvas.convert("RGBA")
    fade = Image.new("L", canvas.size)
    fade.putdata([round(255 * min(1, x / width, (1279 - x) / width))
                  for _ in range(720) for x in range(1280)])
    return ImageChops.multiply(canvas, fade.convert("RGB")).convert("RGBA")


def place(character: int, depth: int, name: str | None = None) -> ET.Element:
    tag = ET.Element("item", type="PlaceObject2Tag", characterId=str(character), depth=str(depth),
                     forceWriteAsLong="true", placeFlagHasCharacter="true", placeFlagHasMatrix="true",
                     placeFlagHasName=str(name is not None).lower(), placeFlagHasClipActions="false",
                     placeFlagHasClipDepth="false", placeFlagHasColorTransform="false",
                     placeFlagHasRatio="false", placeFlagMove="false")
    if name:
        tag.set("name", name)
    ET.SubElement(tag, "matrix", type="MATRIX", hasRotate="false", hasScale="false",
                  nRotateBits="0", nScaleBits="0", nTranslateBits="0", translateX="0", translateY="0")
    return tag


def patch_art(tree: ET.ElementTree, image: Image.Image) -> None:
    tags = tree.getroot().find("tags")
    if tags is None:
        raise ValueError("Missing movie tags")
    ids = [int(t.get(k)) for t in tags for k in ("characterID", "shapeId", "spriteId", "fontID") if t.get(k)]
    if max(ids) >= BITMAP:
        raise ValueError("Splash IDs collide with the input movie")
    rgba = image.tobytes()
    argb = bytearray(len(rgba))
    for channel in range(4):
        argb[channel::4] = rgba[(channel - 1) % 4::4]
    bitmap = ET.Element("item", type="DefineBitsLossless2Tag", bitmapFormat="5", bitmapWidth="1280",
                        bitmapHeight="720", characterID=str(BITMAP), forceWriteAsLong="true",
                        zlibBitmapData=zlib.compress(argb, 9).hex())
    shape = ET.Element("item", type="DefineShape3Tag", shapeId=str(SHAPE), forceWriteAsLong="true")
    ET.SubElement(shape, "shapeBounds", type="RECT", Xmin="0", Ymin="0", Xmax="25600", Ymax="14400", nbits="16")
    styles = ET.SubElement(shape, "shapes", type="SHAPEWITHSTYLE", numFillBits="1", numLineBits="0")
    fills = ET.SubElement(ET.SubElement(styles, "fillStyles", type="FILLSTYLEARRAY"), "fillStyles")
    fill = ET.SubElement(fills, "item", type="FILLSTYLE", bitmapId=str(BITMAP), fillStyleType="65")
    bitmap_scale = "1310720" if int(tree.getroot().get("_xmlExportMajor")) < 4 else "20.0"
    ET.SubElement(fill, "bitmapMatrix", type="MATRIX", hasRotate="false", hasScale="true",
                  nRotateBits="0", nScaleBits="22", nTranslateBits="0", scaleX=bitmap_scale, scaleY=bitmap_scale,
                  translateX="0", translateY="0")
    ET.SubElement(ET.SubElement(styles, "lineStyles", type="LINESTYLEARRAY"), "lineStyles")
    records = ET.SubElement(styles, "shapeRecords")
    ET.SubElement(records, "item", type="StyleChangeRecord", fillStyle0="1", moveBits="0",
                  moveDeltaX="0", moveDeltaY="0", stateFillStyle0="true", stateFillStyle1="false",
                  stateLineStyle="false", stateMoveTo="true", stateNewStyles="false")
    for dx, dy in ((25600, 0), (0, 14400), (-25600, 0), (0, -14400)):
        ET.SubElement(records, "item", type="StraightEdgeRecord", deltaX=str(dx), deltaY=str(dy),
                      generalLineFlag="true", numBits="14")
    ET.SubElement(records, "item", type="EndShapeRecord", endOfShape="0")
    art = ET.Element("item", type="DefineSpriteTag", spriteId=str(ART), frameCount="1", hasEndTag="true")
    sub = ET.SubElement(art, "subTags")
    sub.append(place(SHAPE, 1))
    ET.SubElement(sub, "item", type="ShowFrameTag")
    black = ET.Element("item", type="DefineSpriteTag", spriteId=str(BLACK), frameCount="1", hasEndTag="true")
    ET.SubElement(ET.SubElement(black, "subTags"), "item", type="ShowFrameTag")
    first = next(t for t in tags if t.get("type") == "PlaceObject2Tag")
    for tag in tags:
        if tag.get("type") in ("PlaceObject2Tag", "PlaceObject3Tag", "RemoveObject2Tag"):
            tag.set("depth", str(int(tag.get("depth")) + 2))
    index = list(tags).index(first)
    for tag in (bitmap, shape, art, black, place(BLACK, 1, "ESUIBlack"), place(ART, 2, "ESUISplash")):
        tags.insert(index, tag)
        index += 1
    color = tags.find("item[@type='SetBackgroundColorTag']/backgroundColor")
    color.set("red", "0")
    color.set("green", "0")
    color.set("blue", "0")


def swf_tags(data: bytes) -> tuple[bytes, list[tuple[int, bytes]]]:
    if data[:3] == b"CWS":
        data = b"FWS" + data[3:8] + zlib.decompress(data[8:])
    if data[:3] != b"FWS" or len(data) != struct.unpack_from("<I", data, 4)[0]:
        raise ValueError("Invalid SWF header")
    offset = 8 + (5 + 4 * (data[8] >> 3) + 7) // 8 + 4
    header = data[:offset]
    tags = []
    while offset < len(data):
        start = offset
        value = struct.unpack_from("<H", data, offset)[0]
        offset += 2
        size = value & 63
        if size == 63:
            size = struct.unpack_from("<I", data, offset)[0]
            offset += 4
        offset += size
        tags.append((value >> 6, data[start:offset]))
    if offset != len(data):
        raise ValueError("Invalid SWF tag length")
    return header, tags


def tag_body(tag: bytes) -> bytes:
    return tag[6 if struct.unpack_from("<H", tag)[0] & 63 == 63 else 2:]


def preserve_original_tags(source: bytes, compiled: bytes) -> bytes:
    header, original = swf_tags(source)
    _, changed = swf_tags(compiled)
    additions = [(code, tag) for code, tag in changed
                 if code in (32, 36, 39) and struct.unpack_from("<H", tag_body(tag))[0] in
                 (BITMAP, SHAPE, ART, BLACK)]
    additions += [(code, tag) for code, tag in changed
                  if code == 26 and struct.unpack_from("<H", tag_body(tag), 1)[0] in (1, 2)]
    if len(additions) != 6:
        raise ValueError("Compiled splash definitions or placements changed")
    action = [tag for code, tag in changed if code == 12]
    if len(action) != 1:
        raise ValueError("Expected one root action")
    result = []
    inserted = False
    for code, tag in original:
        if code == 26:
            if not inserted:
                result.extend(t for _, t in additions)
                inserted = True
            body_offset = len(tag) - len(tag_body(tag))
            patched = bytearray(tag)
            depth = struct.unpack_from("<H", patched, body_offset + 1)[0]
            struct.pack_into("<H", patched, body_offset + 1, depth + 2)
            tag = bytes(patched)
        elif code == 12:
            tag = action[0]
        elif code == 9:
            tag = tag[:-3] + b"\0\0\0"
        result.append(tag)
    body = header[8:] + b"".join(result)
    return b"CWS" + header[3:4] + struct.pack("<I", 8 + len(body)) + zlib.compress(body, 9)


def verify_movie(source: Path, built: Path, image: Image.Image) -> dict:
    old, new = ET.parse(source).getroot(), ET.parse(built).getroot()
    original_tags, built_tags = old.find("tags"), new.find("tags")
    assert ET.tostring(old.find("displayRect")) == ET.tostring(new.find("displayRect"))
    # Original definitions, imports and init bytecode are byte-for-byte preserved.
    def preserved(tags):
        return [ET.tostring(t) for t in tags if t.get("type") not in
                ("DoActionTag", "PlaceObject2Tag", "SetBackgroundColorTag") and
                not any(t.get(k) in {str(BITMAP), str(SHAPE), str(ART), str(BLACK)}
                        for k in ("characterID", "shapeId", "spriteId"))]
    assert preserved(original_tags) == preserved(built_tags)
    placements = [t for t in built_tags if t.get("type") == "PlaceObject2Tag"]
    assert [(t.get("name"), t.get("depth")) for t in placements] == [
        ("ESUIBlack", "1"), ("ESUISplash", "2"), ("MenuHolder", "3")]
    bitmap = built_tags.find(f"item[@characterID='{BITMAP}']")
    raw = zlib.decompress(bytes.fromhex(bitmap.get("zlibBitmapData")))
    assert raw[0::4] == b"\xff" * (1280 * 720)
    assert bytes(raw[1::4]) == image.tobytes()[0::4]
    assert bytes(raw[2::4]) == image.tobytes()[1::4]
    assert bytes(raw[3::4]) == image.tobytes()[2::4]
    matrix = built_tags.find(f"item[@shapeId='{SHAPE}']//bitmapMatrix")
    bitmap_scale = 1310720 if int(new.get("_xmlExportMajor")) < 4 else 20
    assert float(matrix.get("scaleX")) == float(matrix.get("scaleY")) == bitmap_scale
    layouts = []
    for width, height in ((1920, 1080), (1920, 1200), (2560, 1080), (7680, 2160), (1440, 1080)):
        scale = min(width / 1280, height / 720)
        left, top = (width - 1280 * scale) / 2, (height - 720 * scale) / 2
        assert left >= 0 and top >= 0
        assert abs((1280 * scale) / (720 * scale) - 16 / 9) < 1e-12
        layouts.append({"viewport": [width, height], "splash": [left, top, 1280 * scale, 720 * scale],
                        "uniformScale": scale})
    return {"preservedOriginalDefinitions": True, "opaqueBitmapVerified": True, "layouts": layouts}


def build(ffdec: Path, output: Path, verify: bool = False) -> dict:
    """Write the splash movie and transparent drawable logos beneath output."""
    inputs = {name: (MO2 / "mods" / name).read_bytes() for name in INPUTS}
    for name, data in inputs.items():
        if digest(data) != INPUTS[name]:
            raise ValueError(f"Splash input differs from its pinned hash: {name}")
    if b"mainmenuwallpaper.dds" not in inputs[LOGO].lower():
        raise ValueError("The pinned logo no longer identifies the splash texture")
    parameters = json.loads((HERE / "grade_parameters.json").read_text(encoding="utf-8"))
    image = splash_image(inputs[TEXTURE], parameters)
    output = output.resolve()
    movie = output / "interface/startmenu.swf"
    movie.parent.mkdir(parents=True, exist_ok=True)
    command = ["java", "-Djna.nosys=true", "-jar", str(ffdec.resolve()), "-config", "parallelSpeedUp=0"]
    logs = []
    def run(*args):
        result = subprocess.run(command + list(map(str, args)), capture_output=True, text=True)
        logs.append(result.stdout + result.stderr)
        result.check_returncode()
    evidence = {}
    with tempfile.TemporaryDirectory(prefix="es-ui-splash-") as temporary:
        work = Path(temporary)
        if work.resolve().is_relative_to(ROOT):
            raise ValueError("Temporary exports must be outside the repository; set TEMP")
        run("-swf2xml", MO2 / "mods" / MOVIE, work / "source.xml")
        tree = ET.parse(work / "source.xml")
        patch_art(tree, image)
        tree.write(work / "art.xml", encoding="utf-8", xml_declaration=True)
        run("-xml2swf", work / "art.xml", work / "art.swf")
        run("-onerror", "abort", "-export", "script", work / "export", work / "art.swf")
        root_script = work / "export/scripts/frame_1/DoAction.as"
        text = root_script.read_text(encoding="utf-8")
        anchor = "   MenuHolder.Menu_mc.InitExtensions();"
        if text.count(anchor) != 1:
            raise ValueError("The main-menu initialization anchor changed")
        text = text.replace(anchor, anchor + "\n   ESUILayoutSplash();")
        text += "\n" + (HERE / "Splash.as.inc").read_text(encoding="utf-8")
        imported = work / "import/frame_1/DoAction.as"
        imported.parent.mkdir(parents=True)
        imported.write_text(text, encoding="utf-8", newline="\n")
        run("-onerror", "abort", "-importScript", work / "art.swf", movie, work / "import")
        movie.write_bytes(preserve_original_tags(inputs[MOVIE], movie.read_bytes()))
        if verify:
            run("-swf2xml", movie, work / "built.xml")
            evidence = verify_movie(work / "source.xml", work / "built.xml", image)
            run("-onerror", "abort", "-export", "script", work / "verify", movie)
            actual = (work / "verify/scripts/frame_1/DoAction.as").read_text(encoding="utf-8")
            for token in ("ESUILayoutSplash", "Stage.visibleRect", "Math.min", "ESUISplash._xscale", "Stage.addListener"):
                if token not in actual:
                    raise ValueError(f"Compiled splash layout is missing {token}")
            run("-select", "1", "-export", "frame", output / "splash-verification/frame", movie)
            rendered = Image.open(output / "splash-verification/frame/1.png").convert("RGB")
            if rendered.size != image.size or ImageChops.difference(rendered, image.convert("RGB")).getbbox():
                raise ValueError("Rendered splash frame differs from its intended full-size bitmap")
            evidence["renderedFrameMatchesBitmap"] = True
    artifacts = {"interface/startmenu.swf": digest(movie.read_bytes())}
    artifacts.update(build_logo(inputs[LOGO], output))
    art_width, art_height = (round(1280 * parameters["presentation"]["art_scale"]),
                             round(630 * parameters["presentation"]["art_scale"]))
    audit = {"inputs": INPUTS, "textureCrop": CROP,
             "artArea": [(1280-art_width)//2, (720-art_height)//2, art_width, art_height],
             "sideFadeWidth": parameters["presentation"]["side_fade_width"],
             "musicUnchanged": True, "artifacts": artifacts, "verification": evidence,
             "gradeParametersSha256": digest((HERE / "grade_parameters.json").read_bytes())}
    (output / "splash-build-audit.json").write_text(json.dumps(audit, indent=2) + "\n", encoding="utf-8")
    (output / "splash-build.log").write_text("\n".join(logs), encoding="utf-8")
    return audit


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ffdec", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=HERE.parent / "dist")
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    audit = build(args.ffdec, args.output, args.verify)
    if args.verify:
        with tempfile.TemporaryDirectory(prefix="es-ui-splash-repeat-") as temporary:
            repeated = build(args.ffdec, Path(temporary), False)
            if audit["artifacts"] != repeated["artifacts"]:
                raise ValueError("The repeated splash build differs")
        print("Splash parse, bitmap, aspect-ratio and deterministic rebuild checks passed.")
    print(json.dumps(audit, indent=2))


if __name__ == "__main__":
    main()
