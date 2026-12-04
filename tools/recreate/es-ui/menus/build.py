"""Build aspect-aware menus from the selected instance's hash-pinned movies."""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
import zlib

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "reconstruct"))
from paths import MO2, ROOT
from wjlib import BsaReader

INPUTS = json.loads((HERE / "inputs.json").read_text(encoding="utf-8"))
DISABLE = ["Dear Diary - 21x9", "Dear Diary - PlayStation Buttons Patch - 21x9",
           "Race Menu - 21x9", "EZ2C Dialogue Menu - 21x9"]
CSF = HERE.parents[1] / "csf-ui"
spec = importlib.util.spec_from_file_location("esui_csf", CSF / "build.py")
csf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(csf)

RECT_METHOD = '''   static function ESUIRect()
   {
      var viewport = Stage.visibleRect;
      var width = Math.min(viewport.width,viewport.height * 16 / 9);
      var height = Math.min(viewport.height,viewport.width * 9 / 16);
      return {x:viewport.x + (viewport.width - width) / 2,y:viewport.y + (viewport.height - height) / 2,width:width,height:height};
   }
'''
DIALOGUE_LAYOUT = '''   var viewport = Stage.visibleRect;
   var width = Math.min(viewport.width,viewport.height * 16 / 9);
   var height = Math.min(viewport.height,viewport.width * 9 / 16);
   this._x = viewport.x + (viewport.width - width) / 2;
   this._y = viewport.y + (viewport.height - height) / 2;
   this._xscale = this._yscale = width / 1280 * 100;
'''
BACKGROUND = '''      var left = {x:Stage.visibleRect.x,y:0};
      var right = {x:Stage.visibleRect.x + Stage.visibleRect.width,y:0};
      this.globalToLocal(left);
      this.globalToLocal(right);
      this.background._x = left.x;
      this.background._width = right.x - left.x;
'''
GRID = '''      this.backgroundBarLower.background._alpha = StatsMenu.BG_ALPHA;
      this.backgroundBarUpper.background._alpha = StatsMenu.BG_ALPHA;
      this.perkNotification.AddPerkTextInstance.background._alpha = StatsMenu.BG_ALPHA;
      var left = Math.abs(this.backgroundBarLower.background._x) + 11;
      var spacing = 1280 / 6;
      var rows = [[13,14,15,16,17,0],[7,8,9,10,11,12],[1,2,3,4,5,6]];
      var row = 0;
      while(row < rows.length)
      {
         var column = 0;
         while(column < rows[row].length)
         {
            var marker = this.SkillMarkers[rows[row][column]];
            marker._x = left + spacing * (column + 0.5);
            marker._y = 82 - row * 45;
            column = column + 1;
         }
         row = row + 1;
      }
'''


def replace(text: str, old: str, new: str, count: int = 1) -> str:
    if text.count(old) != count:
        raise ValueError(f"Expected {count} patch anchors, found {text.count(old)}: {old!r}")
    return text.replace(old, new)


def method_span(text: str, name: str) -> tuple[int, int]:
    match = re.search(r"\bfunction\s+" + re.escape(name) + r"\([^)]*\)\s*\{", text)
    if match is None:
        raise ValueError(f"Missing method {name}")
    start = match.end()
    depth = 1
    for offset in range(start, len(text)):
        if text[offset] == "{":
            depth += 1
        elif text[offset] == "}":
            depth -= 1
            if depth == 0:
                return start, offset
    raise ValueError(f"Unclosed method {name}")


def body(text: str, name: str, replacement: str) -> str:
    start, end = method_span(text, name)
    return text[:start] + "\n" + replacement + "   " + text[end:]


def patch_scripts(kind: str, exported: Path) -> dict[str, str]:
    scripts: dict[str, str] = {}

    def load(name: str) -> str:
        return (exported / name).read_text(encoding="utf-8")

    if kind in ("stats", "race"):
        name = "__Packages/Shared/GlobalFunc.as"
        original = load(name)
        patched = replace(original, "Stage.visibleRect", "viewport", 6)
        patched = replace(patched, "         var _loc3_ = {x:viewport.x",
                          "         var viewport = Shared.GlobalFunc.ESUIRect();\n         var _loc3_ = {x:viewport.x")
        scripts[name] = patched.rstrip()[:-1] + RECT_METHOD + "}\n"
    if kind == "stats":
        name = "__Packages/StatsMenu.as"
        text = csf.apply_patch(load(name), (CSF / "StatsMenu.patch").read_text(encoding="utf-8"))
        text = replace(text, "      Shared.GlobalFunc.SetLockFunction();",
                       '      Stage.scaleMode = "showAll";\n      Stage.align = "";\n      Shared.GlobalFunc.SetLockFunction();')
        old = ('               this["PerkName" + _loc2_]._x = Shared.GlobalFunc.Lerp(0,1280,0,1,StatsMenu.PerkNamesA[_loc4_ + 1]) - this._x;\n'
               '               this["PerkName" + _loc2_]._y = Shared.GlobalFunc.Lerp(0,720,0,1,StatsMenu.PerkNamesA[_loc4_ + 2]) - this._y;')
        new = '''               var point = {x:Stage.visibleRect.x + Stage.visibleRect.width * StatsMenu.PerkNamesA[_loc4_ + 1],y:Stage.visibleRect.y + Stage.visibleRect.height * StatsMenu.PerkNamesA[_loc4_ + 2]};
               this.globalToLocal(point);
               this["PerkName" + _loc2_]._x = point.x;
               this["PerkName" + _loc2_]._y = point.y;'''
        text = replace(text, old, new)
        scripts[name] = body(text, "setAspectRatio", GRID)
    elif kind == "race":
        for stem, count in (("RaceMenu", 9), ("CameraEditor", 3), ("PresetEditor", 3), ("VertexEditor", 5)):
            name = f"__Packages/{stem}.as"
            text = replace(load(name), "Stage.visibleRect", "Shared.GlobalFunc.ESUIRect()", count)
            if stem == "RaceMenu":
                text = replace(text, '      Stage.scaleMode = "showAll";', '      Stage.scaleMode = "showAll";\n      Stage.align = "";')
            scripts[name] = text
        name = "__Packages/BottomBar.as"
        scripts[name] = body(load(name), "positionBackground", BACKGROUND)
    elif kind == "racebar":
        name = "__Packages/BottomBar.as"
        scripts[name] = body(load(name), "positionBackground", BACKGROUND)
    elif kind == "dialogue":
        name = "frame_1/DoAction.as"
        text = load(name)
        anchor = "menu.layout = function()\n{"
        text = replace(text, anchor, "menu.ESUILayout = function()\n{\n" + DIALOGUE_LAYOUT + "};\n" + anchor + "\n   this.ESUILayout();")
        text = replace(text, "menu.onEnterFrame = function()\n{", "menu.onEnterFrame = function()\n{\n   this.ESUILayout();")
        text = replace(text, "   this._x = -35;", "   this.ESUILayout();")
        scripts[name] = text
    else:
        raise ValueError(kind)
    return scripts


def structure(data: bytes) -> dict:
    if data[:3] == b"CWS":
        data = data[:8] + zlib.decompress(data[8:])
    elif data[:3] != b"FWS":
        raise ValueError("Unsupported SWF signature")
    if len(data) != struct.unpack_from("<I", data, 4)[0]:
        raise ValueError("SWF length mismatch")
    bits = "".join(f"{value:08b}" for value in data[8:25])
    width = int(bits[:5], 2)
    rect = []
    for i in range(4):
        number = int(bits[5 + i * width:5 + (i + 1) * width], 2)
        rect.append((number - (1 << width) if number & (1 << (width - 1)) else number) / 20)
    offset = 8 + (5 + 4 * width + 7) // 8 + 4
    header = data[8:offset]
    tags = []
    while offset < len(data):
        value = struct.unpack_from("<H", data, offset)[0]
        offset += 2
        code, size = value >> 6, value & 63
        if size == 63:
            size = struct.unpack_from("<I", data, offset)[0]
            offset += 4
        payload = data[offset:offset + size]
        if len(payload) != size:
            raise ValueError("Truncated SWF tag")
        tags.append((code, payload))
        offset += size
    if rect != [0, 1280, 0, 720] or tags[-1][0] != 0:
        raise ValueError(f"Unexpected movie stage/timeline: {rect}")
    return {"rect": rect, "header": header, "tags": tags}


def build(ffdec: Path, output: Path, verify: bool = False) -> dict:
    """Write four menu overrides beneath output, without changing the instance."""
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    command = ["java", "-Djna.nosys=true", "-jar", str(ffdec.resolve()), "-config", "parallelSpeedUp=0", "-onerror", "abort"]
    audit = {"inputs": INPUTS, "disable": DISABLE, "artifacts": {}, "menus": {}, "runtimeVerified": False}
    with (output / "menus-build.log").open("w", encoding="utf-8") as log:
        def run(args: list[str]) -> str:
            result = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace")
            log.write(result.stdout + result.stderr)
            log.flush()
            result.check_returncode()
            return result.stdout

        with tempfile.TemporaryDirectory(prefix="es-ui-menus-") as temporary:
            work = Path(temporary)
            if work.resolve().is_relative_to(ROOT):
                raise ValueError("Temporary menu exports must be outside the repository")
            for kind, row in INPUTS.items():
                directory = work / kind
                directory.mkdir()
                source = MO2 / "mods" / row["source"]
                if row["member"]:
                    archive = BsaReader(source)
                    try:
                        data = archive.read(row["member"])
                    finally:
                        archive.close()
                else:
                    data = source.read_bytes()
                if hashlib.sha256(data).hexdigest() != row["sha256"]:
                    raise ValueError(f"Pinned {kind} menu differs: {row['source']}")
                original = directory / "input.swf"
                original.write_bytes(data)
                run(command + ["-export", "script", str(directory / "export"), str(original)])
                scripts = patch_scripts(kind, directory / "export/scripts")
                for name, text in scripts.items():
                    target = directory / "import" / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text(text, encoding="utf-8", newline="\n")
                target = output / row["output"]
                target.parent.mkdir(parents=True, exist_ok=True)
                run(command + ["-importScript", str(original), str(target), str(directory / "import")])
                before, after = structure(data), structure(target.read_bytes())
                if before["header"] != after["header"] or len(before["tags"]) != len(after["tags"]):
                    raise ValueError(f"{kind}: the movie stage or tag count changed")
                changes = [{"index": index, "code": a[0]} for index, (a, b) in enumerate(zip(before["tags"], after["tags"])) if a != b]
                if not changes or any(row["code"] not in (12, 59) for row in changes):
                    raise ValueError(f"{kind}: non-script artwork/timeline changed: {changes}")
                audit["artifacts"][row["output"]] = hashlib.sha256(target.read_bytes()).hexdigest()
                audit["menus"][kind] = {"stage": after["rect"], "changedTags": changes, "unchangedArtworkAndTimeline": True}
                if verify:
                    run(command + ["-export", "script", str(directory / "verified"), str(target)])
                    second = directory / "repeat.swf"
                    run(command + ["-importScript", str(original), str(second), str(directory / "import")])
                    if target.read_bytes() != second.read_bytes():
                        raise ValueError(f"{kind}: repeated build is not byte-identical")
                    audit["menus"][kind]["deterministic"] = True
            if verify:
                result = run(["node", str(HERE / "verify.cjs"), str(work)])
                audit["verification"] = json.loads(result)
    (output / "menus-audit.json").write_text(json.dumps(audit, indent=2) + "\n", encoding="utf-8")
    return audit


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ffdec", required=True, type=Path)
    parser.add_argument("--output", type=Path, default=HERE.parent / "dist")
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    print(json.dumps(build(args.ffdec, args.output, args.verify), indent=2))


if __name__ == "__main__":
    main()
