"""Build the Elder Souls HUD from hash-pinned Customizable UI Replacer movies."""
from __future__ import annotations

import argparse
from copy import deepcopy
import hashlib
import json
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "reconstruct"))
from paths import MO2, ROOT, local_path
sys.path.insert(0, str(HERE.parents[1] / "fix"))
from rom.script_edits import normalized_header

INPUTS = {
    "hudmenu.swf": "f51deba110acdea3e4ebf75b81cf30f91ca981f9771ed0ccf47b376bc26e00e2",
    "exported/widgets/amotsymbolwidget.swf": "1e5300cf804fe457a8afe3bc1ae74514c1c6ec178366a8f6bfc8813efff43261",
}
ID_FIELDS = ("spriteId", "shapeId", "characterID", "characterId", "morphShapeId")
PRESET_SHA256 = "249c6488af381a740f4043d036a7e8d337363dddd0fddd5435e93d81bcbd9ef3"
REFERENCE_FIELDS = ("characterId", "bitmapId", "fontId")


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


def bounds(ids: dict[int, ET.Element], number: int, frame: int = 1) -> tuple[float, float, float, float]:
    tag = ids[number]
    shape = tag.find("shapeBounds")
    if shape is not None:
        return tuple(float(shape.get(key)) for key in ("Xmin", "Ymin", "Xmax", "Ymax"))
    display = {}
    current = 1
    for node in tag.find("subTags"):
        kind = node.get("type")
        if kind == "ShowFrameTag":
            if current == frame:
                break
            current += 1
        elif kind.startswith("PlaceObject"):
            depth = node.get("depth")
            old_id, old_matrix = display.get(depth, (None, None))
            child = int(node.get("characterId", "0")) if node.get("placeFlagHasCharacter") == "true" else old_id
            matrix = node.find("matrix") if node.get("placeFlagHasMatrix") == "true" else old_matrix
            display[depth] = child, matrix
        elif kind.startswith("RemoveObject"):
            display.pop(node.get("depth"), None)
    points = []
    for child, matrix in display.values():
        if child not in ids:
            continue
        box = bounds(ids, child)
        sx = float(matrix.get("scaleX")) / 65536 if matrix.get("hasScale") == "true" else 1
        sy = float(matrix.get("scaleY")) / 65536 if matrix.get("hasScale") == "true" else 1
        rx = float(matrix.get("rotateSkew0")) / 65536 if matrix.get("hasRotate") == "true" else 0
        ry = float(matrix.get("rotateSkew1")) / 65536 if matrix.get("hasRotate") == "true" else 0
        for x in (box[0], box[2]):
            for y in (box[1], box[3]):
                points.append((x * sx + y * ry + float(matrix.get("translateX")),
                               y * sy + x * rx + float(matrix.get("translateY"))))
    if not points:
        raise ValueError(f"No artwork bounds for symbol {number}")
    return min(p[0] for p in points), min(p[1] for p in points), max(p[0] for p in points), max(p[1] for p in points)


def patch_art(hud_path: Path, signet_path: Path, output: Path) -> dict:
    hud = ET.parse(hud_path)
    tags = hud.getroot().find("tags")
    source = ET.parse(signet_path).getroot().find("tags")
    original = definitions(source)
    selected = symbol_dependencies(original, 70)
    hud_ids = definitions(tags)
    first = max(hud_ids) + 1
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
    ET.SubElement(ET.SubElement(export, "tags"), "item").text = str(remap[70])
    ET.SubElement(ET.SubElement(export, "names"), "item").text = "ESUI_Signet"
    tags.insert(insert, export)
    artwork = patch_bar_frames(tags, hud_ids, insert + 1, max(remap.values()) + 1)
    hud.write(output, encoding="utf-8", xml_declaration=True)
    return {"signetCharacterRemap": remap, "barArtwork": artwork}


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
            "originalFramePlacements": frame_counts}


def native_preset() -> dict:
    base = MO2 / "mods/Elder Souls - MCM Configuration"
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
    source = MO2 / "mods/Elder Souls - MCM Configuration"
    inputs = {path.relative_to(source).as_posix(): sha256(path) for path in source.rglob("*")
              if path.is_file() and path.name != "meta.ini"}
    tree_hash = hashlib.sha256(json.dumps(inputs, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    if tree_hash != "12184dbda3bd0e7e8fb1d89b7657b2c41394f366378212e996decea0306c731c":
        raise ValueError(f"The base MCM input tree changed: {tree_hash}")
    target = output / "mcm"
    if target.exists():
        shutil.rmtree(target)
    excluded = {"lih_main.pex", "lih_configmenu.pex", "lih_main.psc", "lih_configmenu.psc", "elder souls - mcm config patch.esp"}
    artifacts = {}
    for name, digest in inputs.items():
        if Path(name).name.lower() in excluded:
            continue
        destination = target / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / name, destination)
        artifacts[name] = digest
    return artifacts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ffdec", type=Path, required=True)
    parser.add_argument("--compiler", type=Path, default=local_path("steam_game") / "Papyrus Compiler/PapyrusCompiler.exe")
    parser.add_argument("--imports", type=Path, default=ROOT / ".scratch/stock-1170/Data/Source/Scripts")
    args = parser.parse_args()
    source = MO2 / "mods/Customizable UI Replacer/interface"
    for relative, expected in INPUTS.items():
        if sha256(source / relative) != expected:
            raise ValueError(f"Input differs from the pinned Customizable UI Replacer movie: {relative}")
    output = HERE / "dist"
    (output / "interface").mkdir(parents=True, exist_ok=True)
    mcm_artifacts = stage_mcm(output)
    preset = MO2 / "mods/Elder Souls - MCM Configuration/Elder Souls - MCM Config Patch.esp"
    if sha256(preset) != PRESET_SHA256:
        raise ValueError("The MCM preset input differs from its pinned hash")
    (output / "scripts/source").mkdir(parents=True, exist_ok=True)
    commands = []
    ffdec = ["java", "-Djna.nosys=true", "-jar", str(args.ffdec.resolve())]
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
            run(ffdec + ["-swf2xml", str(source / "hudmenu.swf"), str(work / "hud.xml")])
            run(ffdec + ["-swf2xml", str(source / "exported/widgets/amotsymbolwidget.swf"), str(work / "signet.xml")])
            art = patch_art(work / "hud.xml", work / "signet.xml", work / "patched.xml")
            run(ffdec + ["-xml2swf", str(work / "patched.xml"), str(work / "art.swf")])
            run(ffdec + ["-onerror", "abort", "-export", "script", str(work / "export"), str(work / "art.swf")])
            scripts = {}
            for patch in json.loads((HERE / "menu-patches.json").read_text(encoding="utf-8")):
                name = patch["script"]
                text = scripts.setdefault(name, (work / "export/scripts" / name).read_text(encoding="utf-8"))
                if text.count(patch["old"]) != 1:
                    raise ValueError(f"Expected one patch anchor in {name}: {patch['old']}")
                scripts[name] = text.replace(patch["old"], patch["new"], 1)
            name = "__Packages/HUDMenu.as"
            native = native_preset()
            literal = json.dumps({"rows": native["rows"], "writes": native["writes"]}, separators=(",", ":"))
            literal = re.sub(r'"([A-Za-z_][A-Za-z0-9_]*)":', r"\1:", literal)
            core = (HERE / "HUDCore.as.inc").read_text(encoding="utf-8").replace("ESUI_NATIVE_PRESET", literal)
            scripts[name] = scripts[name].rstrip()[:-1] + core + "}\n"
            for name, text in scripts.items():
                target = work / "import" / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(text, encoding="utf-8", newline="\n")
            run(ffdec + ["-onerror", "abort", "-importScript", str(work / "art.swf"), str(output / "interface/hudmenu.swf"), str(work / "import")])
            imports = work / "papyrus-imports"
            imports.mkdir()
            for base in (args.imports, MO2 / "mods/SKSE Scripts (1.6.1170)/Scripts/Source", HERE / "scripts"):
                for script in base.glob("*.psc"):
                    shutil.copyfile(script, imports / script.name)
            flags = ROOT / "tools/fix/rom/Classic.flg"
            for script in sorted((HERE / "scripts").glob("*.psc")):
                run([str(args.compiler), str(script), "-optimize", f"-i={imports}", f"-o={output / 'scripts'}", f"-f={flags}"], cwd=work)
                compiled = output / "scripts" / script.with_suffix(".pex").name
                if not compiled.is_file():
                    raise ValueError(f"Papyrus did not produce {compiled.name}")
                compiled.write_bytes(normalized_header(compiled.read_bytes()))
                shutil.copyfile(script, output / "scripts/source" / script.name)
            run(["dotnet", "run", "--project", str(HERE / "Plugin/Plugin.csproj"), "--", str(output / "Elder Souls - UI.esp"), str(preset)])
    artifacts = {path.relative_to(output).as_posix(): sha256(path) for path in sorted(output.rglob("*"))
                 if path.is_file() and not path.is_relative_to(output / "mcm") and path.suffix in (".swf", ".pex", ".psc", ".esp", ".seq")}
    audit = {"inputs": INPUTS, "presetInputSha256": PRESET_SHA256, "nativePreset": native, "art": art, "artifacts": artifacts, "mcmArtifacts": mcm_artifacts, "commands": commands}
    (output / "build-audit.json").write_text(json.dumps(audit, indent=2), encoding="utf-8")
    print(json.dumps(artifacts, indent=2))


if __name__ == "__main__":
    main()
