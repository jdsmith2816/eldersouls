import unittest

from PIL import Image

import runtime_rows as runner


class AssetPlan(unittest.TestCase):
    def test_every_uncorrected_path_has_a_check(self):
        plan = runner.asset_plan()
        self.assertEqual(len(plan), 42)
        self.assertEqual(sum(asset["classification"] == "unrecoverable" for asset in plan), 41)
        for asset in plan:
            self.assertTrue(asset["records"] or asset["owner"], asset["asset"])

    def test_forms_are_plugin_and_local_id(self):
        items = runner.asset_items(runner.asset_plan())
        self.assertEqual(len(items), len(set(items)))
        for item in items:
            plugin, local = item.split(":", 1)[1].rsplit(":", 1)
            self.assertIn(plugin.casefold(), runner.PLUGINS)
            self.assertIn(plugin, runner.PLUGINS.values())
            self.assertRegex(local, r"^[0-9A-F]{6}$")

    def test_batch_starts_with_the_fixture(self):
        self.assertEqual(runner.items([])[0], "fixture")
        self.assertNotIn("fixture", runner.items(["rows"]))

    def test_asset_number_expands_to_its_checks(self):
        plan = runner.asset_plan()
        self.assertEqual(runner.items(["asset:4"]), [f"record:{record['id']}" for record in plan[3]["records"]])
        chosen = runner.items(["asset:5", "asset:6"])
        self.assertEqual(len(chosen), len(set(chosen)))
        with self.assertRaises(ValueError):
            runner.items(["asset:99"])


class Summons(unittest.TestCase):
    """Placed templated actors carry a temporary 0xFF base; a summon is known by the base it was placed from."""

    class Game:
        def __init__(self, actors, placed_from):
            self.actors, self.placed_from = actors, placed_from

        def form(self, key):
            return {"form": "0xBC" + key.rsplit(":", 1)[1]}  # Monsters Merged.esp loads at index BC

        def refs(self, form_type):
            return self.actors

        def call(self, script, function, target=None, *args):
            return {"formId": self.placed_from[target["form"]]}

    def actor(self, ref, base, alive=True, loaded=True):
        return {"formId": ref, "base": {"formId": base}, "position": [0, 0, 0],
                "actor": {"alive": alive, "loaded3D": loaded}}

    def test_summons_are_found_through_their_placed_base(self):
        game = self.Game([self.actor("0xFF0014CE", "0xFF0014CF"), self.actor("0xFF0014C3", "0xFF0014D0"),
                          self.actor("0xFF0014C4", "0xFF0014C5", alive=False), self.actor("0xFF0014C6", "0xFF0014C7", loaded=False)],
                         {"0xFF0014CE": "0xBC014C2C", "0xFF0014C3": "0xBC001F97", "0xFF0014C4": "0xBC014C2C", "0xFF0014C6": "0xBC014C2C"})
        self.assertEqual(list(runner.summon_refs(game)), ["0xFF0014CE"])


class Classification(unittest.TestCase):
    def frame(self, colour=None):
        image = Image.new("RGB", (200, 100), (40, 40, 40))
        if colour:
            image.paste(Image.new("RGB", (40, 40), colour), (80, 30))
        return image

    def test_unchanged_view_is_invisible(self):
        metrics = [runner.frame_metrics(self.frame(), self.frame())]
        self.assertEqual(runner.classify_visual(metrics), "invisible or purple")

    def test_drawn_object_is_visible(self):
        metrics = [runner.frame_metrics(self.frame((200, 180, 120)), self.frame())]
        self.assertEqual(runner.classify_visual(metrics), "no visible problem")

    def test_missing_texture_magenta_is_flagged(self):
        metrics = [runner.frame_metrics(self.frame((255, 0, 255)), self.frame())]
        self.assertEqual(runner.classify_visual(metrics), "invisible or purple")

    def test_no_geometry_is_invisible(self):
        metrics = [runner.frame_metrics(self.frame((200, 180, 120)), self.frame())]
        self.assertEqual(runner.classify_visual(metrics, geometry=0), "invisible or purple")

    def test_worst_prefers_crash(self):
        self.assertEqual(runner.worst(["no visible problem", "silent", "crash"]), "crash")


if __name__ == "__main__":
    unittest.main()
