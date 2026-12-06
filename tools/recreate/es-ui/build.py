"""Build the Elder Souls HUD from hash-pinned input movies and presets."""
from __future__ import annotations

import argparse
from copy import deepcopy
import hashlib
import json
import re
from pathlib import Path
import shutil
import subprocess
import struct
import sys
import tempfile
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "reconstruct"))
from paths import MO2, ROOT, local_path
from wjlib import BsaReader
sys.path.insert(0, str(HERE.parents[1] / "fix"))
from deterministic_pex import normalize
from serana.pex import Reader
from menus.build import build as build_menus
from splash.build import build as build_splash

INPUTS = {
    "hudmenu.swf": "f51deba110acdea3e4ebf75b81cf30f91ca981f9771ed0ccf47b376bc26e00e2",
    "exported/widgets/amotsymbolwidget.swf": "1e5300cf804fe457a8afe3bc1ae74514c1c6ec178366a8f6bfc8813efff43261",
    "exported/widgets/wm/wm_goldcount.swf": "4cfcb3eab536c63e96c2e7076c5301d0c992ecef53fca6cec96be9f1d3585e3c",
}
ARCHIVE_MOVIES = {
    "exported/widgets/skyui/activeeffects.swf": {
        "archive": "SkyUI/SkyUI_SE.bsa",
        "sha256": "e3b9989f0589293b84b217a9f3dc17e561aa04e3e37448cf7f9c1d6bd092ed27",
        "patches": "activeeffects-patches.json",
    },
    "exported/skyui/widgetloader.swf": {
        "archive": "SkyUI/SkyUI_SE.bsa",
        "sha256": "0ddf2aae63c0bf5b1c09cb4f35cec5324775e8cf4db396a1b4b7bbd220ff5def",
        "patches": "widgetloader-patches.json",
    },
    "exported/ahzhudinfo.swf": {
        "archive": "moreHUD (1.6.1170)/AHZmoreHUD.bsa",
        "sha256": "cbd14647151f932d78305797f289cf31dd9bbea77b7ddb1f52e28b700f0f7649",
        "patches": "morehud-patches.json",
    },
}
ID_FIELDS = ("spriteId", "shapeId", "characterID", "characterId", "morphShapeId", "fontID")
PRESET_SHA256 = "249c6488af381a740f4043d036a7e8d337363dddd0fddd5435e93d81bcbd9ef3"
REFERENCE_FIELDS = ("characterId", "bitmapId", "fontId")
LAYOUT = json.loads((HERE / "layout.json").read_text(encoding="utf-8"))
# The stamina fill bitmap recoloured to a pale steel blue: 8.8 fixed-point multipliers and 0..255 offsets per channel.
BREATH_TINT = {"Mult": (166, 154, 192, 256), "Add": (45, 55, 95, 0)}
NATIVE_FEED = ROOT / "plugins/dist/ElderSoulsUI/SKSE/Plugins/ElderSoulsUI.dll"
MCM_TREE_SHA256 = "12184dbda3bd0e7e8fb1d89b7657b2c41394f366378212e996decea0306c731c"
FFDEC = {"version": "20.1.0", "jarSha256": "3264614caee99326be4cd3c5b84011a25ed6e6751838a16f783c8ceeda3c3d91",
         "librarySha256": "298ac660e52e38ced319892c08f45f43f7329ca4dc16769b2b6e88468c0665d0"}
MISCUTIL_SHA256 = "7483f389b1c02899a2d32b31628d4dd09fa5177362506e92c086b65c8171295a"
MCM_MOD = "Elder Souls - MCM Configuration (Elder Souls - UI)"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def definitions(tags: ET.Element) -> dict[int, ET.Element]:
    return {int(next(tag.get(key) for key in ID_FIELDS if tag.get(key))): tag
            for tag in tags if tag.get("type", "").startswith("Define")
            and any(tag.get(key) for key in ID_FIELDS)}


def symbol_dependencies(ids: dict[int, ET.Element], root: int) -> set[int]:
    result = set()
    pending = [root]
    while pending:
        number = pending.pop()
        if number in result:
            continue
        result.add(number)
        for node in ids[number].iter():
            for field in REFERENCE_FIELDS:
                value = int(node.get(field, "0"))
                if value in ids:
                    pending.append(value)
    return result


def import_symbol(tags: ET.Element, source_path: Path, symbol: int, name: str) -> dict[int, int]:
    source = ET.parse(source_path).getroot().find("tags")
    original = definitions(source)
    selected = symbol_dependencies(original, symbol)
    first = max(definitions(tags)) + 1
    remap = {number: first + i for i, number in enumerate(sorted(selected))}
    insert = next(i for i, tag in enumerate(tags) if tag.get("type") == "ShowFrameTag")
    for source_tag in source:
        if source_tag not in original.values():
            continue
        number = next(number for number, definition in original.items() if definition is source_tag)
        if number not in selected:
            continue
        tag = deepcopy(source_tag)
        for node in tag.iter():
            for field in set(ID_FIELDS + REFERENCE_FIELDS):
                value = node.get(field)
                if value is not None and int(value) in remap:
                    node.set(field, str(remap[int(value)]))
        tags.insert(insert, tag)
        insert += 1
    export = ET.Element("item", type="ExportAssetsTag", forceWriteAsLong="true")
    ET.SubElement(ET.SubElement(export, "tags"), "item").text = str(remap[symbol])
    ET.SubElement(ET.SubElement(export, "names"), "item").text = name
    tags.insert(insert, export)
    return remap


def patch_art(hud_path: Path, signet_path: Path, gold_path: Path, output: Path) -> dict:
    hud = ET.parse(hud_path)
    tags = hud.getroot().find("tags")
    signet = import_symbol(tags, signet_path, 70, "ESUI_Signet")
    gold = import_symbol(tags, gold_path, 9, "ESUI_Gold")
    ids = definitions(tags)
    helper_art = {}
    for number in (758, 759, 760):
        timeline = ids[number].find("subTags")
        rectangles = [tag for tag in timeline if tag.get("type", "").startswith("PlaceObject")
                      and tag.get("characterId") == "757"]
        if len(rectangles) != 1:
            raise ValueError(f"Expected one off-canvas authoring rectangle in helper {number}")
        timeline.remove(rectangles[0])
        helper_art[str(number)] = {"removedShape": 757, "placementsRemoved": 1}
    if any(node.get(field) == "757" for node in tags.iter() for field in REFERENCE_FIELDS):
        raise ValueError("The helper rectangle has an unexpected remaining user")
    tags.remove(ids.pop(757))
    insert = next(i for i, tag in enumerate(tags) if tag.get("type") == "ShowFrameTag")
    artwork = patch_bar_frames(tags, ids, insert, max(ids) + 1)
    hud.write(output, encoding="utf-8", xml_declaration=True)
    return {"signetCharacterRemap": signet, "goldCharacterRemap": gold, "barArtwork": artwork, "removedHelperArtwork": helper_art}


def patch_bar_frames(tags: ET.Element, ids: dict[int, ET.Element], insert: int, first: int) -> dict:
    """Slice the original frame bitmap once, outside the percentage timelines."""
    frame = ET.Element("item", type="DefineSpriteTag", spriteId=str(first + 6),
                       frameCount="1", hasEndTag="true", forceWriteAsLong="true")
    children = ET.SubElement(frame, "subTags")
    generated = []
    pieces = []
    for index, (name, source_right, width, x) in enumerate(
            (("Left", 425, 12, 0), ("Center", 413, 401, 12), ("Right", 12, 12, 413))):
        shape_id, sprite_id = first + index * 2, first + index * 2 + 1
        shape = deepcopy(ids[1105])
        shape.set("shapeId", str(shape_id))
        shape.find("shapeBounds").attrib.update(Xmin="0", Xmax=str(width * 20), Ymin="0", Ymax="560")
        matrix = shape.find(".//bitmapMatrix")
        matrix.attrib.update(scaleX=str(-20 * 65536), scaleY=str(20 * 65536),
                             translateX=str(source_right * 20), translateY="0")
        records = shape.find(".//shapeRecords")
        records[0].attrib.update(moveDeltaX="0", moveDeltaY="0")
        for edge, dx, dy in zip(list(records)[1:5], (width * 20, 0, -width * 20, 0), (0, 560, 0, -560)):
            edge.attrib.update(deltaX=str(dx), deltaY=str(dy))
        sprite = deepcopy(ids[1129])
        sprite.set("spriteId", str(sprite_id))
        sprite.find("subTags/item").set("characterId", str(shape_id))
        placement = deepcopy(ids[1129].find("subTags/item"))
        placement.attrib.update(characterId=str(sprite_id), depth=str(index + 1),
                                name=name, placeFlagHasName="true")
        placement.find("matrix").set("translateX", str(x * 20))
        children.append(placement)
        generated.extend((shape, sprite))
        pieces.append({"name": name, "sourceRight": source_right, "sourceWidth": width})
    ET.SubElement(children, "item", type="ShowFrameTag", forceWriteAsLong="false")
    generated.append(frame)
    export = ET.Element("item", type="ExportAssetsTag", forceWriteAsLong="true")
    ET.SubElement(ET.SubElement(export, "tags"), "item").text = str(first + 6)
    ET.SubElement(ET.SubElement(export, "names"), "item").text = "ESUI_BarFrame"
    generated.append(export)
    for index, number in enumerate((1100, 1111, 1119)):
        sprite_id = first + 7 + index
        sprite = deepcopy(ids[1129])
        sprite.set("spriteId", str(sprite_id))
        sprite.find("subTags/item").set("characterId", str(number))
        generated.append(sprite)
        for definition in ids.values():
            for node in definition.iter("item"):
                if node.get("type", "").startswith("PlaceObject") and node.get("characterId") == str(number):
                    node.attrib.update(characterId=str(sprite_id), name="ESUIFill", placeFlagHasName="true")
    breath = first + 10
    sprite = deepcopy(ids[1129])
    sprite.set("spriteId", str(breath))
    placement = sprite.find("subTags/item")
    placement.attrib.update(characterId="1119", placeFlagHasColorTransform="true")
    ET.SubElement(placement, "colorTransform", type="CXFORMWITHALPHA", hasAddTerms="true", hasMultTerms="true", nbits="10",
                  **{f"{channel}{kind}Term": str(value) for kind, terms in BREATH_TINT.items()
                     for channel, value in zip(("red", "green", "blue", "alpha"), terms)})
    export = ET.Element("item", type="ExportAssetsTag", forceWriteAsLong="true")
    ET.SubElement(ET.SubElement(export, "tags"), "item").text = str(breath)
    ET.SubElement(ET.SubElement(export, "names"), "item").text = "ESUI_BreathFill"
    generated.extend((sprite, export))
    for tag in generated:
        tags.insert(insert, tag)
        insert += 1
    frame_counts = {}
    for number in (1106, 1114, 1122):
        timeline = ids[number].find("subTags")
        removed = 0
        for node in list(timeline):
            if node.get("characterId") in {"1105", "1113", "1121"}:
                timeline.remove(node)
                removed += 1
        remaining = sum(node.get("characterId") in {"1105", "1113", "1121"} for node in timeline)
        if removed != 1 or remaining:
            raise ValueError(f"Bar {number} must replace exactly one original frame")
        frame_counts[str(number)] = {"removed": removed, "remaining": remaining}
    return {"bitmapId": 1102, "pieces": pieces, "removedFrameShapes": [1105, 1113, 1121],
            "originalFramePlacements": frame_counts, "breathFill": {"shape": 1119, "tint": BREATH_TINT}}


def mcm_source() -> Path:
    source = MO2 / "mods/Elder Souls - MCM Configuration"
    hashes = {path.relative_to(source).as_posix(): sha256(path) for path in source.rglob("*")
              if path.is_file() and path.name != "meta.ini"}
    digest = hashlib.sha256(json.dumps(hashes, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    if digest != MCM_TREE_SHA256:
        raise ValueError(f"The original base MCM input tree differs from its pin: {digest}")
    return source


def native_preset() -> dict:
    base = mcm_source()
    inputs = {
        "scripts/source/lih_configmenu.psc": "45feb1c1120c66f9d34d39bd49d3b70d7e2c0011ded0e42b43f0c2f1cc13cc57",
        "SKSE/Plugins/FISS/LessIntrusiveHUD2.xml": "f84343b2ab550fbb10370e6efe865b106cb451a95a0bb4f178bcd2683828d32e",
    }
    for name, expected in inputs.items():
        if sha256(base / name) != expected:
            raise ValueError(f"The native HUD preset input changed: {name}")
    source = (base / "scripts/source/lih_configmenu.psc").read_text()
    values = {node.tag: float(node.text) for node in
              ET.parse(base / "SKSE/Plugins/FISS/LessIntrusiveHUD2.xml").getroot().find("Data")}
    properties = {"_root.HUDDummy": {"_visible": False}}
    for function in ("LoadDummy", "ApplyHUD"):
        body = re.search(r"function " + function + r"\(\)(.*?)endFunction", source, re.S | re.I).group(1)
        for path, prop, key in re.findall(
            r'LIH_ConfigMenu\.setHUDNumber\("([^"]+)",\s*"([^"]+)",\s*(_LIH_\w+)\.GetValue(?:Int)?\(\)',
            body, re.I):
            properties.setdefault(path, {})[prop] = values[key]
    visible = {
        "_root.HUDDummy.SneakCrosshair": "_LIH_SneakCrosshairVisible",
        "_root.HUDDummy.AltHealthBar": "_LIH_AltHealthBarVisible",
        "_root.HUDDummy.BarsAlwaysVisible": "_LIH_BarsAlwaysVisible",
        "_root.HUDMovieBaseInstance.ActButton": "_LIH_ActivateButtonVisible",
        "_root.HUDMovieBaseInstance.AltCrosshair": "_LIH_AltCrosshairVisible",
        "_root.HUDMovieBaseInstance.StealthMeterInstance.SneakAnimInstanceAlt": "_LIH_AltSneakMeterVisible",
        "_root.HUDMovieBaseInstance.StealthMeterInstance.SneakTextHolder": "_LIH_SneakTextVisible",
    }
    for clip, setting in visible.items():
        properties.setdefault(clip, {})["_visible"] = bool(values[setting])
    properties.setdefault("_root.HUDMovieBaseInstance.StealthMeterInstance.SneakAnimInstance", {})["_visible"] = not bool(values["_LIH_AltSneakMeterVisible"])
    for name in ("UndiscoveredMarkers", "LocationMarkers", "EnemyMarkers", "PlayerSetMarker", "QuestDoorMarkers", "QuestMarkers"):
        properties.setdefault("_root.HUDDummy." + name, {})["_visible"] = bool(values["_LIH_" + name + "Visible"])
    for name in ("Crosshair", "SneakCrosshair"):
        properties.setdefault("_root.HUDDummy." + name, {})["_alpha"] = values["_LIH_" + name + "Alpha"]
    messages = LAYOUT["notifications"]
    properties["_root.HUDMovieBaseInstance.MessagesBlock"].update(
        _x=messages["x"] - 616.65, _y=messages["y"] - 475.45,
        _xscale=messages["scale"], _yscale=messages["scale"])
    rows = []
    for path, props in properties.items():
        if not path.startswith("_root.HUDMovieBaseInstance.") or "_x" not in props:
            continue
        parent_x, parent_y = (642.4, 40.5) if ".QuestUpdateBaseInstance." in path else (616.65, 475.45)
        rows.append({"path": path, "x": parent_x + props["_x"], "y": parent_y + props["_y"],
                     "scaleX": props["_xscale"], "scaleY": props["_yscale"], "alpha": props.get("_alpha"),
                     "rotation": props.get("_rotation", 0), "tokens": path.split(".")[1:]})
        if path.endswith(".ActivateButton_tf"):
            rows[-1]["owner"] = "SetCrosshairTarget"
    return {"inputs": inputs, "writes": [{"path": path, "tokens": path.split(".")[1:], "properties": props} for path, props in properties.items()], "rows": rows}


def stage_mcm(output: Path) -> dict[str, str]:
    source = mcm_source()
    inputs = {path.relative_to(source).as_posix(): sha256(path) for path in source.rglob("*")
              if path.is_file() and path.name != "meta.ini"}
    target = output / "mcm"
    if target.exists():
        shutil.rmtree(target)
    excluded = {"lih_main.pex", "lih_configmenu.pex", "lih_main.psc", "lih_configmenu.psc",
                "wm_goldcountquestscript.pex", "wm_goldcountquestscript.psc", "wm_mcmscript.pex", "wm_mcmscript.psc",
                "wmusersettings.xml", "elder souls - mcm config patch.esp"}
    artifacts = {}
    for name, digest in inputs.items():
        if Path(name).name.lower() in excluded:
            continue
        destination = target / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / name, destination)
        artifacts[name] = digest
    return artifacts


def patch_controlmap(output: Path) -> dict:
    source = MO2 / "mods/Elder Souls - Controlmap/Interface/Controls/PC/controlmap.txt"
    source_hash = "9df3302d477c3b751a81f7ad62a2ed83c1652cfc4cf7ec427763996cd2b2a1ed"
    if sha256(source) != source_hash:
        raise ValueError("The base Elder Souls control map changed")
    archive = BsaReader(MO2 / "Stock Game/Data/Skyrim - Interface.bsa")
    try:
        vanilla = archive.read("interface/controls/pc/controlmap.txt")
    finally:
        archive.close()
    vanilla_hash = hashlib.sha256(vanilla).hexdigest()
    if vanilla_hash != "54886af6a32c18fa5a8b5805ab3070b6af1b9ddc92f777206494099d4e3353ee":
        raise ValueError("The native 1.6.1170 control map changed")
    text = source.read_text(encoding="utf-8-sig")
    native = vanilla.decode("utf-8-sig").replace("\r\n", "\n")
    creation_start = native.index("// Creations Menu")
    creation = native[creation_start:native.index("// Favor", creation_start)].rstrip()
    favor = r"(?m)^// Favor[ \t]*$"
    if len(re.findall(favor, text)) != 1 or "// Creations Menu" in text:
        raise ValueError("Expected the original 17-context control map")
    patched = re.sub(favor, creation + "\n\n// Favor", text, count=1)
    def contexts(value):
        groups, current = [], []
        for line in value.splitlines():
            if not line.strip():
                if current:
                    groups.append(current)
                    current = []
            elif not line.lstrip().startswith("//"):
                current.append(line)
        return groups + ([current] if current else [])
    before, after = contexts(text), contexts(patched)
    if len(before) != 17 or len(after) != 18 or after[:16] + after[17:] != before:
        raise ValueError("The control-map patch changed an existing binding")
    target = output / "interface/controls/pc/controlmap.txt"
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = patched.replace("\n", "\r\n").encode("utf-8")
    if payload.count(b"\n") != payload.count(b"\r\n") or payload.count(b"\r") != payload.count(b"\r\n"):
        raise ValueError("The control-map output must use CRLF")
    target.write_bytes(payload)
    return {"sourceSha256": source_hash, "native1170Sha256": vanilla_hash,
            "outputSha256": sha256(target), "originalContexts": 17, "patchedContexts": 18,
            "preservedExistingBindings": True}


def patched_scripts(exported: Path, patch_file: Path) -> dict[str, str]:
    scripts = {}
    for patch in json.loads(patch_file.read_text(encoding="utf-8")):
        name = patch["script"]
        if name not in scripts:
            scripts[name] = (exported / name).read_text(encoding="utf-8")
        text = scripts[name]
        if text.count(patch["old"]) != 1:
            raise ValueError(f"Expected one patch anchor in {name}: {patch['old']!r}; exported prefix: {text[:240]!r}")
        scripts[name] = text.replace(patch["old"], patch["new"], 1)
    messages, effects = LAYOUT["notifications"], LAYOUT["activeEffects"]
    if messages["height"] != messages["maxLines"] * messages["lineHeight"] or messages["lineHeight"] % 2:
        raise ValueError("Notification height must contain whole, two-unit-stepped lines")
    tokens = {
        "ESUI_NOTIFICATIONS": re.sub(r'"([A-Za-z_][A-Za-z0-9_]*)":', r"\1:", json.dumps(messages, separators=(",", ":"))),
        "ESUI_NOTIFICATION_MAXLINES": str(messages["maxLines"]),
        "ESUI_NOTIFICATION_STEPS": str(messages["lineHeight"] // 2),
        "ESUI_EFFECT_X": str(effects["x"]), "ESUI_EFFECT_Y": str(effects["y"]),
        "ESUI_EFFECT_SIZE": str(effects["size"]), "ESUI_EFFECT_GROUPCOUNT": str(effects["groupCount"]),
        "ESUI_EFFECT_ORIENTATION": json.dumps(effects["orientation"]),
    }
    for name, text in scripts.items():
        for token, value in tokens.items():
            text = text.replace(token, value)
        scripts[name] = text
    return scripts


def write_scripts(scripts: dict[str, str], imported: Path) -> None:
    for name, text in scripts.items():
        target = imported / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8", newline="\n")


def restore_debug(original: bytes, compiled: bytes) -> bytes:
    """Keep the pinned source mappings for operand-only assembler edits."""
    def section(data: bytes):
        reader = Reader(data)
        reader.pos = 16
        for _ in range(3):
            reader.wstring()
        strings = [reader.wstring() for _ in range(reader.take("H"))]
        start = reader.pos
        if reader.take("B"):
            reader.take("Q")
            for _ in range(reader.take("H")):
                reader.take("HHHB")
                reader.take(f"{reader.take('H')}H")
        return strings, start, reader.pos

    old_strings, old_start, old_end = section(original)
    new_strings, new_start, new_end = section(compiled)
    indices = {name: index for index, name in enumerate(new_strings)}
    debug = bytearray(original[old_start:old_end])
    reader = Reader(debug)
    if reader.take("B"):
        reader.take("Q")
        for _ in range(reader.take("H")):
            for _ in range(3):
                offset = reader.pos
                name = old_strings[reader.take("H")]
                if name not in indices:
                    raise ValueError(f"Reassembled PEX lost debug symbol {name!r}")
                struct.pack_into(">H", debug, offset, indices[name])
            reader.take("B")
            reader.take(f"{reader.take('H')}H")
    return compiled[:new_start] + debug + compiled[new_end:]


def patch_sqm_menu(run, assembler: Path, work: Path, output: Path) -> dict[str, str]:
    movie_work = work / "sqm-menu"
    movie_work.mkdir()
    compiled = output / "mcm/scripts/sqm_menuscript.pex"
    shutil.copyfile(compiled, movie_work / "sqm_menuscript.pex")
    run([str(assembler), "sqm_menuscript", "-D"], cwd=movie_work)
    text = (movie_work / "sqm_menuscript.disassemble.pas").read_text(encoding="utf-8")
    text, count = re.subn(r'(CallMethod AddToggleOption self \S+ "Fade Out On/Off") fadeOut 0\b',
                         r'\1 false 1', text)
    if count != 1:
        raise ValueError("Expected one SQM fade toggle in the pinned MCM script")
    (movie_work / "sqm_menuscript.pas").write_text(text, encoding="utf-8")
    run([str(assembler), "sqm_menuscript"], cwd=movie_work)
    compiled.write_bytes(normalize(restore_debug(compiled.read_bytes(), (movie_work / "sqm_menuscript.pex").read_bytes())))
    source = output / "mcm/scripts/source/sqm_menuscript.psc"
    text = source.read_text(encoding="utf-8")
    old = 'AddToggleOption("Fade Out On/Off", fadeOut)'
    if text.count(old) != 1:
        raise ValueError("Expected one SQM fade toggle in the pinned MCM source")
    source.write_text(text.replace(old, 'AddToggleOption("Fade Out On/Off", false, OPTION_FLAG_DISABLED)'),
                      encoding="utf-8", newline="\n")
    return {path.relative_to(output / "mcm").as_posix(): sha256(path) for path in (compiled, source)}


def patch_effects_menu(run, assembler: Path, work: Path, output: Path) -> dict[str, str]:
    menu = work / "effects-menu"
    menu.mkdir()
    compiled = output / "mcm/scripts/ski_configmenu.pex"
    shutil.copyfile(compiled, menu / compiled.name)
    run([str(assembler), "SKI_ConfigMenu", "-D"], cwd=menu)
    text = (menu / "SKI_ConfigMenu.disassemble.pas").read_text(encoding="utf-8")
    options = "ICON_SIZE|ORIENTATION|HORIZONTAL_ANCHOR|VERTICAL_ANCHOR|GROUP_COUNT|XOFFSET|YOFFSET"
    text, adds = re.subn(r'(CallMethod Add(?:Text|Slider)OptionST self \S+ "EFFECT_WIDGET_(?:' + options + r')"[^\n]*) _effectWidgetFlags(\s+;)',
                         r'\1 1\2', text)
    text, setters = re.subn(r'(CallMethod SetOptionFlagsST self \S+) _effectWidgetFlags( True "EFFECT_WIDGET_ICON_SIZE")',
                            r'\1 1\2', text)
    if adds != 7 or setters != 2:
        raise ValueError("Expected seven fixed-layout SkyUI options and two icon-size flag updates")
    (menu / "SKI_ConfigMenu.pas").write_text(text, encoding="utf-8")
    run([str(assembler), "SKI_ConfigMenu"], cwd=menu)
    compiled.write_bytes(normalize(restore_debug(compiled.read_bytes(), (menu / compiled.name).read_bytes())))
    source = output / "mcm/scripts/source/SKI_ConfigMenu.psc"
    text = source.read_text(encoding="utf-8")
    text, adds = re.subn(r'(Add(?:Text|Slider)OptionST\("EFFECT_WIDGET_(?:' + options + r')"[^\n]*), _effectWidgetFlags\)',
                         r'\1, OPTION_FLAG_DISABLED)', text)
    text, setters = re.subn(r'SetOptionFlagsST\(_effectWidgetFlags, true, "EFFECT_WIDGET_ICON_SIZE"\)',
                            'SetOptionFlagsST(OPTION_FLAG_DISABLED, true, "EFFECT_WIDGET_ICON_SIZE")', text)
    if adds != 7 or setters != 2:
        raise ValueError("The fixed-layout SkyUI MCM source anchors changed")
    source.write_text(text, encoding="utf-8", newline="\n")
    return {path.relative_to(output / "mcm").as_posix(): sha256(path) for path in (compiled, source)}


def patch_dodge_menu(run, assembler: Path, work: Path, output: Path) -> dict[str, str]:
    """Unbind the dodge-style toggle: its G default collides with SQM's use key (issue #153)."""
    menu = work / "dodge-menu"
    menu.mkdir()
    compiled = output / "mcm/scripts/UDMCMMenuScript.pex"
    shutil.copyfile(compiled, menu / compiled.name)
    run([str(assembler), "UDMCMMenuScript", "-D"], cwd=menu)
    text = (menu / "UDMCMMenuScript.disassemble.pas").read_text(encoding="utf-8")
    text, count = re.subn(r"(\.variable DodgeToggleKey Int\s+\.userFlags 0[^\n]*\s+\.initialValue) 34\b", r"\1 -1", text)
    if count != 1:
        raise ValueError("Expected one G default for the dodge-style toggle in the pinned MCM script")
    (menu / "UDMCMMenuScript.pas").write_text(text, encoding="utf-8")
    run([str(assembler), "UDMCMMenuScript"], cwd=menu)
    compiled.write_bytes(normalize(restore_debug(compiled.read_bytes(), (menu / compiled.name).read_bytes())))
    source = output / "mcm/scripts/source/UDMCMMenuScript.psc"
    text = source.read_text(encoding="utf-8")
    old = "int DodgeToggleKey = 34"
    if text.count(old) != 1:
        raise ValueError("Expected one G default for the dodge-style toggle in the pinned MCM source")
    source.write_text(text.replace(old, "int DodgeToggleKey = -1"), encoding="utf-8", newline="\n")
    return {path.relative_to(output / "mcm").as_posix(): sha256(path) for path in (compiled, source)}


def patch_effect_keys(run, assembler: Path, work: Path, output: Path) -> dict[str, str]:
    """Move effect-only G bindings to H (gimmick) and N (Storm Gate)."""
    artifacts = {}
    patches = (
        ("GLENMORIL", "RevMCMScript",
         "7ecb7c2ed3e5f6c3036ec62363cbf55fcc355208945b5c7c8e156f2b7bd0a06d",
         "8622d7c6607aa3fa0a3c14ae724dd8fe74d1165fc287a2731406a34e6905ae32",
         ((r"(\.variable _GimmickKey Int\s+\.userFlags 0[^\n]*\s+\.initialValue) 34\b", r"\g<1> 35"),
          (r"(Assign _GimmickKey) 34\b", r"\g<1> 35")),
         (("Int _GimmickKey = 34 ; G", "Int _GimmickKey = 35 ; H"),
          ("_GimmickKey = 34", "_GimmickKey = 35"))),
        ("Forgotten Magic Redone", "vMCMscript",
         "d23790074dadb6eaa09e3e6d4c3cd694b0457523e5d7692494ca8564831f9de5",
         "3448cb671fc65f7aa783afc7de9357a730b0653377f8e743d901a2dba72cae3d",
         ((r"(\.variable ::keySGT_var Int\s+\.userFlags 0[^\n]*\s+\.initialValue) 34\b", r"\g<1> 49"),),
         (("int property keySGT=34 Auto", "int property keySGT=49 Auto"),)),
    )
    for mod, name, pex_pin, source_pin, operands, anchors in patches:
        base = MO2 / "mods" / mod / "scripts"
        compiled_input, source_input = base / f"{name}.pex", base / "source" / f"{name}.psc"
        if sha256(compiled_input) != pex_pin or sha256(source_input) != source_pin:
            raise ValueError(f"The effect-key input changed: {mod}/{name}")
        stage = work / name
        stage.mkdir()
        shutil.copyfile(compiled_input, stage / compiled_input.name)
        run([str(assembler), name, "-D"], cwd=stage)
        text = (stage / f"{name}.disassemble.pas").read_text(encoding="utf-8")
        for pattern, replacement in operands:
            text, count = re.subn(pattern, replacement, text, flags=re.I)
            if count != 1:
                raise ValueError(f"Expected one effect-key operand in {name}: {pattern}")
        (stage / f"{name}.pas").write_text(text, encoding="utf-8")
        run([str(assembler), name], cwd=stage)
        compiled = output / "mcm/scripts" / compiled_input.name
        compiled.write_bytes(normalize(restore_debug(compiled_input.read_bytes(), (stage / compiled_input.name).read_bytes())))
        text = source_input.read_text(encoding="utf-8")
        for old, new in anchors:
            if text.count(old) != 1:
                raise ValueError(f"Expected one effect-key source anchor in {name}: {old}")
            text = text.replace(old, new, 1)
        source = output / "mcm/scripts/source" / source_input.name
        source.write_text(text, encoding="utf-8", newline="\n")
        artifacts.update({path.relative_to(output / "mcm").as_posix(): sha256(path) for path in (compiled, source)})
    return artifacts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ffdec", type=Path, required=True)
    parser.add_argument("--verify", action="store_true", help="verify the compiled startup filter, menu patches and rendered splash")
    parser.add_argument("--compiler", type=Path, default=local_path("steam_game") / "Papyrus Compiler/PapyrusCompiler.exe")
    parser.add_argument("--imports", type=Path, default=ROOT / ".scratch/stock-1170/Data/Source/Scripts")
    args = parser.parse_args()
    if sha256(args.ffdec) != FFDEC["jarSha256"] or sha256(args.ffdec.parent / "lib/ffdec_lib.jar") != FFDEC["librarySha256"]:
        raise ValueError("The UI patches require the pinned FFDec 20.1.0 jar and library")
    miscutil = MO2 / "mods/PapyrusUtil (1.6.1170)/Scripts/Source/MiscUtil.psc"
    if sha256(miscutil) != MISCUTIL_SHA256:
        raise ValueError("The PapyrusUtil 4.6 file logging API differs from its pinned source")
    original_mcm = mcm_source()
    source = MO2 / "mods/Customizable UI Replacer/interface"
    for relative, expected in INPUTS.items():
        if sha256(source / relative) != expected:
            raise ValueError(f"Input differs from the pinned Customizable UI Replacer movie: {relative}")
    output = HERE / "dist"
    if output.exists():
        shutil.rmtree(output)
    (output / "interface").mkdir(parents=True, exist_ok=True)
    mcm_artifacts = stage_mcm(output)
    controlmap = patch_controlmap(output)
    preset = original_mcm / "Elder Souls - MCM Config Patch.esp"
    if sha256(preset) != PRESET_SHA256:
        raise ValueError("The MCM preset input differs from its pinned hash")
    (output / "scripts/source").mkdir(parents=True, exist_ok=True)
    commands = []
    ffdec = ["java", "-Djna.nosys=true", "-jar", str(args.ffdec.resolve()), "-config", "parallelSpeedUp=0"]
    with (output / "build.log").open("w", encoding="utf-8") as log:
        def run(command, **kwargs):
            commands.append([str(part) for part in command])
            result = subprocess.run(command, capture_output=True, text=True, **kwargs)
            log.write(result.stdout + result.stderr)
            log.flush()
            result.check_returncode()
        with tempfile.TemporaryDirectory(prefix="es-ui-") as temporary:
            work = Path(temporary).resolve()
            if work.is_relative_to(ROOT):
                raise ValueError("Temporary exports must be outside the repository; set TEMP")
            mcm_artifacts.update(patch_sqm_menu(run, args.compiler.with_name("PapyrusAssembler.exe"), work, output))
            mcm_artifacts.update(patch_effects_menu(run, args.compiler.with_name("PapyrusAssembler.exe"), work, output))
            mcm_artifacts.update(patch_dodge_menu(run, args.compiler.with_name("PapyrusAssembler.exe"), work, output))
            mcm_artifacts.update(patch_effect_keys(run, args.compiler.with_name("PapyrusAssembler.exe"), work, output))
            run(ffdec + ["-swf2xml", str(source / "hudmenu.swf"), str(work / "hud.xml")])
            run(ffdec + ["-swf2xml", str(source / "exported/widgets/amotsymbolwidget.swf"), str(work / "signet.xml")])
            run(ffdec + ["-swf2xml", str(source / "exported/widgets/wm/wm_goldcount.swf"), str(work / "gold.xml")])
            art = patch_art(work / "hud.xml", work / "signet.xml", work / "gold.xml", work / "patched.xml")
            run(ffdec + ["-xml2swf", str(work / "patched.xml"), str(work / "art.swf")])
            run(ffdec + ["-onerror", "abort", "-export", "script", str(work / "export"), str(work / "art.swf")])
            scripts = patched_scripts(work / "export/scripts", HERE / "menu-patches.json")
            name = "__Packages/HUDMenu.as"
            native = native_preset()
            literal = json.dumps({"rows": native["rows"], "writes": native["writes"]}, separators=(",", ":"))
            literal = re.sub(r'"([A-Za-z_][A-Za-z0-9_]*)":', r"\1:", literal)
            breath = re.sub(r'"([A-Za-z_][A-Za-z0-9_]*)":', r"\1:", json.dumps(LAYOUT["breath"], separators=(",", ":")))
            core = (HERE / "HUDCore.as.inc").read_text(encoding="utf-8").replace("ESUI_NATIVE_PRESET", literal).replace("ESUI_BREATH", breath)
            core += (HERE / "StartupNotifications.as.inc").read_text(encoding="utf-8")
            scripts[name] = scripts[name].rstrip()[:-1] + core + "}\n"
            write_scripts(scripts, work / "import")
            run(ffdec + ["-onerror", "abort", "-importScript", str(work / "art.swf"), str(output / "interface/hudmenu.swf"), str(work / "import")])
            for relative, movie in ARCHIVE_MOVIES.items():
                movie_work = work / Path(relative).stem
                movie_work.mkdir()
                archive = BsaReader(MO2 / "mods" / movie["archive"])
                try:
                    data = archive.read("interface/" + relative)
                finally:
                    archive.close()
                if hashlib.sha256(data).hexdigest() != movie["sha256"]:
                    raise ValueError(f"Archived movie differs from its pinned hash: {relative}")
                original = movie_work / "input.swf"
                original.write_bytes(data)
                run(ffdec + ["-onerror", "abort", "-export", "script", str(movie_work / "export"), str(original)])
                scripts = patched_scripts(movie_work / "export/scripts", HERE / movie["patches"])
                write_scripts(scripts, movie_work / "import")
                target = output / "interface" / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                run(ffdec + ["-onerror", "abort", "-importScript", str(original), str(target), str(movie_work / "import")])
                if relative == "exported/ahzhudinfo.swf":
                    shutil.copyfile(target, output / "interface/ahzhudinfo.swf")
            imports = work / "papyrus-imports"
            imports.mkdir()
            for base in (args.imports, MO2 / "mods/SKSE Scripts (1.6.1170)/Scripts/Source", HERE / "scripts"):
                for script in base.glob("*.psc"):
                    shutil.copyfile(script, imports / script.name)
            shutil.copyfile(miscutil, imports / miscutil.name)
            papyrus_imports = {path.name: sha256(path) for path in sorted(imports.glob("*.psc"))}
            flags = ROOT / "tools/fix/rom/Classic.flg"
            for script in sorted((HERE / "scripts").glob("*.psc")):
                run([str(args.compiler), str(script), "-optimize", f"-i={imports}", f"-o={output / 'scripts'}", f"-f={flags}"], cwd=work)
                compiled = output / "scripts" / script.with_suffix(".pex").name
                if not compiled.is_file():
                    raise ValueError(f"Papyrus did not produce {compiled.name}")
                compiled.write_bytes(normalize(compiled.read_bytes()))
                shutil.copyfile(script, output / "scripts/source" / script.name)
            glenmoril = MO2 / "mods/GLENMORIL - English Translation/Glenmoril.esm"
            if sha256(glenmoril) != "49bf015abdd817d626ed9bfcaf7c5dd5838062c01570cb893fd66f2792737664":
                raise ValueError("The GLENMORIL global input differs from its pin")
            run(["dotnet", "run", "--project", str(HERE / "Plugin/Plugin.csproj"), "--",
                 str(output / "Elder Souls - UI.esp"), str(preset), str(glenmoril)])
            cleaned_preset = output / "mcm/Elder Souls - MCM Config Patch.esp"
            shutil.move(output / cleaned_preset.name, cleaned_preset)
            mcm_artifacts[cleaned_preset.name] = sha256(cleaned_preset)
    if not NATIVE_FEED.is_file():
        raise ValueError(f"Build the native feed first: plugins\\build.cmd --target elder-souls-ui ({NATIVE_FEED.relative_to(ROOT)} is missing)")
    (output / "SKSE/Plugins").mkdir(parents=True)
    shutil.copyfile(NATIVE_FEED, output / "SKSE/Plugins" / NATIVE_FEED.name)
    menus = build_menus(args.ffdec, output, args.verify)
    splash = build_splash(args.ffdec, output, args.verify)
    startup = None
    if args.verify:
        from verify_startup import verify
        startup = verify(args.ffdec, output / "interface/hudmenu.swf", output / "startup-verification.json")
    artifacts = {path.relative_to(output).as_posix(): sha256(path) for path in sorted(output.rglob("*"))
                 if path.is_file() and not path.is_relative_to(output / "mcm") and path.suffix in (".swf", ".pex", ".psc", ".esp", ".seq", ".nif", ".dds", ".dll")}
    artifacts["interface/controls/pc/controlmap.txt"] = controlmap["outputSha256"]
    audit = {"toolchain": {"ffdec": FFDEC, "miscUtilSourceSha256": MISCUTIL_SHA256, "papyrusCompilerSha256": sha256(args.compiler), "papyrusImports": papyrus_imports}, "mcmModName": MCM_MOD, "mcmInputTreeSha256": MCM_TREE_SHA256, "mcmSource": original_mcm.relative_to(ROOT).as_posix(), "inputs": INPUTS, "archiveMovies": ARCHIVE_MOVIES, "controlmap": controlmap, "presetInputSha256": PRESET_SHA256, "nativePreset": native, "art": art, "menus": menus, "splash": splash, "startup": startup, "artifacts": artifacts, "mcmArtifacts": mcm_artifacts, "commands": commands}
    (output / "build-audit.json").write_text(json.dumps(audit, indent=2), encoding="utf-8")
    print(json.dumps(artifacts, indent=2))


if __name__ == "__main__":
    main()
