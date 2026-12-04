"""Coverage and disposition contracts for the preserved audit triage."""
import unittest

from triage_stale import build, classify, render


def finding(**changes):
    row = dict(mod="Serana Dialogue Add-On (1.6.1170)", plugin="Elder Souls - General Patch.esp",
               record="012eb9:dawnguard.esm", type="DialogResponses", field="Flags",
               old=1, new=2, later=1, verdict="possible stale", edid=None)
    row.update(changes)
    return row


def report(*findings):
    return {"counts": {"possible stale": len(findings)},
            "mods": [{"mod": row["mod"], "findings": [row]} for row in findings]}


class TriageTests(unittest.TestCase):
    def test_additive_containers_are_not_scalar_overwrites(self):
        for kind, field in (("Cell", 'Persistent[$record="001234:skyrim.esm"]'),
                            ("Cell", "Temporary.@order"), ("Worldspace", "SubCells[0].BlockNumberX"),
                            ("DialogTopic", "Responses.@order")):
            with self.subTest(kind=kind, field=field):
                self.assertEqual(classify(finding(type=kind, field=field)), "container")
        self.assertEqual(classify(finding(type="Cell", field="WaterHeight")), "sda-water")
        self.assertEqual(classify(finding(type="DialogTopic", field="Name[Key=0].Value")), "sda-integration")

    def test_case_only_paths_do_not_change_asset_identity(self):
        row = finding(mod="Soulmancer Music Merge (1.6.1170)", type="Cell", field="WaterEnvironmentMap",
                      old="Data/Textures/Cubemaps/Cave.dds", new="data\\textures\\cubemaps\\cave.dds")
        self.assertEqual(classify(row), "path-case")
        with self.assertRaisesRegex(ValueError, "Unclassified"):
            classify({**row, "new": "textures/other.dds"})

    def test_beast_face_mask_does_not_accept_new_gameplay_fields(self):
        row = finding(mod="Beast Hair Horn Beard and Brow (1.6.1170)", type="Npc")
        for field in ("Height", "Configuration.HealthOffset", "Packages.@order", "Template"):
            self.assertEqual(classify({**row, "field": field}), "beast-classic")
        self.assertEqual(classify({**row, "field": 'HeadParts[$form="000c50:beasthhbb.esp"]'}), "beast-face")

    def test_every_row_has_one_class_and_staged_verdict_is_not_a_fix_claim(self):
        first = finding()
        second = finding(field="PreviousDialog", verdict="intentional")
        result = build(report(first, second), report({**first, "later": 3, "verdict": "intentional"}))
        self.assertEqual(sum(result["class_counts"].values()), 2)
        self.assertEqual(result["class_counts"], {"sda-integration": 1, "independent": 1})
        self.assertEqual(result["findings"][0]["staged_verdict"], "intentional")
        self.assertIn("not by itself proof", render(result))

    def test_serana_readback_evidence_controls_disposition(self):
        row = finding()
        proof = {"rows": [{**row, "classification": "already handled",
                           "reason": "The winning GP takes NEW.", "staged_value": 2}]}
        result = build(report(row), serana=proof)
        self.assertEqual(result["class_counts"], {"sda-handled": 1})
        self.assertEqual(result["findings"][0]["staged_value"], 2)
        proof["rows"][0]["classification"] = "genuine stale"
        with self.assertRaises(KeyError):
            build(report(row), serana=proof)

    def test_reference_regressions_cannot_be_reported_as_complete(self):
        for groupb in ({"newReferenceProblems": ["new problem"], "combinedReferenceProblems": 202},
                       {"newReferenceProblems": [], "combinedReferenceProblems": 203}):
            with self.assertRaisesRegex(ValueError, "202-problem baseline"):
                build(report(finding()), groupb=groupb)

    def test_unexpected_record_shape_fails_instead_of_defaulting_safe(self):
        with self.assertRaisesRegex(ValueError, "Unclassified"):
            classify(finding(mod="Unexpected replacement", type="Weapon"))


if __name__ == "__main__":
    unittest.main()
