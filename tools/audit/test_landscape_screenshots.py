"""Exercise camera plans and phase guards without contacting a game."""
import contextlib
import io
import json
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import landscape_screenshots as runner


def view():
    return {"name":"bonemist","cow":"cow DLC2SolstheimWorld 7 10","world":"DLC2SolstheimWorld",
            "position":[32768,42496,2928],"camera":{"position":[33418,42346,3178],"pitch_degrees":22,"yaw_degrees":270}}


def setUpModule():
    (runner.ROOT / ".scratch/landscape-gaps").mkdir(parents=True,exist_ok=True)


class ScreenshotTests(unittest.TestCase):
    def test_explicit_camera_is_used_instead_of_the_occluded_default(self):
        calls = runner.commands(view())
        drive = next(args for tool,args in calls if tool == "camera" and args["action"] == "drive")
        self.assertEqual([drive[key] for key in ("x","y","z")],[33418,42346,3178])
        self.assertAlmostEqual(drive["pitch"],22*math.pi/180)
        self.assertAlmostEqual(drive["yaw"],3*math.pi/2)
        self.assertEqual(calls[-1],("camera",{"action":"get"}))
        self.assertEqual(calls[-2][0],"wait")

    def test_default_camera_remains_available_for_unreviewed_locations(self):
        current = view()
        del current["camera"]
        pose = runner.camera_pose(current)
        self.assertEqual([pose[key] for key in ("x","y","z")],[32768,42112,3120])
        self.assertAlmostEqual(pose["pitch"],math.pi/10)
        self.assertEqual(pose["yaw"],0)

    def test_dry_run_has_no_game_or_output_side_effects(self):
        with tempfile.TemporaryDirectory(dir=runner.ROOT / ".scratch/landscape-gaps") as temp:
            folder = Path(temp)
            plan = folder / "plan.json"
            plan.write_text(json.dumps({"schema":2,"views":[view()]}))
            out = folder / "captures"
            output = io.StringIO()
            with patch("sys.argv",["runner","--plan",str(plan),"--phase","before","--flat","--out",str(out)]), \
                    patch.object(runner,"call",side_effect=AssertionError("Unexpected game contact")), \
                    patch.object(runner,"require_slot",side_effect=AssertionError("Unexpected game claim")), \
                    contextlib.redirect_stdout(output):
                runner.main()
            result = json.loads(output.getvalue())
            self.assertFalse(result["execute"])
            self.assertEqual(len(result["batch"]),1)
            self.assertFalse(out.exists())

    def test_after_rejects_a_different_camera_plan_before_game_contact(self):
        with tempfile.TemporaryDirectory(dir=runner.ROOT / ".scratch/landscape-gaps") as temp:
            folder = Path(temp)
            plan = folder / "plan.json"
            plan.write_text(json.dumps({"schema":2,"views":[view()]}))
            out = folder / "captures"
            (out / "before").mkdir(parents=True)
            (out / "before/manifest.json").write_text(json.dumps({"complete":True,"plan_sha256":"different"}))
            with patch("sys.argv",["runner","--plan",str(plan),"--phase","after","--execute","--out",str(out)]), \
                    patch.object(runner,"call",side_effect=AssertionError("Unexpected game contact")), \
                    patch.object(runner,"require_slot",side_effect=AssertionError("Unexpected game claim")), \
                    self.assertRaises(ValueError):
                runner.main()
            self.assertFalse((out / "after").exists())


if __name__ == "__main__":
    unittest.main()
