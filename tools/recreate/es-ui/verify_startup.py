"""Exercise the startup state machine and notification queue exported from the built HUD, without a game."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent


def message_timeline(document: Path, scripts: Path) -> dict:
    """The MessageText symbol's timeline: labels, stop() frames, and the TextFieldClip alpha keyframes."""
    tags = ET.parse(document).getroot().find("tags")
    exports = {name.text: int(tag.text) for export in tags if export.get("type") == "ExportAssetsTag"
               for tag, name in zip(export.find("tags"), export.find("names"))}
    symbol = exports["MessageText"]
    sprite = next(tag for tag in tags if tag.get("type") == "DefineSpriteTag" and int(tag.get("spriteId")) == symbol)
    frame, depth, labels, stops, alpha = 1, None, {}, [], {}
    for tag in sprite.find("subTags"):
        kind = tag.get("type")
        if kind == "ShowFrameTag":
            frame += 1
        elif kind == "FrameLabelTag":
            labels[tag.get("name")] = frame
        elif kind == "DoActionTag":
            action = (scripts / f"DefineSprite_{symbol}_MessageText/frame_{frame}/DoAction.as").read_text(encoding="utf-8").strip()
            if action != "stop();":
                raise ValueError(f"MessageText frame {frame} has an unmodelled action: {action!r}")
            stops.append(frame)
        elif kind.startswith("PlaceObject"):
            if tag.get("name") == "TextFieldClip":
                depth = tag.get("depth")
            if tag.get("depth") != depth:
                raise ValueError(f"MessageText places an unmodelled child at frame {frame}")
            transform = tag.find("colorTransform")
            if transform is not None:
                if transform.get("hasAddTerms") == "true" and int(transform.get("alphaAddTerm")):
                    raise ValueError(f"MessageText frame {frame} has an unmodelled alpha add term")
                alpha[frame] = 100 * int(transform.get("alphaMultTerm")) / 256 if transform.get("hasMultTerms") == "true" else 100
        else:
            raise ValueError(f"MessageText has an unmodelled {kind} at frame {frame}")
    return {"frames": int(sprite.get("frameCount")), "labels": labels, "stops": stops, "alpha": alpha}


def verify(ffdec: Path, movie: Path, report: Path) -> dict:
    with tempfile.TemporaryDirectory(prefix="es-ui-startup-") as temporary:
        work = Path(temporary)
        command = ["java", "-Djna.nosys=true", "-jar", str(ffdec.resolve()), "-config", "parallelSpeedUp=0", "-onerror", "abort"]
        subprocess.run(command + ["-export", "script", str(work), str(movie.resolve())], check=True, capture_output=True, text=True)
        subprocess.run(command + ["-swf2xml", str(movie.resolve()), str(work / "hud.xml")], check=True, capture_output=True, text=True)
        hud = (work / "scripts/__Packages/HUDMenu.as").read_text(encoding="utf-8")
        messages = (work / "scripts/__Packages/Messages.as").read_text(encoding="utf-8")
        if "ESUIStartupActive ? 1 : 0" not in messages:
            raise ValueError("The compiled notification stack does not reserve its startup row")
        timeline = message_timeline(work / "hud.xml", work / "scripts")
        result = subprocess.run(["node", str(HERE / "verify_startup.cjs")],
                                input=json.dumps({"hud": hud, "messages": messages, "timeline": timeline}),
                                capture_output=True, text=True)
        if not result.stdout:
            raise ValueError("The startup and notification harness did not run:\n" + result.stderr)
        checks = json.loads(result.stdout)
    data = {"movie": movie.name, "sha256": hashlib.sha256(movie.read_bytes()).hexdigest(),
            "method": "Execute the unmodified AS2 method bodies exported from the built SWF (the startup filter, ShowMessage, Messages.Update, "
                      "the native clip layout, and the whole HUD from InitESUI through its frame controller with SetModes and the patched "
                      "ShowElements, fed by a stand-in for the ElderSoulsUI Scaleform functions) in a JavaScript VM with a frame clock, the built MessageText timeline, and a GFx fixture: "
                      "a script write to a timeline child's transform stops the timeline from moving it, and a member variable shadows a "
                      "display-list child of the same name. This checks state, dispatch, visible alpha and clip lookup, "
                      "not rendering, SKSE event delivery or the native feed's values.",
            "messageTimeline": timeline, "checks": checks["passed"], "failed": checks["failed"], "passed": not checks["failed"]}
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    if checks["failed"]:
        raise ValueError("Offline HUD checks failed: " + json.dumps(checks["failed"], indent=2))
    return data


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ffdec", type=Path, required=True)
    parser.add_argument("--movie", type=Path, default=HERE / "dist/interface/hudmenu.swf")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(verify(args.ffdec, args.movie, args.output), indent=2))


if __name__ == "__main__":
    main()
