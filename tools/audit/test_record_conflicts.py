"""Synthetic record chains and small binary plugins for the read-only audit."""
from __future__ import annotations

import copy
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest

import record_conflicts as audit


def row(plugin, fields, kind="Quest"):
    return {"plugin": plugin, "key": "000800:skyrim.esm", "type": kind, "edid": "AuditRecord",
            "flat": audit.canonical(fields)}


def script(value=42, name="AuditScript"):
    return {"VirtualMachineAdapter": {"Scripts": [{"Name": name, "Properties": [{"Name": "Reward", "Data": value}]}]}}


class ConflictChains(unittest.TestCase):
    def setUp(self):
        self.closures = {"one.esp": {"skyrim.esm"}, "two.esp": {"skyrim.esm"},
                         "patch.esp": {"skyrim.esm", "one.esp", "two.esp"}}

    def run_chain(self, chain, owned=(), patches=()):
        return audit.record_audit(chain, self.closures, set(owned), set(patches))

    def test_missing_script_is_reported_with_property(self):
        chain = [row("Skyrim.esm", {}), row("One.esp", script()), row("Two.esp", {})]
        result = self.run_chain(chain)
        vmad = next(r for r in result if r["kind"] == "vmad")
        self.assertEqual(vmad["source"], "One.esp")
        self.assertEqual(vmad["winner"], "Two.esp")
        self.assertTrue(any(r["field"].endswith(".Data") and r["source"] == 42 for r in vmad["lost"]))
        self.assertTrue(any(r["field"].endswith(".Name") and r["source"] == "auditscript" for r in vmad["lost"]))

    def test_property_rebound_and_alias_fragment_removed(self):
        fields = script()
        fields["VirtualMachineAdapter"].update({
            "Aliases": [{"Property": {"Object": {"$form": "000800:Skyrim.esm"}, "Alias": 2},
                         "Scripts": [{"Name": "AliasScript", "Properties": [{"Name": "Target", "Data": 7}]}]}],
            "Fragments": [{"Stage": 10, "StageIndex": 0, "ScriptName": "QF_Audit", "FragmentName": "Fragment_0"}]})
        winner = script(9)
        result = self.run_chain([row("Skyrim.esm", {}), row("One.esp", fields), row("Two.esp", winner)])
        vmad = next(r for r in result if r["kind"] == "vmad")
        self.assertTrue(any("Aliases[" in r["field"] for r in vmad["lost"]))
        self.assertTrue(any("Fragments[" in r["field"] for r in vmad["lost"]))
        self.assertTrue(any(r["source"] == 42 and r["winner"] == 9 for r in vmad["lost"]))

    def test_semantic_reordering_is_not_a_loss(self):
        fields = script()
        fields["VirtualMachineAdapter"]["Scripts"].append({"Name": "Second", "Properties": []})
        winner = copy.deepcopy(fields)
        winner["VirtualMachineAdapter"]["Scripts"].reverse()
        result = self.run_chain([row("Skyrim.esm", {}), row("One.esp", fields), row("Two.esp", winner)])
        self.assertEqual(result, [])

    def test_papyrus_identifier_case_is_not_a_loss(self):
        upper, lower = script(name="AUDITSCRIPT"), script(name="auditscript")
        lower["VirtualMachineAdapter"]["Scripts"][0]["Properties"][0]["Name"] = "reward"
        result = self.run_chain([row("Skyrim.esm", {}), row("One.esp", upper), row("Two.esp", lower)])
        self.assertEqual(result, [])

    def test_serialization_only_difference_is_benign(self):
        chain = [row("Skyrim.esm", {}), row("One.esp", {"VirtualMachineAdapter": {"Version": 5}}),
                 row("Two.esp", {"VirtualMachineAdapter": {"Version": 4}})]
        result = self.run_chain(chain)
        audit.classify(result, [])
        self.assertEqual(result[0]["classification"], "benign")

    def test_own_masters_not_unrelated_predecessor(self):
        self.closures["two.esp"] = {"skyrim.esm", "one.esp"}
        chain = [row("Skyrim.esm", {"A": 0, "B": 0}), row("One.esp", {"A": 1, "B": 0}),
                 row("Two.esp", {"A": 1, "B": 2}), row("Patch.esp", {"A": 1, "B": 0})]
        result = self.run_chain(chain, owned=["patch.esp"])
        self.assertEqual([(r["source"], [f["field"] for f in r["lost"]]) for r in result], [("Two.esp", ["B"])])
        self.assertEqual(result[0]["lost"][0]["base"], 0)

    def test_master_delta_can_be_partly_carried(self):
        chain = [row("Skyrim.esm", {"A": 0, "B": 0}), row("One.esp", {"A": 1, "B": 2}),
                 row("Patch.esp", {"A": 1, "B": 0})]
        result = self.run_chain(chain, owned=["patch.esp"])
        self.assertEqual(result[0]["resolution"], "partial blend")
        self.assertEqual(result[0]["carried_fields"], 1)
        self.assertEqual(result[0]["lost"], [{"field": "B", "base": 0, "source": 2, "winner": 0, "resolution": "revert"}])

    def test_plain_conflict_requires_independent_different_changes(self):
        base = row("Skyrim.esm", {"A": 0, "B": 0})
        result = self.run_chain([base, row("One.esp", {"A": 1, "B": 0}), row("Two.esp", {"A": 0, "B": 2})])
        self.assertEqual([r["kind"] for r in result], ["plain_conflict"])
        self.assertEqual(result[0]["lost"][0]["field"], "A")
        same = self.run_chain([base, row("One.esp", {"A": 1, "B": 0}), row("Two.esp", {"A": 1, "B": 0})])
        self.assertEqual(same, [])
        ignored = self.run_chain([base, row("One.esp", {"A": 1}), row("Two.esp", {"B": 2})], patches=["two.esp"])
        self.assertEqual(ignored, [])

    def test_patch_preserves_changes_on_a_mod_created_record(self):
        source = row("One.esp", {"A": 1})
        winner = row("Patch.esp", {"A": 0})
        source["key"] = winner["key"] = "000800:one.esp"
        result = self.run_chain([source, winner], owned=["patch.esp"])
        self.assertEqual(result[0]["source_delta"], "creation")
        self.assertEqual(result[0]["lost"][0]["source"], 1)
        self.assertEqual(result[0]["lost"][0]["winner"], 0)

    def test_nested_land_membership_is_benign_but_cell_scalars_are_not(self):
        chain = [row("Skyrim.esm", {}, "Cell"),
                 row("One.esp", {"Landscape": {"$record": "000900:One.esp"}, "WaterHeight": 20}, "Cell"),
                 row("Patch.esp", {"WaterHeight": 10}, "Cell")]
        current = self.run_chain(chain, owned=["patch.esp"])
        audit.classify(current, [])
        fields = {field["field"]: field["classification"] for field in current[0]["lost"]}
        self.assertEqual(fields, {"Landscape": "benign", "WaterHeight": "likely defect"})
        self.assertEqual(current[0]["classification"], "likely defect")

    def test_subtitle_formatting_is_benign_but_words_and_markup_are_not(self):
        field = 'Responses[0].Text[Key=0].Value'
        for source, winner, expected in (
                ("Hopefully I'll see you soon.", "Hopefully, I'll see you soon.", "benign"),
                ("I'll see you soon.", "I will see you soon.", "likely defect"),
                ("Hello <Alias=Player>.", "Hello Alias Player.", "likely defect")):
            chain = [row("Skyrim.esm", {}, "DialogResponses"),
                     row("One.esp", {field: source}, "DialogResponses"),
                     row("Patch.esp", {field: winner}, "DialogResponses")]
            current = self.run_chain(chain, owned=["patch.esp"])
            audit.classify(current, [])
            self.assertEqual(current[0]["classification"], expected)

    def test_topic_child_group_metadata_is_not_a_gameplay_field(self):
        chain = [row("Skyrim.esm", {}, "DialogTopic"),
                 row("One.esp", {"Unknown": 10, "Priority": 20}, "DialogTopic"),
                 row("Patch.esp", {"Unknown": 30, "Priority": 40}, "DialogTopic")]
        current = self.run_chain(chain, owned=["patch.esp"])
        audit.classify(current, [])
        fields = {field["field"]: field["classification"] for field in current[0]["lost"]}
        self.assertEqual(fields, {"Priority": "likely defect", "Unknown": "benign"})

    def test_condition_blends_preserve_or_groups_and_new_and_gates(self):
        def condition(number, flags=0, value=1):
            return {"Data": {"Function": number}, "Flags": flags,
                    "CompareOperator": 0, "ComparisonValue": value}
        source = [condition(1, 1), condition(2), condition(3)]
        carried = [condition(4), condition(3), condition(2, 1), condition(1)]
        chain = [row("Skyrim.esm", {}), row("One.esp", {"Conditions": source}),
                 row("Patch.esp", {"Conditions": carried})]
        self.assertEqual(self.run_chain(chain, owned=["patch.esp"]), [])
        broken = [condition(1), condition(2), condition(3)]
        chain[-1] = row("Patch.esp", {"Conditions": broken})
        result = self.run_chain(chain, owned=["patch.esp"])
        self.assertTrue(any(f["field"].endswith(".Flags") and f["source"] == 1 and f["winner"] == 0 for f in result[0]["lost"]))
        changed_value = [condition(1, 1), condition(2, value=9), condition(3)]
        chain[-1] = row("Patch.esp", {"Conditions": changed_value})
        result = self.run_chain(chain, owned=["patch.esp"])
        self.assertTrue(any(f["field"].endswith(".ComparisonValue") for f in result[0]["lost"]))
        duplicate_source = [condition(1, 1, 1), condition(1, 0, 2)]
        duplicate_winner = [condition(1, 1, 2), condition(1, 0, 1)]
        duplicates = [row("Skyrim.esm", {}), row("One.esp", {"Conditions": duplicate_source}),
                      row("Patch.esp", {"Conditions": duplicate_winner})]
        self.assertEqual(self.run_chain(duplicates, owned=["patch.esp"]), [])

    def test_new_benign_membership_does_not_promote_an_inherited_loss(self):
        chain = [row("Skyrim.esm", {}, "Cell"),
                 row("One.esp", {"Landscape": {"$record": "000900:One.esp"}, "WaterHeight": 20}, "Cell"),
                 row("Patch.esp", {"WaterHeight": 10}, "Cell")]
        current = self.run_chain(chain, owned=["patch.esp"])
        original = copy.deepcopy(current)
        original[0]["lost"] = [f for f in original[0]["lost"] if f["field"] == "WaterHeight"]
        audit.classify(current, original)
        self.assertEqual(current[0]["classification"], "intentional")
        self.assertEqual(current[0]["baseline"], "mixed")

    def test_explicit_inherited_defect_review_takes_precedence(self):
        chain = [row("Skyrim.esm", {"A": 0}), row("One.esp", {"A": 1}), row("Patch.esp", {"A": 0})]
        current = self.run_chain(chain, owned=["patch.esp"])
        original = copy.deepcopy(current)
        decision = {"kind": "patch_delta", "record": current[0]["record"], "source": "One.esp", "winner": "Patch.esp",
                    "fields": {"A": {"source": 1, "winner": 0}}, "classification": "likely defect", "evidence": "A reviewed inherited gameplay defect."}
        audit.classify(current, original, [decision])
        self.assertEqual(current[0]["classification"], "likely defect")
        self.assertEqual(current[0]["lost"][0]["classification"], "likely defect")
        self.assertEqual(current[0]["baseline"], "inherited")

    def test_removal_delta_is_not_lost_when_winner_also_removes(self):
        chain = [row("Skyrim.esm", {"Items": [{"Item": {"$form": "000001:Skyrim.esm"}, "Count": 1}]}),
                 row("One.esp", {"Items": []}), row("Patch.esp", {"Items": []})]
        self.assertEqual(self.run_chain(chain, owned=["patch.esp"]), [])

    def test_parity_requires_same_field_source_and_effective_value(self):
        chain = [row("Skyrim.esm", {"A": 0}), row("One.esp", {"A": 1}), row("Patch.esp", {"A": 0})]
        old = self.run_chain(chain, owned=["patch.esp"])
        current = copy.deepcopy(old)
        audit.classify(current, old)
        self.assertEqual(current[0]["classification"], "intentional")
        self.assertEqual(current[0]["baseline"], "inherited")
        current = copy.deepcopy(old)
        current[0]["lost"][0]["winner"] = 3
        audit.classify(current, old)
        self.assertEqual(current[0]["classification"], "likely defect")
        self.assertEqual(current[0]["baseline"], "new in Classic")

    def test_partial_parity_does_not_hide_a_new_loss(self):
        chain = [row("Skyrim.esm", {"A": 0, "B": 0}), row("One.esp", {"A": 1, "B": 2}), row("Patch.esp", {"A": 0, "B": 0})]
        current = self.run_chain(chain, owned=["patch.esp"])
        old = copy.deepcopy(current)
        old[0]["lost"] = old[0]["lost"][:1]
        audit.classify(current, old)
        self.assertEqual(current[0]["baseline"], "mixed")
        self.assertEqual(current[0]["classification"], "likely defect")
        self.assertEqual(current[0]["new_fields"], 1)
        self.assertEqual([f["baseline"] for f in current[0]["lost"]], ["inherited", "new in Classic"])
        self.assertEqual([f["classification"] for f in current[0]["lost"]], ["intentional", "likely defect"])

    def test_parity_does_not_depend_on_patch_provider_category(self):
        chain = [row("Skyrim.esm", {"A": 0}), row("One.esp", {"A": 1}), row("Patch.esp", {"A": 0})]
        current = self.run_chain(chain, owned=["patch.esp"])
        old = copy.deepcopy(current)
        old[0]["kind"] = "plain_conflict"
        audit.classify(current, old)
        self.assertEqual(current[0]["classification"], "intentional")

    def test_parity_uses_original_effective_fields_not_old_delta_membership(self):
        chain = [row("Skyrim.esm", {"A": 0}), row("One.esp", {"A": 1}), row("Patch.esp", {"A": 0})]
        current = self.run_chain(chain, owned=["patch.esp"])
        db = audit.sqlite3.connect(":memory:")
        try:
            db.execute("CREATE TABLE records (key TEXT, position INTEGER, payload TEXT)")
            for position, old in enumerate(chain[1:]):
                db.execute("INSERT INTO records VALUES (?,?,?)", (old["key"], position, audit.json.dumps(old)))
            audit.classify(current, [], history=db)
        finally:
            db.close()
        self.assertEqual(current[0]["classification"], "intentional")
        self.assertEqual(current[0]["baseline"], "inherited")

    def test_only_quest_journal_edge_whitespace_is_benign(self):
        field = 'Stages[Index=15].LogEntries[0].Entry[Key=0].Value'
        chain = [row("Skyrim.esm", {}), row("One.esp", {field: "Quest text. "}), row("Patch.esp", {field: "Quest text."})]
        current = self.run_chain(chain, owned=["patch.esp"])
        audit.classify(current, [])
        self.assertEqual(current[0]["classification"], "benign")
        chain = [row("Skyrim.esm", {}), row("One.esp", {"Other": "Quest text. "}), row("Patch.esp", {"Other": "Quest text."})]
        current = self.run_chain(chain, owned=["patch.esp"])
        audit.classify(current, [])
        self.assertEqual(current[0]["classification"], "likely defect")

    def test_explicit_decision_requires_exact_field_set(self):
        chain = [row("Skyrim.esm", {"A": 0}), row("One.esp", {"A": 1}), row("Patch.esp", {"A": 0})]
        current = self.run_chain(chain, owned=["patch.esp"])
        decision = {"kind": "patch_delta", "record": current[0]["record"], "source": "One.esp", "winner": "Patch.esp",
                    "fields": {"A": {"source": 1, "winner": 0}}, "classification": "benign", "evidence": "Fixture decision: only a display label changes."}
        audit.classify(current, [], [decision])
        self.assertEqual(current[0]["classification"], "benign")
        current = self.run_chain(chain, owned=["patch.esp"])
        decision["fields"] = {"Other": {"source": 1, "winner": 0}}
        audit.classify(current, [], [decision])
        self.assertEqual(current[0]["classification"], "likely defect")
        decision["fields"] = {"A": {"source": 1, "winner": 9}}
        audit.classify(current, [], [decision])
        self.assertEqual(current[0]["classification"], "likely defect")

    def test_ledger_mention_is_not_automatic_intent(self):
        chain = [row("Skyrim.esm", {"A": 0}), row("One.esp", {"A": 1}), row("Patch.esp", {"A": 0})]
        current = self.run_chain(chain, owned=["patch.esp"])
        audit.ledger_matches(current, {"fix": [{"id": "candidate", "status": "pending", "affected": ["AuditRecord"]}]})
        self.assertEqual(current[0]["classification"], "likely defect")
        self.assertEqual(current[0]["ledger_candidates"][0]["id"], "candidate")

    def test_container_exclusions_are_shared_with_existing_exporter(self):
        self.assertEqual(audit.canonical({"Name": "Cell"}), {"Name": "Cell"})
        self.assertTrue(audit.list_owned(Path("mods/Elder Souls - Patches/Test.esp")))
        self.assertFalse(audit.list_owned(Path("mods/Third Party/Test Patch.esp")))

    def test_navmesh_membership_is_not_a_navmesh_deletion(self):
        chain = [row("Skyrim.esm", {}, "Cell"),
                 row("One.esp", {"NavigationMeshes": [{"$record": "000900:One.esp"}]}, "Cell"),
                 row("Patch.esp", {}, "Cell")]
        current = self.run_chain(chain, owned=["patch.esp"])
        audit.classify(current, [])
        self.assertEqual(current[0]["classification"], "benign")

    def test_grid_padding_and_path_case_do_not_hide_real_cell_changes(self):
        chain = [row("Skyrim.esm", {}, "Cell"),
                 row("One.esp", {"Grid": {"Flags": 0x67C80001},
                                  "WaterEnvironmentMap": "data\\textures\\Cube.dds", "WaterHeight": 20}, "Cell"),
                 row("Patch.esp", {"Grid": {"Flags": -541623295},
                                    "WaterEnvironmentMap": "Data\\Textures\\cube.dds", "WaterHeight": 10}, "Cell")]
        current = self.run_chain(chain, owned=["patch.esp"])
        audit.classify(current, [])
        fields = {f["field"]: f["classification"] for f in current[0]["lost"]}
        self.assertEqual(fields["Grid.Flags"], "benign")
        self.assertEqual(fields["WaterEnvironmentMap"], "benign")
        self.assertEqual(fields["WaterHeight"], "likely defect")
        chain[-1]["flat"]["Grid.Flags"] ^= 1
        current = self.run_chain(chain, owned=["patch.esp"])
        audit.classify(current, [])
        self.assertEqual(next(f for f in current[0]["lost"] if f["field"] == "Grid.Flags")["classification"], "likely defect")

    def test_generated_output_owns_only_documented_fields(self):
        chain = [row("Skyrim.esm", {}, "Cell"),
                 row("One.esp", {"OcclusionData": {"$bytes": "AA=="}, "WaterHeight": 20}, "Cell"),
                 row("Occlusion.esp", {"OcclusionData": {"$bytes": "AQ=="}, "WaterHeight": 10}, "Cell")]
        current = self.run_chain(chain, owned=["occlusion.esp"])
        audit.classify(current, [])
        fields = {f["field"]: f["classification"] for f in current[0]["lost"]}
        self.assertEqual(fields["OcclusionData"], "intentional")
        self.assertEqual(fields["WaterHeight"], "likely defect")
        chain[-1]["plugin"] = "Synthesis.esp"
        current = self.run_chain(chain, owned=["synthesis.esp"])
        audit.classify(current, [])
        self.assertTrue(all(f["classification"] == "likely defect" for f in current[0]["lost"]))

    def test_location_additions_merge_but_parent_location_does_not(self):
        chain = [row("Skyrim.esm", {}, "Location"),
                 row("One.esp", {"EnableParentReferencesAdded": [{"Ref": {"$form": "000900:One.esp"}, "Actor": {"$form": "000901:One.esp"}}],
                                  "ParentLocation": {"$form": "000902:One.esp"}}, "Location"),
                 row("Patch.esp", {}, "Location")]
        current = self.run_chain(chain, owned=["patch.esp"])
        audit.classify(current, [])
        self.assertEqual(next(f for f in current[0]["lost"] if f["field"] == "ParentLocation")["classification"], "likely defect")
        self.assertTrue(all(f["classification"] == "benign" for f in current[0]["lost"] if f["field"].startswith("EnableParentReferencesAdded")))

    def test_generated_flags_do_not_hide_enable_state_or_missing_height_data(self):
        chain = [row("Skyrim.esm", {}, "PlacedObject"),
                 row("One.esp", {"RecordFlags": 66560}, "PlacedObject"),
                 row("DynDOLOD.esp", {"RecordFlags": 1024}, "PlacedObject")]
        current = self.run_chain(chain, owned=["dyndolod.esp"])
        audit.classify(current, [])
        self.assertEqual(current[0]["classification"], "intentional")
        chain[1]["flat"]["RecordFlags"] |= 0x800
        current = self.run_chain(chain, owned=["dyndolod.esp"])
        audit.classify(current, [])
        self.assertEqual(current[0]["classification"], "likely defect")
        chain = [row("Skyrim.esm", {}, "Worldspace"),
                 row("One.esp", {"LargeReferences": [1], "MaxHeight": {"CellData": {"$bytes": "AA=="}}}, "Worldspace"),
                 row("Synthesis.esp", {}, "Worldspace")]
        current = self.run_chain(chain, owned=["synthesis.esp"])
        current[0]["winner_is_master"] = False
        audit.classify(current, [])
        self.assertEqual(next(f for f in current[0]["lost"] if f["field"].startswith("LargeReferences"))["classification"], "intentional")
        self.assertEqual(next(f for f in current[0]["lost"] if f["field"].startswith("MaxHeight"))["classification"], "benign")
        chain = [row("Skyrim.esm", {}, "Cell"),
                 row("One.esp", {"MaxHeightData": {"Offset": 20}}, "Cell"),
                 row("Synthesis.esp", {}, "Cell")]
        current = self.run_chain(chain, owned=["synthesis.esp"])
        audit.classify(current, [])
        self.assertEqual(current[0]["classification"], "likely defect")
        chain = [row("Skyrim.esm", {"MaxHeight": {"Min": {"X": 0}}}, "Worldspace"),
                 row("One.esp", {}, "Worldspace"),
                 row("Synthesis.esp", {"MaxHeight": {"Min": {"X": 1}}}, "Worldspace")]
        current = self.run_chain(chain, owned=["synthesis.esp"])
        audit.classify(current, [])
        self.assertEqual(current[0]["classification"], "benign")

    def test_dyndolod_udr_marker_conversion_requires_the_complete_pattern(self):
        source = {"Base": {"$form": "000900:Skyrim.esm"}, "RecordFlags": 2048,
                  "EnableParent": {"Reference": {"$form": "000014:Skyrim.esm"}, "Flags": 1},
                  "Placement": {"Position": {"X": 10, "Y": 20, "Z": -30000}}}
        winner = {"Base": {"$form": "00003B:Skyrim.esm"}, "RecordFlags": 0, "EditorID": "skyrimesm&000800_DynDOLOD_FIX",
                  "Placement": {"Position": {"X": 10, "Y": 20, "Z": -30000}}}
        for change, expected in (({}, "intentional"), ({"Z": -29999}, "likely defect"), ({"X": 11}, "likely defect")):
            current_winner = copy.deepcopy(winner)
            current_winner["Placement"]["Position"].update(change)
            chain = [row("Skyrim.esm", {}, "PlacedObject"), row("One.esp", source, "PlacedObject"),
                     row("DynDOLOD.esm", current_winner, "PlacedObject")]
            current = self.run_chain(chain, owned=["dyndolod.esm"])
            audit.classify(current, [])
            self.assertEqual(current[0]["classification"], expected)
        winner["EditorID"] = "UnrelatedEdit"
        chain = [row("Skyrim.esm", {}, "PlacedObject"), row("One.esp", source, "PlacedObject"),
                 row("DynDOLOD.esm", winner, "PlacedObject")]
        current = self.run_chain(chain, owned=["dyndolod.esm"])
        audit.classify(current, [])
        self.assertEqual(current[0]["classification"], "likely defect")

    def test_carried_new_conditions_do_not_make_an_old_missing_gate_new(self):
        def condition(number):
            return {"Data": {"Function": number}, "Flags": 0, "CompareOperator": 0, "ComparisonValue": 1}
        original_chain = [row("Skyrim.esm", {}), row("One.esp", {"Conditions": [condition(1), condition(2)]}),
                          row("Patch.esp", {"Conditions": [condition(2)]})]
        current_chain = [row("Skyrim.esm", {}), row("One.esp", {"Conditions": [condition(1), condition(2), condition(3)]}),
                         row("Patch.esp", {"Conditions": [condition(2), condition(3)]})]
        current = self.run_chain(current_chain, owned=["patch.esp"])
        db = audit.sqlite3.connect(":memory:")
        try:
            db.execute("CREATE TABLE records (key TEXT, position INTEGER, payload TEXT)")
            for position, item in enumerate(original_chain):
                db.execute("INSERT INTO records VALUES (?,?,?)", (item["key"], position, audit.json.dumps(item)))
            audit.classify(current, [], history=db)
        finally:
            db.close()
        self.assertEqual(current[0]["baseline"], "inherited")
        self.assertEqual(current[0]["classification"], "intentional")

    def test_context_review_requires_matching_input_hashes(self):
        chain = [row("Skyrim.esm", {"A": 0}), row("One.esp", {"A": 1}), row("Patch.esp", {"A": 0})]
        decision = {"kind": "patch_delta", "record": chain[0]["key"], "source": "One.esp", "winner": "Patch.esp",
                    "fields": {"A": {"source": 1, "winner": 0}}, "classification": "benign",
                    "inputs": {"One.esp": "a" * 64, "@active-inputs": "c" * 64}, "evidence": "A context-dependent reviewed copy."}
        for hashes, expected in (({}, "likely defect"),
                                 ({"one.esp": "b" * 64, "@active-inputs": "c" * 64}, "likely defect"),
                                 ({"one.esp": "a" * 64, "@active-inputs": "d" * 64}, "likely defect"),
                                 ({"one.esp": "a" * 64, "@active-inputs": "c" * 64}, "benign")):
            current = self.run_chain(chain, owned=["patch.esp"])
            audit.classify(current, [], [decision], input_hashes=hashes)
            self.assertEqual(current[0]["classification"], expected)

    def test_default_reviews_preserve_the_fingerprinted_verdict(self):
        decisions = audit.json.loads(audit.DEFAULT_DECISIONS.read_text(encoding="utf-8"))
        decision = next(d for d in decisions if d["record"] == "015b1b:glenmoril.esm")
        current = [{"kind": decision["kind"], "record": decision["record"], "type": "GlobalShort",
                    "source": decision["source"], "winner": decision["winner"], "proposal": "Review the fields.",
                    "lost": [{"field": field, **values} for field, values in decision["fields"].items()]}]
        audit.classify(current, [], decisions, input_hashes=decision["inputs"])
        self.assertEqual(current[0]["classification"], "intentional")
        current[0]["lost"][0]["winner"] = 99
        audit.classify(current, [], decisions, input_hashes=decision["inputs"])
        self.assertEqual(current[0]["classification"], "likely defect")

    def test_absent_rnam_in_any_non_master_is_not_a_reference_deletion(self):
        chain = [row("Skyrim.esm", {}, "Worldspace"),
                 row("DynDOLOD.esm", {"LargeReferences": [1], "LodWaterHeight": 20}, "Worldspace"),
                 row("Terrain.esp", {"LodWaterHeight": 10}, "Worldspace")]
        for master, expected in ((False, "intentional"), (True, "likely defect"), (None, "likely defect")):
            with self.subTest(master=master):
                current = self.run_chain(chain, owned=["terrain.esp"])
                current[0]["winner_is_master"] = master
                audit.classify(current, [])
                fields = {f["field"]: f["classification"] for f in current[0]["lost"]}
                self.assertEqual(fields["LargeReferences[0]"], expected)
                self.assertEqual(fields["LodWaterHeight"], "likely defect")
                self.assertEqual(current[0]["classification"], "likely defect")
        chain[-1]["flat"]["LargeReferences[0]"] = 2
        current = self.run_chain(chain, owned=["terrain.esp"])
        current[0]["winner_is_master"] = False
        audit.classify(current, [])
        self.assertEqual(next(f for f in current[0]["lost"] if f["field"] == "LargeReferences[0]")["classification"],
                         "likely defect")


def sub(tag, value):
    return tag.encode() + struct.pack("<H", len(value)) + value


def binary_record(tag, fid, fields):
    body = b"".join(sub(t, v) for t, v in fields)
    return tag.encode() + struct.pack("<IIIIHH", len(body), 0, fid, 0, 44, 0) + body


def plugin(path, records=(), masters=()):
    fields = [("HEDR", struct.pack("<fII", 1.7, len(records), 0x900))]
    for master in masters:
        fields += [("MAST", master.encode() + b"\0"), ("DATA", bytes(8))]
    body = binary_record("TES4", 0, fields)
    groups = {}
    for record in records:
        groups.setdefault(record[:4], []).append(record)
    for tag, rows in groups.items():
        data = b"".join(rows)
        if tag == b"CELL":
            data = b"GRUP" + struct.pack("<Iii", len(data) + 24, 0, 3) + bytes(8) + data
            data = b"GRUP" + struct.pack("<Iii", len(data) + 24, 0, 2) + bytes(8) + data
        body += b"GRUP" + struct.pack("<I", len(data) + 24) + tag + bytes(12) + data
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body)


class BinaryExporter(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        assembly = audit.sf.PROJECT / "bin/Debug/net9.0/StaleForwards.dll"
        sources = [audit.sf.PROJECT / "Program.cs", audit.sf.PROJECT / "StaleForwards.csproj"]
        if not assembly.exists() or any(p.stat().st_mtime > assembly.stat().st_mtime for p in sources):
            result = subprocess.run(["dotnet", "build", str(audit.sf.PROJECT), "--nologo", "--verbosity", "quiet"], capture_output=True, text=True)
            if result.returncode:
                raise RuntimeError(result.stdout + result.stderr)

    def test_typed_vmad_and_index_agree(self):
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            string = lambda s: struct.pack("<H", len(s)) + s.encode()
            vmad = struct.pack("<HHH", 5, 2, 1) + string("AuditScript") + b"\0" + struct.pack("<H", 1)
            vmad += string("Reward") + bytes([3, 1]) + struct.pack("<i", 42)
            record = binary_record("NPC_", 0x800, [("EDID", b"AuditNpc\0"), ("ACBS", bytes(24)), ("VMAD", vmad)])
            path = work / "Fixture.esp"
            plugin(path, [record])
            index = audit.exporter([path], None, work, "index", True)
            rows = list(audit.read_jsonl(index))
            key = rows[0]["key"]
            self.assertNotIn("fields", rows[0])
            self.assertEqual(rows[-1]["count"], 1)
            full = audit.exporter([path], {key}, work, "full")
            data = list(audit.read_jsonl(full))
            fields = audit.canonical(data[0]["fields"])
            self.assertEqual(data[0]["key"], key)
            self.assertEqual(data[0]["type"], "Npc")
            self.assertEqual(fields['VirtualMachineAdapter.Scripts[Name="auditscript"].Properties[Name="reward"].Data'], 42)
            self.assertEqual(data[-1]["excluded_child_groups"]["Cell.Persistent"], 0)

    def test_quest_aliases_fragments_and_child_container_exclusions(self):
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            def text(value):
                return struct.pack("<H", len(value)) + value.encode()
            def attachment(name, prop, value):
                return text(name) + b"\0" + struct.pack("<H", 1) + text(prop) + bytes([3, 1]) + struct.pack("<i", value)
            vmad = struct.pack("<HHH", 5, 2, 1) + attachment("QF_Audit", "Reward", 42)
            vmad += struct.pack("<BH", 2, 1) + text("QF_Audit")
            vmad += struct.pack("<HhiB", 10, 0, 0, 1) + text("QF_Audit") + text("Fragment_0")
            vmad += struct.pack("<H", 1)
            vmad += struct.pack("<HhIHHH", 0, 7, 0x800, 5, 2, 1) + attachment("AliasScript", "Target", 4)
            quest = binary_record("QUST", 0x800, [("EDID", b"AuditQuest\0"), ("VMAD", vmad)])
            cell = binary_record("CELL", 0x801, [("EDID", b"AuditCell\0"), ("DATA", b"\1\0")])
            path = work / "Fixture.esp"
            plugin(path, [quest, cell])
            rows = list(audit.read_jsonl(audit.exporter([path], None, work, "quest")))
            fields = audit.canonical(next(r for r in rows if r.get("type") == "Quest")["fields"])
            self.assertTrue(any("Aliases[" in key and key.endswith(".Data") and value == 4 for key, value in fields.items()))
            self.assertTrue(any("Fragments[" in key and value == "fragment_0" for key, value in fields.items()))
            self.assertEqual(rows[-1]["excluded_child_groups"]["Cell.Persistent"], 1)
            self.assertEqual(rows[-1]["excluded_child_groups"]["Cell.Temporary"], 1)

    def test_snapshot_uses_profile_and_hashes(self):
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            instance = work / "lane"
            profile = instance / "profiles" / audit.sf.PROFILE
            profile.mkdir(parents=True)
            (profile / "modlist.txt").write_text("+Elder Souls - Patches\n+One\n")
            (profile / "plugins.txt").write_text("*One.esp\n*Patch.esp\n")
            (profile / "loadorder.txt").write_text("\n".join([*audit.sf.BASE_MASTERS, "One.esp", "Patch.esp"]))
            def glob(value, fid=0x800):
                return binary_record("GLOB", fid, [("EDID", b"AuditGlobal\0"), ("FNAM", b"f"), ("FLTV", struct.pack("<f", value))])
            for master in audit.sf.BASE_MASTERS:
                plugin(instance / "Stock Game/Data" / master, [glob(0), glob(0, 0x801)] if master == "Skyrim.esm" else [])
            plugin(instance / "mods/One/One.esp", [glob(1), glob(2, 0x801)], ["Skyrim.esm"])
            plugin(instance / "mods/Elder Souls - Patches/Patch.esp", [glob(0)], ["Skyrim.esm", "One.esp"])
            findings, meta = audit.snapshot(instance, audit.sf.PROFILE, work, "fixture")
            self.assertEqual(meta["conflict_records"], 1)
            self.assertEqual(meta["exported_rows"], 3)
            self.assertEqual(meta["list_owned_plugins"], ["patch.esp"])
            self.assertEqual(findings[0]["lost"][0]["field"], "Data")
            self.assertEqual(findings[0]["lost"][0]["source"], 1)
            self.assertEqual(findings[0]["lost"][0]["winner"], 0)
            again, again_meta = audit.snapshot(instance, audit.sf.PROFILE, work, "fixture", reuse=True)
            self.assertEqual(again, findings)
            self.assertEqual(again_meta, meta)
            enriched, enriched_meta = audit.snapshot(instance, audit.sf.PROFILE, work, "fixture", reuse=True,
                                                     baseline_targets={"000801:skyrim.esm"})
            self.assertEqual(enriched, findings)
            self.assertEqual(enriched_meta["exported_rows"], 5)
            self.assertEqual(enriched_meta["conflict_records"], 1)
            (work / "original.sqlite").write_bytes((work / "fixture.sqlite").read_bytes())
            audit.dump(work / "records.json", {"inputs": {"classic": meta, "original": meta},
                                               "findings": findings, "original_findings": findings})
            command = [audit.sys.executable, str(Path(audit.__file__).resolve()), "--reclassify",
                       "--current", str(instance), "--original", str(instance), "--out", str(work)]
            result = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            classified = audit.json.loads((work / "records.json").read_text(encoding="utf-8"))
            self.assertEqual(classified["findings"][0]["classification"], "intentional")
            self.assertEqual(classified["review_decisions"]["path"], audit.sf.relative(audit.DEFAULT_DECISIONS))
            self.assertEqual(classified["review_decisions"]["sha256"], audit.sf.digest(audit.DEFAULT_DECISIONS))
            plugin(instance / "mods/Elder Souls - Patches/Patch.esp", [glob(1)], ["Skyrim.esm", "One.esp"])
            changed, changed_meta = audit.snapshot(instance, audit.sf.PROFILE, work, "fixture", reuse=True)
            self.assertEqual(changed, [])
            self.assertNotEqual(changed_meta["plugins"][-1]["sha256"], meta["plugins"][-1]["sha256"])
            result = subprocess.run(command, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Report inputs changed", result.stderr)


if __name__ == "__main__":
    unittest.main()
