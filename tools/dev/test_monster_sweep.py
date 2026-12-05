"""Offline tests. These do not certify any Skyrim monster or run a game."""
from __future__ import annotations

from argparse import Namespace
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import monster_inventory as inv
import monster_sweep as sweep
import monster_sweep_build as build
import monster_judge
import monster_stage
import monster_cases as cases
from tools.recreate.death.scan.inventory import vmad, walk
from tools.reconstruct.esp_edit import Record
from tools.fix.monsters import runtime_rows


def base(key, kind="NPC_", **fields):
    return dict(id=key, type=kind, flags=0, links=[], entries=[], assets=[], scripts=[], errors=[],
                provider_plugin="Creatures.esp", provider="fixture", mod="fixture", edid="Boss", name="Boss",
                actor_flags=0x20, aggression=2, template_flags=0, inventory=[], **fields)


class InventoryTests(unittest.TestCase):
    def test_nested_lists_resolve_unique_boss_and_reject_cycles(self):
        table = {"boss": base("boss"), "inner": base("inner", "LVLN"), "outer": base("outer", "LVLN")}
        table["inner"]["entries"] = ["boss"]
        table["outer"]["entries"] = ["inner", "boss"]
        self.assertEqual(inv.leaves("outer", table), ["boss"])
        table["inner"]["entries"] = ["outer"]
        with self.assertRaises(ValueError):
            inv.leaves("outer", table)

    def test_template_inheritance_resolves_every_leveled_variant(self):
        table = {"child": base("child", race="unused", template="list"),
                 "one": base("one", race="wolf"), "two": base("two", race="dragon"), "list": base("list", "LVLN")}
        table["child"]["template_flags"] = 1
        table["list"]["entries"] = ["one", "two"]
        self.assertEqual(inv.inherit("child", "race", 1, table), ["wolf", "dragon"])

    def test_asset_normalization_keeps_parent_relative_havok_paths_inside_data(self):
        self.assertEqual(inv.asset_path("meshes/actors/wolf/characters/../behaviors/wolf.hkx"), "meshes/actors/wolf/behaviors/wolf.hkx")
        self.assertEqual(inv.asset_path("Textures\\Creatures\\Wolf.dds", "textures"), "textures/creatures/wolf.dds")
        with self.assertRaises(ValueError):
            inv.asset_path("meshes/../../escape.nif")

    def test_malformed_vmad_does_not_drop_the_monster(self):
        raw = build.record("NPC_", 0x01000801, build.sub("EDID", b"BrokenBoss\0") + build.sub("VMAD", b"broken"))
        row = inv.decode_record(raw, dict(path="Creatures.esp", mod="creatures"), ["Skyrim.esm", "Creatures.esp"])
        self.assertEqual(row["id"], "creatures.esp:000801")
        self.assertIn("Malformed VMAD", row["errors"][0])

    def test_loose_assets_win_over_mounted_bsa(self):
        class Archive:
            files = {"meshes\\wolf.nif": None, "textures\\wolf.dds": None}
            def close(self):
                pass
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "meshes").mkdir()
            (root / "meshes/wolf.nif").write_bytes(b"loose")
            layout = dict(archives=[dict(vfs_visible=True, mod="archive", path="wolf.bsa")], roots=[("loose", root)])
            with patch.object(inv, "BsaReader", return_value=Archive()):
                assets = inv.Assets(layout)
                self.assertEqual(assets.check("meshes/wolf.nif")["provider"]["mod"], "loose")
                self.assertEqual(assets.check("textures/wolf.dds")["provider"]["mod"], "archive")
                self.assertFalse(assets.check("meshes/missing.nif")["exists"])
                assets.close()

    def test_generated_observer_has_player_and_six_actor_aliases(self):
        raw = build.fixture_plugin()
        quest = next(Record(record) for tag, record, _, _ in walk(raw) if tag == b"QUST")
        bindings = vmad(quest.get(b"VMAD"), lambda fid: fid, quest=True)
        self.assertEqual([row["name"] for row in bindings], ["ESMonsterSweep", "ESMonsterSweepPlayer"] + ["ESMonsterSweepActor"] * 6)
        self.assertEqual([row["alias_attachment"]["alias"] for row in bindings[1:]], list(range(7)))
        self.assertEqual([inv.u32(value) for tag, value in quest.subs if tag == b"ALST"], list(range(7)))

    def test_character_havok_paths_resolve_from_the_project_root(self):
        assets = object.__new__(inv.Assets)
        assets.dependencies = {}
        assets.hkx_roots = {}
        raw = {
            "meshes/actors/wolf/wolfproject.hkx": b"hkbProjectData\0Characters\\Wolf.hkx\0",
            "meshes/actors/wolf/characters/wolf.hkx": b"hkbCharacterData\0Behaviors Wolf\\WolfBehavior.hkx\0Animations\\Bite.hkx\0..\\SharedKillMoves\\Wolf\\Paired.hkx\0",
            "meshes/actors/wolf/behaviors wolf/wolfbehavior.hkx": b"hkbBehaviorGraph\0AnimObjectCheers.hkx\0",
        }
        assets.winners = {key: dict(kind="test") for key in raw}
        assets.read = raw.__getitem__
        project = assets.expand("meshes/actors/wolf/wolfproject.hkx")
        character = assets.expand(project["dependencies"][0])
        self.assertEqual(character["dependencies"], ["meshes/actors/wolf/behaviors wolf/wolfbehavior.hkx"])
        self.assertEqual(assets.dependencies[character["dependencies"][0]]["hkx_type"], "behavior-graph")
        self.assertEqual(assets.dependencies[character["dependencies"][0]]["dependencies"], [])

    def test_float_tag_in_race_is_not_mistaken_for_a_formid(self):
        raw = build.record("RACE", 0x01000801, build.sub("PNAM", struct.pack("<f", 5.0)) +
                           build.sub("ANAM", b"Actors\\Wolf\\Character Assets\\Skeleton.nif\0"))
        row = inv.decode_record(raw, dict(path="Creatures.esp", mod="creatures"), ["Skyrim.esm", "Creatures.esp"])
        self.assertEqual(row["errors"], [])
        self.assertEqual(row["skeletons"], ["meshes/actors/wolf/character assets/skeleton.nif"])

    def test_null_texture_set_is_not_a_missing_record_dependency(self):
        name = b"ElkNeck3\0"
        raw = build.record("ARMA", 0x050D3E9C, build.sub("MO2S", struct.pack("<II", 1, len(name)) + name + struct.pack("<II", 0x28, 0)))
        row = inv.decode_record(raw, dict(path="018Auri.esp", mod="auri"), ["Skyrim.esm", "018Auri.esp"])
        self.assertNotIn("skyrim.esm:000028", row["links"])
        linked = build.record("ARMA", 0x050D3E9C, build.sub("MO2S", struct.pack("<II", 1, len(name)) + name + struct.pack("<II", 0x01000802, 0)))
        kept = inv.decode_record(linked, dict(path="018Auri.esp", mod="auri"), ["Skyrim.esm", "018Auri.esp"])
        self.assertIn("018auri.esp:000802", kept["links"])

    def test_master_slot_remap_is_not_a_material_npc_change(self):
        before = build.record("NPC_", 0x01000801, build.sub("EDID", b"Boss\0") + build.sub("RNAM", struct.pack("<I", 0x12345)))
        after = build.record("NPC_", 0x02000801, build.sub("EDID", b"Boss\0") + build.sub("RNAM", struct.pack("<I", 0x01012345)))
        plugin = dict(path="Creatures.esp", mod="creatures")
        first = inv.decode_record(before, plugin, ["Skyrim.esm", "Creatures.esp"])
        second = inv.decode_record(after, plugin, ["Other.esm", "Skyrim.esm", "Creatures.esp"])

        self.assertEqual(first["material_sha256"], second["material_sha256"])

    def test_non_master_formid_slot_resolves_to_self_like_the_typed_reader(self):
        raw = build.record("INGR", 0x0003AD70, build.sub("EFID", struct.pack("<I", 0x0715DDBA)))
        row = inv.decode_record(raw, dict(path="AlchemyAdjustments.esp", mod="alchemy"),
                                ["Skyrim.esm", "Update.esm", "Dawnguard.esm", "HearthFires.esm",
                                 "Dragonborn.esm", "USSEP.esp", "AlchemyAdjustments.esp"])
        self.assertEqual(row["EFID"], ["alchemyadjustments.esp:15ddba"])
        self.assertEqual(row["errors"], [])

    def test_leveled_spell_list_resolves_to_concrete_spells(self):
        raw = build.record("LVSP", 0x01000801, build.sub("LVLO", struct.pack("<HHIHH", 1, 0, 0x01000802, 1, 0)))
        row = inv.decode_record(raw, dict(path="Creatures.esp", mod="creatures"), ["Skyrim.esm", "Creatures.esp"])
        spell = base("creatures.esp:000802", "SPEL")
        self.assertEqual(inv.leaves(row["id"], {row["id"]: row, spell["id"]: spell}), ["creatures.esp:000802"])

    def test_unused_template_scripts_and_inventory_are_not_actor_dependencies(self):
        child_id, parent_id, race_id = "creatures.esp:000801", "creatures.esp:000802", "creatures.esp:000803"
        child = base(child_id, template=parent_id)
        child["template_flags"] = 1
        child["scripts"] = [dict(name="Child", status=0, properties=[])]
        parent = base(parent_id, race=race_id)
        parent["links"] = ["unused-missing-item"]
        parent["scripts"] = [dict(name="UnusedParent", status=0, properties=[])]
        race = base(race_id, "RACE")
        race["skeletons"] = ["meshes/test/skeleton.nif"]
        race["projects"] = ["meshes/test/behaviors wolf/test.hkx"]
        race["assets"] = [dict(path=path) for path in race["skeletons"] + race["projects"]]
        facegen = "meshes/actors/character/facegendata/facegeom/creatures.esp/00000802.nif"
        assets = Namespace(winners={facegen: {}}, expand=lambda path: dict(asset=path, exists=True, dependencies=[], errors=[], hkx_type="behavior-graph" if path.endswith(".hkx") else None))
        providers = {"scripts/child.pex": [dict(eligible=True, code_sha256="valid")]}
        monsters, _, _ = inv.inventory({}, {child_id: child, parent_id: parent, race_id: race}, {child_id}, assets, providers)
        self.assertEqual(monsters[0]["static_failures"], [])
        self.assertEqual([binding["script"]["name"] for binding in monsters[0]["scripts"]], ["Child"])
        self.assertIn(facegen, monsters[0]["assets"])

    def test_inventory_scanner_keeps_soul_gems_keys_and_torches(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            header = build.record("TES4", 0, build.sub("HEDR", struct.pack("<fII", 1.7, 4, 0x805)) + build.sub("MAST", b"Skyrim.esm\0") + build.sub("DATA", bytes(8)))
            items = [("SLGM", 0x01000802), ("KEYM", 0x01000803), ("LIGH", 0x01000804)]
            actor = build.record("NPC_", 0x01000801, b"".join(build.sub("CNTO", struct.pack("<Ii", fid, 1)) for _, fid in items))
            raw = header + actor + b"".join(build.record(kind, fid, build.sub("EDID", kind.encode() + b"\0")) for kind, fid in items)
            (root / "Creatures.esp").write_bytes(raw)
            with patch.object(inv, "ROOT", root):
                table, _, errors = inv.records(dict(plugins=[dict(path="Creatures.esp", mod="creatures")]))
            self.assertEqual(errors, [])
            self.assertEqual([table[row["item"]]["type"] for row in table["creatures.esp:000801"]["inventory"]], ["SLGM", "KEYM", "LIGH"])

class ProgressTests(unittest.TestCase):
    def setUp(self):
        self.state = sweep.fresh_progress(dict(fingerprint="pinned", monsters=[dict(id=str(n)) for n in range(8)]), 4)
        self.task = self.state["pending"].pop(0)
        self.state["attempts"] = 1

    def test_crash_preserves_both_halves_ahead_of_untested_work(self):
        sweep.finish_attempt(self.state, self.task, "crash", {"log": "crash.log"})
        self.assertEqual([row["members"] for row in self.state["pending"]], [["0", "1"], ["2", "3"], ["4", "5", "6", "7"]])
        self.assertEqual(self.state["bisection"][0]["status"], "split")

    def test_singleton_crash_is_reported_without_dropping_the_other_half(self):
        self.task["members"] = ["boss"]
        sweep.finish_attempt(self.state, self.task, "crash", {"log": "crash.log"})
        self.assertEqual(self.state["results"]["boss"]["status"], "fail")
        self.assertEqual(self.state["bisection"][0]["status"], "isolated-crash")
        self.assertEqual(self.state["pending"][0]["members"], ["4", "5", "6", "7"])

    def test_two_noncrashing_halves_do_not_invent_a_culprit(self):
        sweep.finish_attempt(self.state, self.task, "crash", {})
        for _ in range(2):
            child = self.state["pending"].pop(0)
            sweep.finish_attempt(self.state, child, "pass", {})
        self.assertEqual(self.state["bisection"][0]["status"], "interaction-or-not-reproduced")

    def test_interruption_without_crash_log_retries_whole_batch(self):
        self.state["inflight"] = dict(task=self.task, output="row", started=0)
        sweep.interrupted(self.state, {})
        self.assertEqual(self.state["pending"][0]["members"], ["0", "1", "2", "3"])
        self.assertEqual(self.state["bisection"], [])

    def test_recorded_own_crash_after_interruption_starts_bisection(self):
        self.state["inflight"] = dict(task=self.task, output="row", started=0)
        sweep.interrupted(self.state, {"status": "crash", "evidence": {"output": "row", "crash_logs": ["row/crash.log"]}})
        self.assertEqual(self.state["pending"][0]["members"], ["0", "1"])

    def test_unrelated_crash_logs_do_not_change_a_passing_attempt(self):
        self.state["inflight"] = dict(task=self.task, output="row", started=0)
        sweep.interrupted(self.state, {"status": "pass", "evidence": {"crash_logs": ["some-other-game.log"]}})
        self.assertEqual(self.state["pending"][0], self.task)
        self.assertEqual(self.state["bisection"], [])

    def test_setup_failure_requeues_the_same_task_without_bisection(self):
        sweep.finish_attempt(self.state, self.task, "incomplete", {"error": "base save missing"})
        self.assertEqual(self.state["pending"][0], self.task)
        self.assertEqual(self.state["bisection"], [])



class CaseSelectionTests(unittest.TestCase):
    def fixture(self, definitions):
        table, monsters = {}, []
        for key, race, skeleton in definitions:
            table[key] = base(key, race=race, WNAM=["mod.esp:00a000"], attack_data=[], ATKR=[])
            table[race] = base(race, "RACE", WNAM=[], attack_data=[])
            monsters.append(dict(id=key, name=key, edid=key, provider_plugin="WinningPatch.esp",
                unique=False, aggression=0, races=[race], skeletons=[skeleton], animation_projects=["vanilla.hkx"],
                behavior_graphs=["vanilla-behavior.hkx"], spells=[], static_failures=[]))
        table["mod.esp:00a000"] = base("mod.esp:00a000", "ARMO", armature=["mod.esp:00a001"])
        table["mod.esp:00a001"] = dict(base("mod.esp:00a001", "ARMA"),
            assets=[dict(field="MOD2", path="male.nif"), dict(field="MOD3", path="female.nif")])
        return dict(fingerprint="pinned", monsters=monsters), table

    def plan(self, data, table):
        return cases.build(data, table, {"vanilla.nif"}, {"vanilla.hkx"}, {"vanilla-behavior.hkx"})

    def test_added_owner_custom_race_and_risk_order_define_scope(self):
        data, table = self.fixture([
            ("skyrim.esm:000801", "mod.esp:000100", "custom.nif"),
            ("mod.esp:000802", "skyrim.esm:000137", "meshes/actors/character/character assets/skeleton.nif"),
            ("mod.esp:000803", "mod.esp:000101", "meshes/actors/character/character assets/skeleton.nif"),
            ("mod.esp:000804", "mod.esp:000102", "vanilla.nif"),
            ("mod.esp:000805", "mod.esp:000103", "custom.nif")])
        plan = self.plan(data, table)
        self.assertEqual([case["representative"] for case in plan["cases"]],
                         ["mod.esp:000805", "mod.esp:000804", "mod.esp:000803"])
        self.assertEqual(plan["eligible_bases"], 3)
        self.assertEqual(len(plan["excluded"]), 2)
        self.assertTrue(plan["cases"][-1]["custom_race_humanoid"])

    def test_equivalent_added_bases_share_one_mapped_representative(self):
        data, table = self.fixture([("mod.esp:000801", "mod.esp:000100", "custom.nif"),
                                    ("other.esp:000802", "mod.esp:000100", "custom.nif")])
        plan = self.plan(data, table)
        self.assertEqual(plan["case_count"], 1)
        self.assertEqual(plan["cases"][0]["members"], ["mod.esp:000801", "other.esp:000802"])
        plan["spell_coverage"] = dict(tier1_targets={})
        plan["spell_metadata"] = {}
        selected = cases.select(data, plan)
        self.assertEqual(len(selected["monsters"]), 1)
        self.assertEqual(selected["monsters"][0]["represented_bases"], plan["cases"][0]["members"])
        self.assertEqual(len(data["monsters"]), 2)

    def test_distinct_spells_attack_data_body_models_and_sex_do_not_collapse(self):
        for variation in ("spells", "attack", "body", "sex"):
            with self.subTest(variation=variation):
                data, table = self.fixture([("mod.esp:000801", "mod.esp:000100", "custom.nif"),
                                            ("mod.esp:000802", "mod.esp:000100", "custom.nif")])
                if variation == "spells":
                    data["monsters"][1]["spells"] = [dict(id="mod.esp:009000", kind="SPEL", type=4)]
                elif variation == "attack":
                    table["mod.esp:000802"]["attack_data"] = [dict(event="attackStart", data=["different"])]
                elif variation == "sex":
                    table["mod.esp:000802"]["actor_flags"] |= 1
                else:
                    table["mod.esp:000802"]["assets"] = [dict(field="MODL", path="different-body.nif")]
                self.assertEqual(self.plan(data, table)["case_count"], 2)

    def test_live_tier_collapses_races_and_bodies_but_prefers_custom_spell_coverage(self):
        data, table = self.fixture([("mod.esp:000801", "mod.esp:000100", "custom.nif"),
                                    ("mod.esp:000802", "mod.esp:000101", "custom.nif")])
        data["monsters"][1]["spells"] = [dict(id="mod.esp:009000", kind="SPEL", type=0)]
        metadata = {"mod.esp:009000": dict(custom=True, castable=True, cast_time_seconds=0.5, wait_seconds=5.5, spit=dict(cast_type=2))}
        def assign(_data, _metadata, selected):
            return dict(tier1_targets={selected[0]["representative"]: ["mod.esp:009000"]}, tier2_targets=[])
        with patch.dict(sys.modules, {"monster_spell_coverage": Namespace(assign_coverage=assign)}):
            plan = cases.tiers(data, self.plan(data, table), metadata)
        self.assertEqual(plan["case_count"], 1)
        self.assertEqual(plan["cases"][0]["representative"], "mod.esp:000802")
        self.assertEqual(plan["cases"][0]["members"], ["mod.esp:000801", "mod.esp:000802"])
        selected = cases.select(data, plan)
        self.assertTrue(selected["monsters"][0]["spells"][0]["cast_target"])
        self.assertEqual(selected["monsters"][0]["spells"][0]["cast_wait_seconds"], 5.5)
        self.assertEqual(selected["monsters"][0]["spells"][0]["cast_type"], 2)

    def test_case_reader_accepts_only_hash_matched_snapshots(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            flat = root / "lanes/flat/Game/Data"
            flat.mkdir(parents=True)
            header = build.record("TES4", 0, build.sub("HEDR", struct.pack("<fII", 1.7, 1, 0x801)) +
                                  build.sub("MAST", b"Skyrim.esm\0") + build.sub("DATA", bytes(8)))
            actor = build.record("NPC_", 0x01000800, build.sub("EDID", b"AddedMonster\0"))
            raw = header + actor
            (flat / "Added.esp").write_bytes(raw)
            data = dict(plugins=[dict(path="nonexistent-mutable-source/Added.esp", mod="Added",
                                     sha256=inv.hashlib.sha256(raw).hexdigest())])
            with patch.object(cases, "ROOT", root):
                table, _, _, _, approvals, snapshots = cases.read_records(data, {})
            self.assertIn("added.esp:000800", table)
            self.assertEqual(approvals, [])
            self.assertEqual(snapshots[0]["path"], "lanes/flat/Game/Data/Added.esp")
            source = root / data["plugins"][0]["path"]
            source.parent.mkdir(parents=True)
            source.write_bytes(raw)
            (flat / "Added.esp").write_bytes(b"unapproved flat overlay")
            with patch.object(cases, "ROOT", root):
                table, _, _, _, _, snapshots = cases.read_records(data, {})
            self.assertIn("added.esp:000800", table)
            self.assertEqual(snapshots[0]["path"], data["plugins"][0]["path"])
            data["plugins"][0]["sha256"] = "0" * 64
            with patch.object(cases, "ROOT", root):
                table, _, _, _, approvals, _ = cases.read_records(data, {"added.esp": inv.hashlib.sha256(raw).hexdigest()})
            self.assertIn("added.esp:000800", table)
            self.assertEqual(approvals[0]["release_sha256"], inv.hashlib.sha256(raw).hexdigest())

    def test_attack_links_are_canonical_across_master_slot_changes(self):
        def raw(slot):
            payload = struct.pack("<ffIIfffIfff", 1.0, 0.5, slot << 24 | 0x12345, 0, 0.0, 0.0, 0.0,
                                  slot << 24 | 0x23456, 0.0, 1.0, 1.0)
            return build.record("RACE", (slot + 1) << 24 | 0x800,
                                build.sub("ATKD", payload) + build.sub("ATKE", b"attackStart\0"))
        plugin = dict(path="Boss.esp", mod="Boss")
        before = cases.decode(raw(0), plugin, ["Skyrim.esm", "Boss.esp"])
        after = cases.decode(raw(1), plugin, ["Other.esm", "Skyrim.esm", "Boss.esp"])
        self.assertEqual(before["attack_data"], after["attack_data"])


class ErrorTests(unittest.TestCase):
    def test_error_header_count_uses_reference_in_complete_stack(self):
        monster = dict(id="creatures.esp:000801", scripts=[dict(script=dict(name="WolfScript"))])
        lines = ["[12/4] Error: bad property", "stack:", "  [WolfScript (FF001234)].Go()", "  more detail",
                 "[12/4] Error: unrelated", "stack:", "  [Other (FF005678)].Go()", "[12/4] [ESMonsterSweep] spell=foo"]
        result = sweep.papyrus_errors(lines, monster, "0xFF001234")
        self.assertEqual(result["count"], 1)
        self.assertEqual(len(result["unattributed"]), 1)
        self.assertIn("more detail", result["attributed"][0])

    def test_root_translation_cannot_stand_in_for_bone_rotation(self):
        self.assertFalse(sweep.pose_changed([[0.0] * 12], [[0.0] * 12]))
        self.assertTrue(sweep.pose_changed([[0.0] * 12], [[0.01] + [0.0] * 11]))

    def test_corpse_bone_fallback_skips_names_that_do_not_return_transforms(self):
        def read(name):
            return None if name == "NPC Head" else [0.0] * 12
        self.assertEqual(sweep.readable_bones(["NPC Head", "NPC Spine", "NPC Pelvis"], read), ["NPC Spine", "NPC Pelvis"])
        self.assertEqual(sweep.readable_bones(["NPC Head"], read), [])

    def test_external_actor_and_load_errors_are_not_actor_owned_script_failures(self):
        monster = dict(id="creatures.esp:000801", scripts=[dict(script=dict(name="WolfScript"))])
        lines = ["[12/4] Error: bad graph", "stack:", "  [Active effect on (FF001234)].UDBattleReady.Go()",
                 "[12/4] Error: load bind", "  UnrelatedScript (01000801)",
                 "[12/4] Error: own script", "  [WolfScript (FF001234)].Go()"]
        result = sweep.papyrus_errors(lines, monster, "0xFF001234")
        self.assertEqual(result["count"], 1)
        self.assertEqual(len(result["external_actor_errors"]), 1)
        self.assertEqual(len(result["unattributed"]), 1)
    def test_dodge_id_fetch_is_expected_even_when_the_actor_script_is_on_the_stack(self):
        monster = dict(id="creatures.esp:000801", scripts=[dict(script=dict(name="defaultGhostScript"))])
        lines = ["[12/4] error: cannot fetch variable named DodgeID of type int, returning 0.",
                 "stack:", "  [(FF001234)].defaultGhostScript.GetAnimationVariableInt() - \"<native>\" Line ?",
                 "  [Active effect 1 on (FF001234)].UDBattleReady.DodgeStyleCheck() - \"UDBattleReady.psc\" Line 355",
                 "[12/4] Error: own script", "  [defaultGhostScript (FF001234)].Go()"]
        result = sweep.papyrus_errors(lines, monster, "0xFF001234")
        self.assertEqual(result["count"], 1)
        self.assertEqual(len(result["expected"]), 1)
        self.assertNotIn("DodgeID", result["attributed"][0])

    def test_report_keeps_uncertain_visuals_separate_from_mechanical_passes(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory)
            results = {key: dict(status="pass", evidence=str(out), failures=[]) for key in ("clear", "uncertain", "broken")}
            results["crashed"] = dict(status="fail", failures=["Isolated process crash"], evidence={"output": str(out)})
            inv.save(out / "judge.json", dict(visual_verdicts=dict(clear="pass", uncertain="review", broken="fail"),
                frames=[dict(creature="uncertain", frame="uncertain.png")],
                review=[dict(frame="uncertain.png", question="missing_parts", probability=0.5)]))
            def render(data, folder, state):
                (folder / "report.md").write_text("# Monster sweep\n", encoding="utf-8")
            with patch.object(sweep.inventory, "render", side_effect=render) as renderer:
                sweep.render_report(dict(monsters=[{}, {}, {}, {}]), out, dict(results=results, gate="full"))
            rendered = renderer.call_args.args[2]["results"]
            self.assertEqual({key: value["status"] for key, value in rendered.items()},
                             dict(clear="pass", uncertain="review", broken="fail", crashed="fail"))
            self.assertTrue(all(results[key]["status"] == "pass" for key in ("clear", "uncertain", "broken")))
            self.assertEqual(sweep.load(out / "visual-review.json"),
                             [dict(creature="uncertain", frame="uncertain.png", question="missing_parts", probability=0.5)])
    def test_core_report_fails_only_a_missing_body_or_purple_texture(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory)
            results = {key: dict(status="pass", evidence=str(out), failures=[]) for key in ("posed", "purple", "clear")}
            frame = str(out / "alive.png")
            inv.save(out / "judge.json", dict(
                visual_verdicts=dict(posed="fail", purple="fail", clear="pass"),
                frames=[dict(creature="posed", frame=frame), dict(creature="purple", frame=frame + ".2"),
                        dict(creature="clear", frame=frame + ".3")],
                failures=[dict(frame=frame, question="bind_pose", expected=False),
                          dict(frame=frame + ".2", question="textured", expected=True)],
                review=[]))
            def render(data, folder, state):
                (folder / "report.md").write_text("# Monster sweep\n", encoding="utf-8")
            with patch.object(sweep.inventory, "render", side_effect=render) as renderer:
                sweep.render_report(dict(monsters=[{}, {}, {}]), out, dict(results=results, gate="core"))
            rendered = renderer.call_args.args[2]["results"]
            self.assertEqual({key: value["status"] for key, value in rendered.items()},
                             dict(posed="pass", purple="fail", clear="pass"))

    def test_control_gate_requires_mechanics_but_not_image_certainty(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory)
            with patch.object(sweep, "control_signature", return_value={"driver": "current"}):
                with self.assertRaisesRegex(RuntimeError, "Run --control"):
                    sweep.require_controls(out)
                state = dict(signature={"driver": "current"}, pending=[], inflight=None,
                    results={key: dict(status="pass", evidence=str(out)) for key in sweep.CONTROLS})
                inv.save(out / "control-progress.json", state)
                sweep.require_controls(out)
                inv.save(out / "judge.json", dict(status="review", calibrated=False))
                sweep.require_controls(out)
                state["results"][sweep.CONTROLS[0]]["status"] = "fail"
                inv.save(out / "control-progress.json", state)
                with self.assertRaisesRegex(RuntimeError, "vanilla control failed"):
                    sweep.require_controls(out)


class ScenarioRow:
    def __init__(self, fault=None):
        self.fault = fault
        self.out = Path("offline-evidence")
        self.cursors = [Namespace(lines=[])]
        self.spawned = []
        self.dead = False
        self.step = 0
        self.gold = 0
        self.corpse_gold = 1
        self.menu_open = False

    def poll_logs(self):
        if self.fault == "papyrus":
            self.cursors[0].lines.append(
                "[12/05/2026 - 09:00:00AM] error: (FF001234): Cannot call EnableNoWait() on a None object\n"
                "stack:\n\t[ (FF001234)]._Lull_MajerDeathScript_1.OnDeath() - \"_Lull_MajerDeathScript_1.psc\" Line 1")

    def until(self, name, predicate, **kwargs):
        for _ in range(3):
            if predicate():
                return
        raise sweep.rows.RowTimeout(name)

    def ref(self, ref):
        loaded = self.fault != "no3d" and not (self.dead and self.fault == "corpse")
        return dict(position=[0, 0, 0], actor=dict(loaded3D=loaded))

    def skeleton(self, ref, slot):
        return ["Head", "Spine"]

    def pose(self, slot, bones, world=False):
        self.step += 1
        return [[0.0 if self.fault == "animation" else self.step * 0.1] * 12 for _ in bones]

    def pose_or_loaded(self, ref, slot, bones, world=False):
        return list(bones), self.pose(slot, bones, world=world)

    def control(self, function, *args):
        if function == "GetHits":
            return 0 if self.fault == "hit" else 1
        if function == "GetCasts":
            return 0 if self.fault == "cast" else 1

    def vm(self, script, function, target=None, *args):
        if function == "GetActorBase":
            return {"formId": "0x01000801"}
        if function == "IsEssential":
            return False
        if function == "IsInvulnerable":
            return False
        if function == "Is3DLoaded":
            return self.fault != "drop3d"
        if function == "GetActorKnockState":
            return 7
        if function == "Kill":
            if self.fault == "invulnerable":
                token = str(target["form"]).replace("0x", "").upper()
                self.cursors[0].lines.append("(%s): is invulnerable and cannot be killed." % token)
            else:
                self.dead = True
        if function == "IsDead":
            return self.dead
        if function == "GetItemCount":
            return self.gold if target == sweep.PLAYER else self.corpse_gold
        if function == "DropObject":
            self.corpse_gold -= 1
            return {"formId": "0xFF000456"}
        if function == "Activate":
            if args != (sweep.PLAYER, True):
                raise AssertionError("Pickup must use default engine processing")
            if target["form"] == "0xFF001234":
                self.menu_open = True
                return True
            if self.fault != "pickup":
                self.gold += 1
            return True
        if function.startswith("GetAnimationVariable"):
            return 1
        if function == "GetNumEffects":
            return 1
        if function == "GetNthEffectMagicEffect":
            return {"formId": "0x01000811"}
        if function == "HasMagicEffect":
            return True
        if function.startswith("GetPosition"):
            return 120.0 if "X" in function else 0.0

    def items(self, ref):
        return [dict(formId="0x0000000F", count=self.corpse_gold)]

    def check(self, name, actual, expected):
        if actual != expected:
            raise AssertionError(name)

    def resolve(self, identity):
        return {"form": "0x01000802"}

    def frame_actor(self, ref):
        return {}

    def stage_actor(self, ref, **kwargs):
        return {}
    def stage_melee(self, ref):
        return 120.0
    def console(self, command):
        return []



    def menus(self):
        return ["ContainerMenu"] if self.menu_open else []

    def invoke(self, tool, args, label):
        if tool == "menu" and args["action"] == "close":
            self.menu_open = False

    def capture_actor(self, monster, ref, check):
        return "frame.png"


class TierRuntimeTests(unittest.TestCase):
    def test_forced_cast_asserts_the_event_and_the_effect(self):
        row = ScenarioRow()
        calls, consoles = [], []
        original = row.vm
        def vm(*args):
            calls.append(args)
            return original(*args)
        row.vm = vm
        row.console = lambda command: consoles.append(command) or []
        checks, failures = {}, []
        monster = dict(spells=[dict(id="custom.esp:000800", type=0, kind="SPEL", cast_type=1, cast_target=True, cast_wait_seconds=2.5)])
        sweep.check_spells(row, monster, {"form": "0xFF001234"}, 0, Namespace(combat_timeout=45), checks, failures)
        self.assertEqual(failures, [])
        self.assertTrue(checks["spells"][0]["effect_applied"])
        self.assertEqual(checks["spells"][0]["cast_events"], 1)
        self.assertIn(("Spell", "RemoteCast"), [(call[0], call[1]) for call in calls])
        self.assertFalse(any(".cast " in command for command in consoles))
        self.assertFalse(sweep.melee_distance_ok(334))
        self.assertTrue(sweep.melee_distance_ok(90))
        self.assertTrue(sweep.melee_distance_ok(170))
        self.assertFalse(sweep.melee_distance_ok(89.9))
        self.assertFalse(sweep.melee_distance_ok(170.1))

    def test_vanilla_only_spells_do_not_resolve_or_cast(self):
        row = ScenarioRow()
        row.resolve = Mock(side_effect=AssertionError("a skipped spell must not reach the game"))
        checks, failures = {}, []
        sweep.check_spells(row, dict(spells=[dict(id="skyrim.esm:000800", type=0, cast_target=False)]),
                           {"form": "0xFF001234"}, 0, Namespace(combat_timeout=45), checks, failures)
        row.resolve.assert_not_called()
        self.assertEqual(checks["spells"][0]["status"], "not-applicable")
    def test_concentration_uses_console_and_a_miss_is_the_natural_window(self):
        row = ScenarioRow()
        calls, consoles = [], []
        original = row.vm
        def vm(*args):
            calls.append(args)
            return original(*args)
        row.vm = vm
        row.console = lambda command: consoles.append(command) or []
        checks, failures = {}, []
        spell = dict(id="mod.esp:00112b", type=0, kind="SPEL", cast_target=True, cast_type=2, equip_type="Skyrim.esm:013F43")
        sweep.check_spells(row, dict(spells=[spell]), {"form": "0xFF001234"}, 0, Namespace(combat_timeout=45), checks, failures)
        self.assertEqual(failures, [])
        self.assertTrue(checks["spells"][0]["effect_applied"])
        self.assertIn("FF001234.cast 01000802 14 left", consoles)
        self.assertNotIn(("Spell", "RemoteCast"), [(call[0], call[1]) for call in calls])
        missed = ScenarioRow()
        def miss_vm(script, function, target=None, *args):
            if function == "HasMagicEffect":
                return False
            return ScenarioRow.vm(missed, script, function, target, *args)
        missed.vm = miss_vm
        checks, failures = {}, []
        sweep.check_spells(missed, dict(spells=[spell]), {"form": "0xFF001234"}, 0, Namespace(combat_timeout=45), checks, failures)
        self.assertEqual(failures, [])
        self.assertEqual(checks["spells"][0]["status"], "not-applicable")
        self.assertIn("natural window", checks["spells"][0]["reason"])
        self.assertEqual(checks["spells"][0]["evidence"], str(missed.out))
    def test_left_hand_spell_equips_to_the_left_hand_and_zero_magic_is_not_a_cast(self):
        self.assertEqual(sweep.equip_source(dict(type=0, kind="SPEL", equip_type="Skyrim.esm:013F43")), 0)
        self.assertEqual(sweep.equip_source(dict(type=0, kind="SPEL", equip_type="Skyrim.esm:013F44")), 1)
        row = ScenarioRow()
        checks, failures = {}, []
        sweep.check_spells(row, dict(spells=[dict(id="mod.esp:00112b", type=0, kind="SPEL", expect_cast=False)]),
                           {"form": "0xFF001234"}, 0, Namespace(combat_timeout=45), checks, failures)
        self.assertEqual(checks["spells"][0]["status"], "not-applicable")
        self.assertIn("magic at 0", checks["spells"][0]["reason"])
        self.assertEqual(failures, [])
        armed = ScenarioRow()
        calls = []
        original = armed.vm
        def vm(*args):
            calls.append(args)
            return original(*args)
        armed.vm = vm
        sweep.check_spells(armed, dict(spells=[dict(id="mod.esp:00112b", type=0, kind="SPEL", cast_target=True, cast_type=1, equip_type="Skyrim.esm:013F43")]),
                           {"form": "0xFF001234"}, 0, Namespace(combat_timeout=45), {}, [])
        equipped = [call for call in calls if call[1] == "EquipSpell"]
        self.assertEqual(equipped[0][4], 0)

    def test_conjure_cleanup_script_is_authored_dissolution(self):
        import monster_runtime_authoring as authoring
        table = {"mod.esp:000001": {"EFID": ["mod.esp:000002"]},
                 "mod.esp:000002": {"scripts": [{"name": "ROM_DA15_RandomEffect_Script", "properties": [
                     {"name": "ROM_SpellType", "value": "ConjureAb"}]}]}}
        self.assertEqual(authoring.conjure_reasons(["mod.esp:000001"], table), [
            "Effect script ROM_DA15_RandomEffect_Script deletes the conjure",
            "Effect property ROM_SpellType is ConjureAb"])

    def test_tier_two_records_only_cast_coverage(self):
        row = ScenarioRow()
        monster = dict(id="custom.esp:000800", static_failures=[], scripts=[],
                       spells=[dict(id="custom.esp:000801", type=0, cast_target=True, cast_wait_seconds=2.5)])
        result = sweep.check_cast_coverage(row, monster, {"form": "0xFF001234"}, 0,
                                          Namespace(load_timeout=1, combat_timeout=45))
        self.assertEqual(result["status"], "pass")
        self.assertIn("creature mechanics were not repeated", result["scope"])
        self.assertNotIn("corpse and settled ragdoll", result["checks"])
        self.assertNotIn("attack hit events", result["checks"])


class RuntimeDecisionTests(unittest.TestCase):
    def exercise(self, fault=None, static_failures=(), lifecycle=None, gate="full"):
        row = ScenarioRow(fault)
        scripts = [dict(script=dict(name="_Lull_MajerDeathScript_1"))] if fault == "papyrus" else []
        monster = dict(id="creatures.esp:000801", static_failures=list(static_failures), spells=[dict(id="creatures.esp:000802", type=0)],
                       inventory=[dict(item="skyrim.esm:00000f", count=1)], death_items=[], scripts=scripts, lifecycle=lifecycle or {})
        # Drive the bounded settling predicate twice with a monotonic clock. No wall-clock waiting.
        original_until = row.until
        def until(name, predicate, **kwargs):
            if name == "ragdoll did not settle":
                row.pose = lambda *args, **kw: [[0.0] * 12, [0.0] * 12]
                with patch.object(sweep.time, "monotonic", side_effect=[0.0, 0.0, 2.0, 2.0]):
                    predicate()
                    original_until(name, predicate, **kwargs)
            else:
                original_until(name, predicate, **kwargs)
        row.until = until
        return sweep.check_monster(row, monster, {"form": "0xFF001234"}, 0,
                                   Namespace(load_timeout=1, combat_timeout=1, death_timeout=1, gate=gate))

    def test_complete_observations_pass(self):
        self.assertEqual(self.exercise()["status"], "pass")
        self.assertEqual(self.exercise()["mechanical_status"], "pass")

    def test_authored_dissolution_asserts_death_without_inventing_corpse_or_loot(self):
        result = self.exercise("corpse", lifecycle=dict(may_dissolve=True, reasons=["NPC ACBS Summonable flag"]))
        self.assertEqual(result["status"], "pass")
        self.assertTrue(result["checks"]["corpse and settled ragdoll"]["evidence"]["authored_dissolution"])
        self.assertEqual(result["checks"]["corpse frame"]["status"], "not-applicable")
        self.assertEqual(result["checks"]["loot resolution and pickup"]["status"], "not-applicable")

    def test_authored_invulnerability_is_asserted_without_a_corpse(self):
        result = self.exercise("invulnerable")
        self.assertEqual(result["status"], "pass")
        self.assertTrue(result["checks"]["corpse and settled ragdoll"]["evidence"]["authored_invulnerability"])
        self.assertEqual(result["checks"]["corpse frame"]["status"], "not-applicable")
        self.assertEqual(result["checks"]["loot resolution and pickup"]["status"], "not-applicable")

    def test_creature_findings_do_not_become_harness_faults(self):
        result = self.exercise("animation")
        self.assertEqual(result["harness_status"], "pass")
        self.assertTrue(result["creature_findings"])
        self.assertEqual(result["harness_faults"], [])
        missed_hit = self.exercise("hit")
        self.assertEqual(missed_hit["status"], "pass")
        self.assertEqual(missed_hit["creature_findings"], [])
        self.assertEqual(missed_hit["checks"]["engagement observations"]["hit_events"], 0)

    def test_static_failure_does_not_stop_a_mechanically_passing_batch(self):
        result = self.exercise(static_failures=["Missing static asset"])
        self.assertEqual(result["status"], "fail")
        self.assertEqual(result["mechanical_status"], "pass")

    def test_failed_animation_corpse_or_pickup_never_pass(self):
        for fault in ("animation", "corpse", "pickup", "drop3d"):
            with self.subTest(fault=fault):
                result = self.exercise(fault)
                self.assertEqual(result["status"], "fail")
                self.assertTrue(result["failures"])
        for fault in ("hit", "cast"):
            with self.subTest(fault=fault):
                self.assertEqual(self.exercise(fault)["status"], "pass")
    def test_core_gate_keeps_detailed_checks_but_does_not_fail_on_them(self):
        for fault in ("animation", "corpse", "pickup", "drop3d"):
            with self.subTest(fault=fault):
                result = self.exercise(fault, gate="core")
                self.assertEqual(result["status"], "pass", result["failures"])
                self.assertEqual(result["harness_status"], "pass")
                self.assertTrue(result["informational"])
        for fault in ("hit", "cast"):
            with self.subTest(fault=fault):
                self.assertEqual(self.exercise(fault, gate="core")["status"], "pass")
        animation = self.exercise("animation", gate="core")
        self.assertEqual(animation["checks"]["active animation graph and changing bone transforms"]["status"], "fail")
        self.assertTrue(animation["informational"])
        corpse = self.exercise("corpse", gate="core")
        self.assertEqual(corpse["checks"]["corpse and settled ragdoll"]["status"], "fail")
        dissolved = self.exercise("corpse", lifecycle=dict(may_dissolve=True, reasons=["NPC ACBS Summonable flag"]), gate="core")
        self.assertEqual(dissolved["status"], "pass")
        self.assertEqual(dissolved["checks"]["corpse frame"]["status"], "not-applicable")

    def test_core_gate_fails_missing_3d_script_errors_and_not_static_assets(self):
        missing = self.exercise("no3d", gate="core")
        self.assertEqual(missing["status"], "fail")
        self.assertTrue(any("actor 3D loaded" in reason for reason in missing["failures"]))
        scripted = self.exercise("papyrus", gate="core")
        self.assertEqual(scripted["status"], "fail")
        self.assertTrue(any(reason.endswith("Papyrus errors attributed to this actor") for reason in scripted["creature_findings"]))
        static = self.exercise(static_failures=["Missing static asset"], gate="core")
        self.assertEqual(static["status"], "pass")
        self.assertIn("Missing static asset", static["informational"])
        self.assertEqual(self.exercise("no3d", gate="full")["status"], "fail")

    def test_visual_gate_fails_only_missing_body_or_purple_in_core(self):
        frame = "alive.png"
        judged = dict(frames=[dict(creature="wolf", frame=frame)],
                      failures=[dict(frame=frame, question="bind_pose", expected=False, probability=0.99)],
                      review=[], visual_verdicts={"wolf": "fail"})
        self.assertEqual(sweep.visual_status(judged, "wolf", "full"), "fail")
        self.assertEqual(sweep.visual_status(judged, "wolf", "core"), "pass")
        judged["failures"].append(dict(frame=frame, question="textured", expected=True, probability=0.0))
        self.assertEqual(sweep.visual_status(judged, "wolf", "core"), "fail")
        judged["failures"] = [dict(frame=frame, question="creature_visible", expected=True, probability=0.0)]
        self.assertEqual(sweep.visual_status(judged, "wolf", "core"), "fail")


class FixtureTests(unittest.TestCase):
    @patch.object(monster_stage.Stage, "from_fixture")
    def test_fixture_save_restores_engine_save_restriction_on_success_and_failure(self, stage_factory):
        for fails in (False, True):
            with self.subTest(fails=fails), tempfile.TemporaryDirectory() as directory:
                out = Path(directory)
                (out / "observer").mkdir()
                (out / "observer/build.json").write_text("{}")
                log = out / "Papyrus.log"
                log.touch()
                row = Mock()
                row.cursors = [Namespace(path=log)]
                row.refs.return_value = []
                row.items.return_value = []
                row.ref.return_value = {"position": [0, 0, 0]}
                row.vm.side_effect = [True, None, None]
                def invoke(tool, args, label):
                    if args["action"] == "list":
                        return {"saves": [{"name": args["filter"], "mtimeUnix": sweep.time.time()}]}
                    return {}
                row.invoke.side_effect = invoke
                def until(label, predicate, **kwargs):
                    if label == "clean save written":
                        if fails:
                            raise TimeoutError(label)
                        self.assertTrue(predicate())
                row.until.side_effect = until
                args = Namespace(out=out, lane="flat", base_save="ES228_Base")
                if fails:
                    with self.assertRaises(TimeoutError):
                        sweep.make_fixture(row, {"fingerprint": "fixture"}, args)
                    self.assertFalse((out / "fixture.json").exists())
                else:
                    sweep.make_fixture(row, {"fingerprint": "fixture"}, args)
                    self.assertTrue((out / "fixture.json").is_file())
                self.assertEqual(row.vm.call_args_list, [
                    call("ESDeathNative", "IsSavingBlocked"),
                    call("ESDeathNative", "SetSavingBlocked", None, False),
                    call("ESDeathNative", "SetSavingBlocked", None, True),
                ])


class ObserverTests(unittest.TestCase):
    def test_actor_aliases_can_be_empty_when_quest_starts(self):
        quest = next(Record(raw) for tag, raw, _, _ in walk(build.fixture_plugin()) if tag == b"QUST")
        aliases = {}
        current = None
        for tag, value in quest.subs:
            if tag == b"ALST":
                current = struct.unpack("<I", value)[0]
                aliases[current] = {}
            elif current is not None and tag in (b"FNAM", b"ALFR"):
                aliases[current][tag] = struct.unpack("<I", value)[0]
        self.assertEqual(set(aliases), set(range(7)))
        self.assertEqual(aliases[0][b"ALFR"], 0x14)
        for alias_id in range(1, 7):
            self.assertTrue(aliases[alias_id][b"FNAM"] & 2, f"Actor alias {alias_id} must be Optional until Bind fills it")
            self.assertNotIn(b"ALFR", aliases[alias_id])


class DeploymentTests(unittest.TestCase):
    def test_observer_is_installed_only_in_flat_and_restored_byte_for_byte(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target, out = root / "lane", root / "out"
            (target / "Profile").mkdir(parents=True)
            (target / "lane.toml").write_text('kind = "flat"\n')
            (target / "Game/Data").mkdir(parents=True)
            original = b"# original\r\n*Skyrim.esm\r\n"
            for name in ("plugins.txt", "loadorder.txt"):
                (target / "Profile" / name).write_bytes(original)
            (out / "observer/Data/Scripts").mkdir(parents=True)
            (out / "observer/Data" / build.NAME).write_bytes(b"quest")
            (out / "observer/Data/Scripts/ESMonsterSweep.pex").write_bytes(b"script")
            with patch.object(sweep.lane, "instance_processes", return_value=[]):
                sweep.install_observer(target, out)
                self.assertIn(build.NAME, (target / "Profile/plugins.txt").read_text())
                sweep.restore_observer(target, out)
                sweep.restore_observer(target, out)
            self.assertEqual((target / "Profile/plugins.txt").read_bytes(), original)
            self.assertFalse((target / "Game/Data" / build.NAME).exists())
            self.assertFalse((out / "deployment.json").exists())

    def test_restoration_preserves_external_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target, out = root / "lane", root / "out"
            target.mkdir(); out.mkdir()
            changed = target / "plugins.txt"
            changed.write_text("external edit")
            inv.save(out / "deployment.json", dict(target=str(target), files=[dict(destination=str(changed), before=None, after="different")]))
            with patch.object(sweep.lane, "instance_processes", return_value=[]):
                with self.assertRaises(RuntimeError):
                    sweep.restore_observer(target, out)
            self.assertEqual(changed.read_text(), "external edit")

class InputValidationTests(unittest.TestCase):
    def test_release_pins_require_explicit_acceptance_for_changed_plugins(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory)
            target = out / "flat"
            data_path = target / "Game/Data"
            (data_path / "SKSE/Plugins").mkdir(parents=True)
            (data_path / "SKSE/Plugins/CrashLogger.dll").touch()
            (out / "observer").mkdir()
            inv.save(out / "observer/build.json", {"hashes": {}})
            creature = data_path / "Creatures.esp"
            terrain = data_path / "Terrain.esp"
            creature.write_bytes(b"creature baseline")
            terrain.write_bytes(b"accepted terrain")
            baseline = sweep.sha(creature)
            data = dict(plugins=[
                dict(path="Creatures.esp", sha256=baseline),
                dict(path="Terrain.esp", sha256="old terrain"),
            ], monsters=[dict(id="creatures.esp:000801", provider_plugin="Creatures.esp")])
            pins = dict(plugins={"terrain.esp": dict(sha256=sweep.sha(terrain))}, additional_sources=[])
            pins_path = out / "release-pins.json"
            inv.save(pins_path, pins)
            args = Namespace(out=out)
            with patch.object(sweep.inventory.scripts, "release", side_effect=AssertionError("Live MO2 must not be read")):
                sweep.validate_inputs(data, args, target)
                creature.write_bytes(b"unaccepted candidate")
                with self.assertRaisesRegex(RuntimeError, "Flat plugin differs"):
                    sweep.validate_inputs(data, args, target)
                pins["plugins"]["creatures.esp"] = dict(sha256=sweep.sha(creature))
                inv.save(pins_path, pins)
                sweep.validate_inputs(data, args, target)


class SchedulingTests(unittest.TestCase):
    def test_normal_waiter_stops_after_reload_and_releases_only_this_claim(self):
        from contextlib import ExitStack
        with tempfile.TemporaryDirectory() as directory, ExitStack() as stack:
            out = Path(directory)
            data = dict(fingerprint="pinned", monsters=[dict(id=str(n)) for n in range(8)])
            inv.save(out / "inventory.json", data)
            args = Namespace(out=out, lane="flat", batch_size=4, reset_fixture=False, who="SweepOnly",
                             wait_idle=False, idle_poll=1, max_batches=0)
            events = []
            class Row:
                def __init__(self, output, target, port):
                    self.out = output
                    output.mkdir(parents=True)
                    self.logs, self.started = out, 0
                    self.assertions, self.samples, self.cursors = [], [], []
                def poll_logs(self):
                    pass
                def game_running(self):
                    return True
            def attempt(row, task, *rest):
                self.assertEqual(load_progress()["inflight"]["task"]["members"], task["members"])
                events.append("reload")
                return {key: dict(status="pass") for key in task["members"]}
            def load_progress():
                return json.loads((out / "progress.json").read_text())
            def yield_check(*args):
                events.append("boundary")
                return ["Normal"] if "reload" in events else []
            stack.enter_context(patch.object(sweep, "require_controls"))
            patches = [
                patch.object(sweep, "validate_inputs"), patch.object(sweep, "SweepRow", Row),
                patch.object(sweep, "make_fixture", return_value={}), patch.object(sweep, "run_attempt", side_effect=attempt),
                patch.object(sweep, "install_observer"), patch.object(sweep, "restore_observer"),
                patch.object(sweep, "crash_files", return_value=[]), patch.object(sweep, "render_report"),
                patch.object(sweep.lane, "claim", return_value=(True, "held")),
                patch.object(sweep.lane, "should_yield", side_effect=yield_check, create=True),
                patch.object(sweep.lane, "require_claim"), patch.object(sweep.lane, "release"),
                patch.object(sweep.lane, "devbench_port", return_value=8921),
                patch.object(sweep.lane, "instance_processes", return_value=[]), patch.object(sweep.rows, "lane"),
                patch.object(sweep, "require_crash_logger"),
                patch.object(sweep.lane, "launch_flat"), patch.object(sweep.lane, "record"), patch.object(sweep.lane, "set_status"),
            ]
            entered = [stack.enter_context(item) for item in patches]
            entered[16].side_effect = lambda *a, **kw: events.append("close")
            entered[5].side_effect = lambda *a, **kw: events.append("restore")
            entered[11].side_effect = lambda *a, **kw: events.append("release")
            sweep.run(args)
            state = load_progress()
            self.assertEqual(len(state["results"]), 4)
            self.assertEqual(state["pending"][0]["members"], ["4", "5", "6", "7"])
            self.assertIsNone(state["inflight"])
            self.assertEqual(events, ["boundary", "boundary", "reload", "boundary", "close", "restore", "release"])
            claim, release, launcher = entered[8], entered[11], entered[14]
            self.assertEqual(claim.call_args.kwargs["priority"], "idle")
            self.assertEqual(claim.call_args.kwargs["owner_pid"], sweep.os.getpid())
            release.assert_called_once_with(sweep.ROOT / "lanes/flat", "SweepOnly")
            self.assertIn("--fast-load", launcher.call_args_list[0].args)
            entered[16].assert_called_once_with(sweep.ROOT / "lanes/flat", close=True)


class CleanupAndLoggerTests(unittest.TestCase):
    def test_reload_removes_actor_summon_drop_and_player_loot(self):
        events = []
        row = Namespace(spawned=[{"form": "0xff000001"}],
            load_save=lambda *a, **kw: events.append("reload"),
            until=lambda name, predicate, **kw: self.assertTrue(predicate()),
            ready=lambda: True, target=Path("flat"),
            refs=lambda: [{"formId": "0x00000014"}],
            items=lambda ref: [{"formId": "0x0000000f", "count": 1}],
            check=lambda name, actual, expected: self.assertEqual(actual, expected))
        fixture = dict(save="Clean", references=["0x00000014"], inventory={"0x0000000f": 1})
        sweep.SweepRow.batch_reset(row, fixture, ["0x00000014", "0xff000001", "0xff000002", "0xff000003"])
        self.assertEqual(events, ["reload"])
        self.assertEqual(row.spawned, [])

    def test_surviving_reference_fails_cleanup(self):
        row = Namespace(spawned=[], load_save=lambda *a, **kw: None,
            until=lambda name, predicate, **kw: None, ready=lambda: True, target=Path("flat"),
            refs=lambda: [{"formId": "0x00000014"}, {"formId": "0xff000001"}],
            check=lambda name, actual, expected: self.assertEqual(actual, expected))
        with self.assertRaises(AssertionError):
            sweep.SweepRow.batch_reset(row, dict(save="Clean", references=["0x00000014"]),
                                       ["0xff000001"])

    def test_logger_requires_the_owned_session_and_successful_load_line(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "skse64.log2"
            with patch.object(sweep, "skse_log", return_value=None) as session:
                with self.assertRaises(RuntimeError):
                    sweep.require_crash_logger(root, 123.0, root)
                session.assert_called_once_with(root / "Game", 123.0)
                session.return_value = path
                path.write_text("checking plugin CrashLogger.dll")
                with self.assertRaises(RuntimeError):
                    sweep.require_crash_logger(root, 123.0, root)
                path.write_text("plugin CrashLogger.dll (00000001 CrashLogger 011B0000) loaded correctly (handle 1)")
                sweep.require_crash_logger(root, 123.0, root)
            self.assertEqual(sweep.load(root / "crash-logger-session.json")["log"], str(path))


    @patch.object(monster_stage.Stage, "from_fixture")
    def test_fixture_names_are_separate_and_changed_observer_is_not_reused(self, stage_factory):
        with tempfile.TemporaryDirectory() as directory:
            fixtures, arguments, rows_ = [], [], []
            for suffix in ("one", "two"):
                out = Path(directory) / suffix
                (out / "observer").mkdir(parents=True)
                (out / "observer/build.json").write_text("{}")
                papyrus = out / "Papyrus.0.log"
                papyrus.write_text("")
                saved = {}
                def invoke(tool, args, label, saved=saved):
                    if args["action"] == "save":
                        saved["name"] = args["name"]
                        return {}
                    return {"saves": [{"name": saved["name"], "mtimeUnix": sweep.time.time()}]}
                row = Namespace(target=Path("flat"), cursors=[Namespace(path=papyrus)],
                    load_save=lambda *a, **kw: None, console=lambda *a: None, ready=lambda: True,
                    until=lambda name, predicate, **kw: self.assertTrue(predicate()),
                    observer_ready=lambda: None, refs=lambda: [{"formId": "0x00000014", "formType": "Actor"}],
                    check=lambda name, actual, expected: self.assertEqual(actual, expected),
                    vm=lambda *a: False,
                    invoke=invoke, ref=lambda ref: {"position": [0, 0, 0]}, items=lambda ref: [])
                args = Namespace(out=out, lane="flat", base_save="Base")
                fixtures.append(sweep.make_fixture(row, {"fingerprint": "pinned"}, args))
                arguments.append(args)
                rows_.append(row)
            self.assertNotEqual(fixtures[0]["save"], fixtures[1]["save"])
            self.assertTrue(all(fixture["save"].startswith("ESMonsterSweepClean_") for fixture in fixtures))
            (arguments[0].out / "observer/build.json").write_text('{"version": 2}')
            with self.assertRaises(RuntimeError):
                sweep.make_fixture(rows_[0], {"fingerprint": "pinned"}, arguments[0])


class FrameBrightnessTests(unittest.TestCase):
    def test_capture_closes_blocking_menus_and_waits_for_confirmation(self):
        row = object.__new__(sweep.SweepRow)
        names = ["Book Menu", "MessageBoxMenu", "Lockpicking Menu", "ContainerMenu", "BarterMenu"]
        row.menus = Mock(side_effect=[names + ["HUD Menu"], ["Book Menu"], ["HUD Menu"]])
        row.invoke = Mock(return_value=dict(cancelIndex=1))
        row.until = lambda *args, **kwargs: ScenarioRow.until(row, *args, **kwargs)
        with patch.object(sweep.rows.Row, "capture", return_value=Path("frame.png")) as capture:
            self.assertEqual(row.capture("alive"), Path("frame.png"))
        capture.assert_called_once_with("alive")
        self.assertEqual(row.menus.call_count, 3)
        self.assertEqual([c.args[1] for c in row.invoke.call_args_list],
                         [dict(action="close", name="Book Menu"), dict(action="describe"),
                          dict(action="accept", index=1), dict(action="close", name="Lockpicking Menu"),
                          dict(action="close", name="ContainerMenu"), dict(action="close", name="BarterMenu")])

    def test_capture_never_records_a_frame_while_a_blocking_menu_remains(self):
        row = object.__new__(sweep.SweepRow)
        row.menus = Mock(return_value=["Book Menu"])
        row.invoke = Mock()
        row.until = lambda *args, **kwargs: ScenarioRow.until(row, *args, **kwargs)
        with patch.object(sweep.rows.Row, "capture") as capture:
            with self.assertRaisesRegex(sweep.rows.RowTimeout, "capture menus did not close"):
                row.capture("alive")
        capture.assert_not_called()

    def test_capture_message_box_without_cancel_uses_the_default_button(self):
        for cancel in (None, -1):
            with self.subTest(cancel=cancel):
                row = object.__new__(sweep.SweepRow)
                row.menus = Mock(side_effect=[["MessageBoxMenu"], []])
                row.invoke = Mock(return_value=dict(cancelIndex=cancel))
                row.until = lambda *args, **kwargs: ScenarioRow.until(row, *args, **kwargs)
                with patch.object(sweep.rows.Row, "capture"):
                    row.capture("alive")
                self.assertEqual(row.invoke.call_args.args[1], dict(action="accept", index=0))

    def test_dark_capture_retries_once_and_never_passes_as_evidence(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as directory:
            black, lit = Path(directory) / "black.png", Path(directory) / "lit.png"
            Image.new("RGB", (8, 8), "black").save(black)
            Image.new("RGB", (8, 8), "white").save(lit)
            row = Mock(samples=[])
            stage = monster_stage.Stage(row, [0, 0, 0])
            with patch.object(monster_stage.time, "sleep"):
                self.assertEqual(stage.capture(Mock(side_effect=[black, lit]), "frame"), lit)
                with self.assertRaisesRegex(RuntimeError, "remained dark"):
                    stage.capture(Mock(return_value=black), "frame")
            self.assertEqual(len(row.samples), 4)




class StageTests(unittest.TestCase):
    def test_dropped_model_reader_imports_from_direct_script_paths(self):
        source = Path(__file__).resolve().parent
        with tempfile.TemporaryDirectory() as cwd:
            result = subprocess.run([sys.executable, "-I", "-c",
                f"import sys; sys.path.insert(0, {str(source)!r}); import monster_model_bounds"],
                cwd=cwd, capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
    def test_zero_bound_armor_uses_its_gendered_ground_model(self):
        import monster_model_bounds
        import numpy as np
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            model = root / "Game/Data/meshes/shield.nif"
            model.parent.mkdir(parents=True)
            model.write_bytes(b"unit-test geometry reader input")
            row = Mock(target=root)
            def papyrus(script, function, args, target):
                return {"GetBaseObject": {"formId": "0xBC0021B5"}, "GetType": 26,
                        "GetModelPath": "shield.nif", "GetScale": 1.0}[function]
            row.papyrus.side_effect = papyrus
            with patch.object(monster_model_bounds, "Geometry") as geometry:
                geometry.return_value.load.return_value = {"bounds": np.array([[-30, -5, -40], [30, 5, 40]])}
                dimensions, info = monster_model_bounds.model_bounds(row, {"form": "0xFF001234"})
            row.papyrus.assert_any_call("Armor", "GetModelPath", (False,), {"form": "0xBC0021B5"})
            self.assertEqual(dimensions, dict(Width=60, Length=10, Height=80))
            self.assertEqual(info["source"], "base-nif")

    def test_corpse_visual_preserves_the_settled_reference(self):
        target = {"form": "0xFF001234"}
        row = Mock(spawned=[])
        next_light = iter(("0xFF001235", "0xFF001236"))
        def papyrus(script, function, args, reference):
            if function == "IsDead":
                return True
            if function == "PlaceAtMe":
                return {"formId": next(next_light)}
            if function in ("GetHeight", "GetWidth", "GetLength"):
                return {"GetHeight": 80, "GetWidth": 100, "GetLength": 50}[function]
            if function.startswith("GetPosition"):
                return [0, 350, 0]["XYZ".index(function[-1])]
        row.papyrus.side_effect = papyrus
        stage = monster_stage.Stage(row, [0, 0, 0])
        stage.view = Mock(return_value={"camZ": 120})
        with patch.object(monster_stage.time, "sleep"):
            with stage.visual(target, actor=True) as placement:
                self.assertTrue(placement["preserved"])
                self.assertEqual(placement["actual"], [0, 350, 0])
        mutations = {"MoveTo", "SetPosition", "SetAngle", "SetDontMove", "EnableAI"}
        self.assertFalse(any(args[1] in mutations and args[3] == target for args, _ in row.papyrus.call_args_list))


    def test_subject_distance_uses_bounds_and_actual_placement(self):
        row = Mock()
        positions = {"0x14": [0, 0, 0]}
        target = {"form": "0xFF000123"}
        def papyrus(script, function, args, reference):
            if function == "SetPosition":
                positions[reference["form"]] = list(args)
            if function in ("GetHeight", "GetWidth", "GetLength"):
                return {"GetHeight": 80, "GetWidth": 100, "GetLength": 50}[function]
            if function.startswith("GetPosition"):
                return positions[reference["form"]]["XYZ".index(function[-1])]
        row.papyrus.side_effect = papyrus
        row.invoke.return_value = dict(pov="first", freeCam=False, camZ=64)
        with patch.object(monster_stage.time, "sleep"):
            placement = monster_stage.Stage(row, [0, 0, 0]).place(target, actor=True)
        self.assertGreater(placement["distance"], 150)
        self.assertEqual(placement["expected"], placement["actual"])
        self.assertEqual(positions["0x14"], [0, 0, 0])

    def test_actor_stage_freezes_before_the_move_and_accepts_a_stable_snap(self):
        row = Mock()
        target = {"form": "0xFF000123"}
        stored = {"0x14": [0, 0, 0], target["form"]: [0, 0, 0]}
        reads = {"count": 0}
        def papyrus(script, function, args, reference):
            if function in ("GetHeight", "GetWidth", "GetLength"):
                return {"GetHeight": 80, "GetWidth": 100, "GetLength": 50}[function]
            if function == "SetPosition" and reference == target:
                stored[reference["form"]] = list(args)
            if function.startswith("GetPosition"):
                if reference == target:
                    return [12.0, 200.0, 0.0]["XYZ".index(function[-1])]
                return stored[reference["form"]]["XYZ".index(function[-1])]
        row.papyrus.side_effect = papyrus
        row.invoke.return_value = dict(pov="first", freeCam=False, camZ=64)
        with patch.object(monster_stage.time, "sleep"):
            placement = monster_stage.Stage(row, [0, 0, 0]).place(target, actor=True)
        calls = [(args[0], args[1], args[3]) for args, _ in row.papyrus.call_args_list]
        freeze = next(index for index, call in enumerate(calls) if call[:2] == ("Actor", "EnableAI"))
        moved = next(index for index, call in enumerate(calls) if call[1] == "SetPosition" and call[2] == target)
        self.assertLess(freeze, moved)
        self.assertEqual(placement["actual"][:2], [12.0, 200.0])
        enabled = [args[2] for args, _ in row.papyrus.call_args_list if args[1] == "EnableAI" and args[3] == target]
        self.assertEqual(enabled[-1], (True,))
        walking = Mock()
        walking.papyrus.side_effect = papyrus
        walking.invoke.return_value = dict(pov="first", freeCam=False, camZ=64)
        reads["count"] = 0
        def drifting(script, function, args, reference):
            if function.startswith("GetPosition") and reference == target:
                reads["count"] += 1
                return [reads["count"] * 20.0, 0.0, 0.0]["XYZ".index(function[-1])]
            return papyrus(script, function, args, reference)
        walking.papyrus.side_effect = drifting
        with patch.object(monster_stage.time, "sleep"):
            with self.assertRaises(monster_stage.HarnessFault):
                monster_stage.Stage(walking, [0, 0, 0]).place(target, actor=True)

    def test_player_reset_accepts_a_stable_snap_and_rejects_a_missed_return(self):
        def stage(reads):
            row = Mock()
            row.invoke.return_value = dict(pov="first", freeCam=False, camZ=64)
            cursor = {"n": 0}
            def papyrus(script, function, args, reference):
                if function.startswith("GetPosition"):
                    point = reads[min(cursor["n"] // 3, len(reads) - 1)]
                    cursor["n"] += 1
                    return point["XYZ".index(function[-1])]
            row.papyrus.side_effect = papyrus
            return monster_stage.Stage(row, [0, 0, 0])
        with patch.object(monster_stage.time, "sleep"):
            stage([[21.0, 0.0, 0.0]]).view()
            with self.assertRaises(monster_stage.HarnessFault):
                stage([[200.0, 0.0, 0.0]]).view()

    def test_zero_record_bounds_use_base_nif_dimensions(self):
        row, positions = Mock(), {"0x14": [0, 0, 0]}
        target = {"form": "0xFF000123"}
        def papyrus(script, function, args, reference):
            if function == "SetPosition":
                positions[reference["form"]] = list(args)
            if function in ("GetHeight", "GetWidth", "GetLength"):
                return 0
            if function.startswith("GetPosition"):
                return positions[reference["form"]]["XYZ".index(function[-1])]
        row.papyrus.side_effect = papyrus
        stage = monster_stage.Stage(row, [0, 0, 0])
        stage.view = Mock(return_value={"camZ": 64})
        bounds = dict(Height=80, Width=60, Length=10)
        info = dict(source="base-nif", min=[-30, -5, -40], max=[30, 5, 40], scale=1)
        with patch.object(monster_stage.time, "sleep"), patch("monster_model_bounds.model_bounds", return_value=(bounds, info)):
            placement = stage.place(target, visual=True, pose={"distance": 250, "pitchDeg": 30})
        self.assertEqual(placement["actual"], [0, 250, 40])
        self.assertEqual(placement["bounds_source"], "base-nif")
        self.assertEqual(placement["bounds"], bounds)

    def test_dropped_motion_type_is_restored_when_placement_fails(self):
        row = Mock()
        row.papyrus.return_value = 1
        stage = monster_stage.Stage(row, [0, 0, 0])
        stage.place = Mock(side_effect=RuntimeError("placement failed"))
        stage.view = Mock()
        target = {"form": "0xFF000123"}
        with self.assertRaisesRegex(RuntimeError, "placement failed"):
            with stage.visual(target):
                self.fail("a failed placement cannot yield a frame")
        row.papyrus.assert_has_calls([
            unittest.mock.call("PO3_SKSEFunctions", "GetMotionType", (target,), None),
            unittest.mock.call("ObjectReference", "SetMotionType", (4, True), target),
            unittest.mock.call("ObjectReference", "SetMotionType", (1, True), target),
        ])

    def test_hud_visibility_is_restored_after_capture_failure(self):
        row = Mock()
        visible = True
        def gfx(op, path, menu, **kwargs):
            nonlocal visible
            if op == "set":
                visible = kwargs["value"]
            return visible
        row.gfx.side_effect = gfx
        stage = monster_stage.Stage(row, [0, 0, 0])
        with self.assertRaises(ValueError):
            with stage.hidden_hud():
                self.assertFalse(visible)
                raise ValueError("capture failed")
        self.assertTrue(visible)


class AssetRowTests(unittest.TestCase):
    def test_nonplayable_shields_use_ground_model_without_inventory_preview(self):
        row = Mock(spawned=[], observations={})
        row.form.return_value = {"form": "0x01000800"}
        def call_(script, function, target, *args):
            if function == "GetItemCount":
                return 1
            if function == "DropObject":
                return {"formId": "0xFF000123"}
            if function == "IsRecordFlagSet":
                self.assertEqual(args, (row.form.return_value, 4))
                return True
        row.call.side_effect = call_
        with patch.object(runtime_rows, "try_3d", return_value=True), patch.object(runtime_rows, "visual", return_value={"classification": "no visible problem"}), patch.object(runtime_rows, "inventory_frame") as preview:
            result = runtime_rows.shield(row)
        preview.assert_not_called()
        for shield in result["observations"]["shields"].values():
            self.assertTrue(shield["nonplayable"])
            self.assertEqual(shield["inventory"]["status"], "not-applicable")


class VisualJudgeTests(unittest.IsolatedAsyncioTestCase):
    async def test_calibration_requires_inspected_positive_and_negative_frames(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / "control-example"
            out.mkdir()
            frames = [dict(creature="wolf", name="wolf", check=check, frame=check + ".png")
                      for check in ("alive", "negative-hidden", "negative-empty")]
            inv.save(out / "frames.json", frames)
            class Batch:
                async def drain_iter(self):
                    yield "0", None
                def results(self):
                    return {"0": dict(creature_visible={"bool": 0.99}, textured={"bool": 0.99},
                        bind_pose={"bool": 0.01}, missing_parts={"bool": 0.01}, whole_body={"bool": 0.99}),
                        "1": dict(creature_visible={"bool": 0.01}), "2": dict(creature_visible={"bool": 0.01})}
                def failed(self):
                    return {}
                def status(self):
                    return dict(model="test-only")
            hands = {frame["frame"]: {"creature_visible": frame["check"] == "alive"} for frame in frames}
            with patch.object(monster_judge, "judge_batch", return_value=Batch(), create=True):
                missing = await monster_judge.judge_frames(out, hand_checks={"alive.png": {"creature_visible": True}})
                complete = await monster_judge.judge_frames(out, hand_checks=hands)
                hands["negative-hidden.png"]["creature_visible"] = True
                disagrees = await monster_judge.judge_frames(out, hand_checks=hands)
            self.assertFalse(missing["calibrated"])
            self.assertTrue(complete["calibrated"])
            self.assertFalse(disagrees["calibrated"])

    async def test_one_image_batch_records_uncertain_answers_for_review(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / "control-example"
            out.mkdir()
            frames = [dict(creature=key, name=key, check="alive", frame=key + ".png") for key in ("wolf", "skeever")]
            inv.save(out / "frames.json", frames)
            class Batch:
                async def drain_iter(self):
                    for index in range(2):
                        yield str(index), None
                def results(self):
                    return {str(index): dict(creature_visible={"bool": 0.99}, textured={"bool": 0.99},
                        bind_pose={"bool": 0.01}, missing_parts={"bool": 0.5 if index else 0.01}, whole_body={"bool": 0.99}) for index in range(2)}
                def failed(self):
                    return {}
                def status(self):
                    return dict(model="test-only")
            with patch.object(monster_judge, "judge_batch", return_value=Batch(), create=True) as batch:
                result = await monster_judge.judge_frames(out, hand_checks={"wolf.png": {"creature_visible": True}})
            self.assertEqual(batch.call_count, 1)
            self.assertEqual(batch.call_args.kwargs["images"], {"0": ["wolf.png"], "1": ["skeever.png"]})
            self.assertEqual(result["status"], "review")
            self.assertFalse(result["calibrated"])
            self.assertEqual(result["review"][0]["frame"], "skeever.png")
            self.assertEqual(result["visual_verdicts"], {"wolf": "pass", "skeever": "review"})
            self.assertEqual(result["model"], "test-only")
            self.assertTrue(result["hand_check_agreement"][0]["agrees"])


class RuntimeRepairTests(unittest.TestCase):
    def test_relocating_before_player_reset_avoids_contact_and_preserves_actor_foot_height(self):
        for nif_fallback in (False, True):
            with self.subTest(nif_fallback=nif_fallback):
                target = {"form": "0xFF001234"}
                positions = {"0x14": [0, 0, 0], target["form"]: [0, 0, 0]}
                relocated = False
                row = Mock()
                def papyrus(script, function, args, ref):
                    nonlocal relocated
                    if function == "SetPosition":
                        positions[ref["form"]] = list(args)
                        relocated = relocated or ref == target
                    if function in ("GetHeight", "GetWidth", "GetLength"):
                        return 0 if nif_fallback else 80
                    if function.startswith("GetPosition"):
                        axis = "XYZ".index(function[-1])
                        return 90 if ref == monster_stage.PLAYER and not relocated and axis == 0 else positions[ref["form"]][axis]
                row.papyrus.side_effect = papyrus
                row.invoke.return_value = dict(pov="first", freeCam=False, camZ=64)
                geometry = (dict(Height=80, Width=80, Length=80),
                            dict(source="base-nif", min=[-40, -40, -40], max=[40, 40, 40], scale=1))
                with patch.object(monster_stage.time, "sleep"), patch("monster_model_bounds.model_bounds", return_value=geometry):
                    placed = monster_stage.Stage(row, [0, 0, 0]).place(target, actor=True)
                self.assertEqual(placed["actual"][2], 0)
                self.assertEqual(positions["0x14"], [0, 0, 0])

    def test_native_wrapped_pitch_preserves_the_fixed_player_and_moves_only_the_camera(self):
        import math
        row = Mock()
        reads = iter((dict(pov="first", freeCam=False, camX=0, camY=0, camZ=64),
                      dict(pov="first", freeCam=True, camPitch=math.tau - 0.033991383842951924)))
        row.invoke.side_effect = lambda tool, args, label: next(reads) if args["action"] == "get" else {}
        row.papyrus.side_effect = lambda script, function, args, ref: 0 if function.startswith("GetPosition") else None
        stage = monster_stage.Stage(row, [0, 0, 0])
        stage.pitch = math.degrees(-0.033991383842951924)
        stage.view_position = [0, -1000, 0]
        with patch.object(monster_stage.time, "sleep"):
            stage.view(free=True)
        row.papyrus.assert_any_call("ObjectReference", "SetPosition", (0.0, 0.0, 0.0), monster_stage.PLAYER)
        drive = next(args[1] for args, _ in row.invoke.call_args_list if args[1]["action"] == "drive")
        self.assertEqual(drive["y"], -1000)

    def test_actor_fallback_unions_its_base_body_nifs(self):
        import monster_model_bounds
        target = {"form": "0xFF001234"}
        row = Mock(subject_models={target["form"]: ["a.nif", "b.nif"]})
        row.papyrus.side_effect = lambda script, function, args, ref: {
            "GetBaseObject": {"formId": "0x01000801"}, "GetType": 43, "GetScale": 2.0}[function]
        boxes = [dict(source="base-nif", min=[-1, -2, 0], max=[2, 3, 10]),
                 dict(source="base-nif", min=[-3, -1, -1], max=[4, 5, 20])]
        with patch.object(monster_model_bounds, "model_geometry", side_effect=boxes):
            bounds, evidence = monster_model_bounds.model_bounds(row, target)
        self.assertEqual(bounds, dict(Width=14, Length=14, Height=42))
        self.assertEqual(evidence["min"], [-3, -2, -1])

    def test_failure_partition_keeps_every_script_and_creature_finding(self):
        result = dict(failures=["camera: camera mismatch", "attack: no hit", "115 Papyrus errors attributed to this actor"],
            checks={"camera": dict(status="fail", reason="camera mismatch", fault_kind="harness"),
                    "attack": dict(status="fail", reason="no hit", fault_kind="creature")})
        sweep.classify_result(result, dict(static_failures=[]))
        self.assertEqual(result["harness_faults"], ["camera: camera mismatch"])
        self.assertEqual(result["creature_findings"], ["attack: no hit", "115 Papyrus errors attributed to this actor"])
        self.assertEqual(len(result["failures"]), len(result["harness_faults"]) + len(result["creature_findings"]))

    def test_offline_review_profiles_have_a_separate_live_queue_and_do_not_recast_spells(self):
        import monster_cases
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory)
            (out / "body-audit").mkdir()
            report = dict(cases=[dict(profile_id="body-profile", representative="creatures.esp:000801", members=["creatures.esp:000801"])])
            inv.save(out / "body-audit/live-cases.json", report)
            data = dict(fingerprint="inventory", monsters=[dict(id="creatures.esp:000801", spells=[dict(id="spell.esp:000801")])])
            plan = dict(source_fingerprint="inventory", fingerprint="primary")
            selected = monster_cases.select(data, plan, 3, out=out)
            self.assertTrue(selected["monsters"][0]["body_review_only"])
            self.assertFalse(selected["monsters"][0]["coverage_only"])
            self.assertFalse(selected["monsters"][0]["spells"][0]["cast_target"])
            self.assertNotEqual(selected["phase_input_fingerprint"], plan["fingerprint"])


if __name__ == "__main__":
    unittest.main()
