"""Offline tests. These do not certify any Skyrim monster or run a game."""
from __future__ import annotations

from argparse import Namespace
import json
from pathlib import Path
import struct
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

    def test_external_actor_and_load_errors_are_not_actor_owned_script_failures(self):
        monster = dict(id="creatures.esp:000801", scripts=[dict(script=dict(name="WolfScript"))])
        lines = ["[12/4] Error: bad graph", "stack:", "  [Active effect on (FF001234)].UDBattleReady.Go()",
                 "[12/4] Error: load bind", "  UnrelatedScript (01000801)",
                 "[12/4] Error: own script", "  [WolfScript (FF001234)].Go()"]
        result = sweep.papyrus_errors(lines, monster, "0xFF001234")
        self.assertEqual(result["count"], 1)
        self.assertEqual(len(result["external_actor_errors"]), 1)
        self.assertEqual(len(result["unattributed"]), 1)

    def test_control_gate_rejects_failed_missing_and_uncalibrated_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory)
            with patch.object(sweep, "control_signature", return_value={"driver": "current"}):
                with self.assertRaisesRegex(RuntimeError, "Run --control"):
                    sweep.require_controls(out)
                state = dict(signature={"driver": "current"}, pending=[], inflight=None,
                    results={key: dict(status="pass", evidence=str(out)) for key in sweep.CONTROLS})
                inv.save(out / "control-progress.json", state)
                with self.assertRaisesRegex(RuntimeError, "calibrated"):
                    sweep.require_controls(out)
                inv.save(out / "judge.json", dict(status="pass", calibrated=True))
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
        pass

    def until(self, name, predicate, **kwargs):
        for _ in range(3):
            if predicate():
                return
        raise sweep.rows.RowTimeout(name)

    def ref(self, ref):
        return dict(position=[0, 0, 0], actor=dict(loaded3D=not (self.dead and self.fault == "corpse")))

    def skeleton(self, ref, slot):
        return ["Head", "Spine"]

    def pose(self, slot, bones, world=False):
        self.step += 1
        return [[0.0 if self.fault == "animation" else self.step * 0.1] * 12 for _ in bones]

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
        if function == "Is3DLoaded":
            return self.fault != "drop3d"
        if function == "GetActorKnockState":
            return 7
        if function == "Kill":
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

    def menus(self):
        return ["ContainerMenu"] if self.menu_open else []

    def invoke(self, tool, args, label):
        if tool == "menu" and args["action"] == "close":
            self.menu_open = False

    def capture_actor(self, monster, ref, check):
        return "frame.png"


class RuntimeDecisionTests(unittest.TestCase):
    def exercise(self, fault=None):
        row = ScenarioRow(fault)
        monster = dict(id="creatures.esp:000801", static_failures=[], spells=[dict(id="creatures.esp:000802", type=0)],
                       inventory=[dict(item="skyrim.esm:00000f", count=1)], death_items=[], scripts=[])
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
        return sweep.check_monster(row, monster, {"form": "0xFF001234"}, 0, Namespace(load_timeout=1, combat_timeout=1, death_timeout=1))

    def test_complete_observations_pass(self):
        self.assertEqual(self.exercise()["status"], "pass")

    def test_failed_hit_cast_animation_corpse_or_pickup_never_pass(self):
        for fault in ("hit", "cast", "animation", "corpse", "pickup", "drop3d"):
            with self.subTest(fault=fault):
                result = self.exercise(fault)
                self.assertEqual(result["status"], "fail")
                self.assertTrue(result["failures"])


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
    def test_smoke_uses_pinned_release_hashes_not_live_mo2_winners(self):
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
            plan = dict(members=["creatures.esp:000801"], release_hashes={"terrain.esp": sweep.sha(terrain)})
            plan_path = out / "smoke.json"
            inv.save(plan_path, plan)
            args = Namespace(out=out, smoke_plan=plan_path)
            with patch.object(sweep.inventory.scripts, "release", side_effect=AssertionError("Live MO2 must not be read")):
                sweep.validate_inputs(data, args, target)
                creature.write_bytes(b"unaccepted candidate")
                with self.assertRaisesRegex(RuntimeError, "Flat plugin differs"):
                    sweep.validate_inputs(data, args, target)
                plan["release_hashes"]["creatures.esp"] = sweep.sha(creature)
                inv.save(plan_path, plan)
                with self.assertRaisesRegex(RuntimeError, "selected creature's record provider changed"):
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
    def test_subject_distance_uses_bounds_and_actual_placement(self):
        row = Mock()
        positions = {}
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

    def test_zero_record_bounds_use_only_an_explicit_ground_pose(self):
        row, positions = Mock(), {}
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
        with patch.object(monster_stage.time, "sleep"):
            with self.assertRaisesRegex(RuntimeError, "no usable model bounds"):
                stage.place(target, visual=True)
            placement = stage.place(target, visual=True, pose={"distance": 250, "pitchDeg": 30})
        self.assertEqual(placement["actual"], [0, 250, 0])
        self.assertEqual(placement["bounds_source"], "explicit-ground-pose")
        self.assertEqual(placement["pitch"], 30)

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


if __name__ == "__main__":
    unittest.main()
