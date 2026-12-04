"""shader_review.py against a synthetic entry-shaders result tree."""
import json
from pathlib import Path
import tempfile
import unittest

import shader_review

CATALOGUE = {
    "shader_candidates": ["Skyrim.esm:03B6CB GhostFXShader", "Skyrim.esm:01C858 WardFXShader",
                          "Skyrim.esm:064D67 GhostEtherealFXShader", "Skyrim.esm:054223 SoulTrapTargetActFXS"],
    "entries": [
        {"reference": "Unslaad.esm:020129", "destination": "Unslaad.esm:020128", "domain": "unslaad", "kind": "door",
         "capture": "E0306", "shader": "Skyrim.esm:03B6CB GhostFXShader"},
        {"reference": "Skyrim.esm:052280", "destination": "Skyrim.esm:05227E", "domain": "japhets-folly", "kind": "precursor",
         "capture": "E0225", "shader": "Skyrim.esm:054223 SoulTrapTargetActFXS"},
        {"reference": "Skyrim.esm:085C55", "destination": "Skyrim.esm:085C53", "domain": "pelagius-mind", "kind": "precursor",
         "capture": "E0255", "shader": "Skyrim.esm:054223 SoulTrapTargetActFXS"},
    ]}
WINDOWS = {"entries": [
    {"capture": "E0306", "base": {"shader": -1}, "windows": {"ES228_Window_Unslaad": {"shader": 26}}},
    {"capture": "E0225", "base": {"shader": -1}, "windows": {}},
]}


def png(path: Path, color: str):
    from PIL import Image
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (640, 360), color).save(path)


def run(rows: Path, capture: str, started: str, status: str, save: str, shots: dict, log=(), native=""):
    """One row folder as run_row and Row leave it: result.json, runtime.jsonl, screenshots/ and the native log copy."""
    folder = rows / started.replace(":", "")
    folder.mkdir(parents=True)
    (folder / "result.json").write_text(json.dumps({"row": "entry-shaders", "entry": capture, "status": status,
                                                    "started": started, "save": save, "reason": f"{status} reason"}))
    calls = list(log)
    for index, (label, color) in enumerate(shots.items(), 1):
        name = f"{index:04d}-{label}"
        png(folder / "screenshots" / f"{name}.png", color)
        source = f"Data\\captures\\{name}.png"  # DevBench reports its own path; retain() keeps only the name
        calls.append({"label": name, "tool": "capture", "args": {"checkpointId": name},
                      "response": {"ok": True, "path": source, "realPath": source}})
    (folder / "runtime.jsonl").write_text("".join(json.dumps(call) + "\n" for call in calls))
    (folder / "log-ElderSoulsDeath.log").write_text(native)
    return folder


class ShaderReviewTest(unittest.TestCase):
    def test_latest_result_screenshots_native_log_and_missing(self):
        with tempfile.TemporaryDirectory() as temp:
            temp = Path(temp)
            rows = temp / "runtime/rows/entry-shaders"
            catalogue, windows = temp / "entry-review.json", temp / "entry-windows.json"
            catalogue.write_text(json.dumps(CATALOGUE))
            windows.write_text(json.dumps(WINDOWS))
            run(rows, "E0306", "2026-12-04T10:00:00+00:00", "fail", "ES228_Base", {"shader-default": "red"})
            resolve = {"label": "Game.GetFormFromFile", "tool": "papyrus",
                       "args": {"action": "call", "script": "Game", "function": "GetFormFromFile", "args": [0x020129, "Unslaad.esm"]},
                       "response": {"called": True, "returned": {"formId": "0x2A020129"}, "returnedType": "Form"}}
            query = {"label": "ElderSouls_DeathScript.ScriptedEntryWarningDomain", "tool": "papyrus",
                     "args": {"action": "call", "script": "ElderSouls_DeathScript", "function": "ScriptedEntryWarningDomain"},
                     "response": {"called": True, "returned": 26, "returnedType": "Int"}}
            newest = run(rows, "E0306", "2026-12-04T11:00:00+00:00", "manual", "ES228_Window_Unslaad",
                         {label: color for label, color in zip(shader_review.LABELS, ("white", "blue", "green", "gray", "purple"))},
                         [resolve, query],
                         "[info] Entry fog: reference=2A020129, domain=26, shader=0003B6CB\n"
                         "[info] Entry fog: reference=11111111, domain=3, shader=00064D67\n"
                         "[info] Entry fog: reference=2A020129, domain=26, shader=0001C858\n")
            run(rows, "E0225", "2026-12-04T11:05:00+00:00", "manual", "ES228_Base", {"disabled-entry-context": "black"})
            out = temp / "runtime/shader-review.md"
            shader_review.main(["--rows", str(rows), "--catalogue", str(catalogue), "--windows", str(windows),
                                "--out", str(out), "--sheets", str(temp / "runtime/shader-review")])
            text = out.read_text()
            line = next(row for row in text.splitlines() if row.startswith("| E0306 |"))
            self.assertIn("| ES228_Window_Unslaad | manual | manual reason |", line)
            self.assertIn("ScriptedEntryWarningDomain 26", line)
            self.assertIn("GhostFXShader (domain 26); WardFXShader (domain 26)", line)
            self.assertNotIn("GhostEtherealFXShader (domain 3)", line)
            self.assertIn("| 26 |", line)
            folder = newest.relative_to(temp / "runtime").as_posix()
            for index, label in enumerate(shader_review.LABELS, 1):
                self.assertIn(f"({folder}/screenshots/{index:04d}-{label}.png)", line)
            disabled = next(row for row in text.splitlines() if row.startswith("| E0225 |"))
            self.assertIn("[context](", disabled)
            self.assertIn("| -1 |", disabled)
            missing = next(row for row in text.splitlines() if row.startswith("| E0255 |"))
            self.assertIn("| missing | no entry-shaders result.json for this capture |", missing)
            self.assertIn("## Missing\n\nE0255\n", text)
            self.assertIn("Outcomes: manual 2, missing 1; 3 captures.", text)
            from PIL import Image
            with Image.open(temp / "runtime/shader-review/unslaad-01.png") as sheet:
                self.assertEqual(sheet.size, (shader_review.THUMB[0] * 5, shader_review.THUMB[1] + shader_review.CAPTION))
                self.assertEqual(sheet.getpixel((shader_review.THUMB[0] * 4 + 128, shader_review.CAPTION + 100)), (128, 0, 128))
            self.assertTrue((temp / "runtime/shader-review/japhets-folly-01.png").is_file())
            self.assertFalse((temp / "runtime/shader-review/pelagius-mind-01.png").exists())


if __name__ == "__main__":
    unittest.main()
