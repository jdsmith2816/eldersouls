"""Exercise verdicts and normalized identities with small binary Skyrim plugins."""
from __future__ import annotations

from argparse import Namespace
import contextlib
import io
import json
from pathlib import Path
import subprocess
import struct
import tempfile
import unittest
import zipfile

import stale_forwards as audit


def setUpModule():
    subprocess.run(["dotnet", "build", str(audit.PROJECT), "--nologo", "--verbosity", "quiet"],
                   check=True, capture_output=True)


def sub(tag, value):
    return tag.encode("ascii") + struct.pack("<H", len(value)) + value


def record(tag, fid, subs, flags=0):
    body = b"".join(sub(t, v) for t, v in subs)
    return tag.encode("ascii") + struct.pack("<IIIIHH", len(body), flags, fid, 0, 44, 0) + body


def plugin(path, records=(), masters=()):
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [("HEDR", struct.pack("<fII", 1.7, len(records), 0x900))]
    for master in masters:
        fields += [("MAST", master.encode() + b"\0"), ("DATA", bytes(8))]
    header = record("TES4", 0, fields)
    groups = {}
    for row in records:
        groups.setdefault(row[:4], []).append(row)
    body = b""
    for tag, rows in groups.items():
        data = b"".join(rows)
        body += b"GRUP" + struct.pack("<I", len(data) + 24) + tag + bytes(12) + data
    path.write_bytes(header + body)


def glob(fid, value, name=None, flags=0):
    return record("GLOB", fid, [("EDID", (name or f"Global{fid & 0xffffff}").encode() + b"\0"),
                                ("FNAM", b"f"), ("FLTV", struct.pack("<f", value))], flags)


class ThreeWayPlugins(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(dir=audit.ROOT / ".scratch", prefix="stale-tests-")
        cls.root = Path(cls.temp.name)
        original, current = cls.root / "original", cls.root / "current"
        for lane in (original, current):
            profile = lane / "profiles" / audit.PROFILE
            profile.mkdir(parents=True)
            (profile / "modlist.txt").write_text("+Later\n+Upgrade\n")
            (profile / "plugins.txt").write_text("*Mod.esp\n*Later.esp\n")
            (profile / "loadorder.txt").write_text("\n".join([*audit.BASE_MASTERS, "Mod.esp", "Later.esp"]))
            for name in audit.BASE_MASTERS:
                plugin(lane / "Stock Game/Data" / name, [glob(0x800 + i, 1) for i in range(4)] + [glob(0x830, 1, "Deleted"), glob(0x840, 1, "AddedOverride"), glob(0x850, 1, "Undeleted")] if name == "Skyrim.esm" else [])
        old = [glob(0x800 + i, 2) for i in range(4)] + [glob(0x01000810, 9, "Removed"), glob(0x01000811, 12, "Moved"), glob(0x830, 2, "Deleted"), glob(0x850, 2, "Undeleted", 0x20)]
        new = [glob(0x800 + i, 3) for i in range(4)] + [glob(0x01000821, 13, "Moved"), glob(0x830, 3, "Deleted", 0x20), glob(0x840, 3, "AddedOverride"), glob(0x850, 3, "Undeleted")]
        plugin(original / "mods/Upgrade/Mod.esp", old, ["Skyrim.esm"])
        plugin(current / "mods/Upgrade/Mod.esp", new, ["Skyrim.esm"])
        # Skyrim.esm is master index 1 here, unlike index 0 in the upgraded mod.
        later = [glob(0x01000800, 2), glob(0x01000801, 1), glob(0x01000802, 4), glob(0x01000803, 3),
                 glob(0x02000810, 9, "Removed"), glob(0x02000811, 12, "Moved"), glob(0x01000830, 2, "Deleted"), glob(0x01000840, 1, "AddedOverride"), glob(0x01000850, 2, "Undeleted", 0x20)]
        plugin(original / "mods/Later/Later.esp", later, ["Update.esm", "Skyrim.esm", "Mod.esp"])
        plugin(current / "mods/Later/Later.esp", later, ["Update.esm", "Skyrim.esm", "Mod.esp"])
        manifest = cls.root / "manifest.toml"
        manifest.write_text('[[mod]]\nname="Upgrade"\nreplaces=["Upgrade"]\n')
        with contextlib.redirect_stdout(io.StringIO()):
            cls.report = audit.run(Namespace(current=current, original=original, profile=audit.PROFILE,
                                             manifest=manifest, out=cls.root / "report", skip_reference_audit=True))
        cls.rows = cls.report["mods"][0]["findings"]

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def values(self, identity):
        return [row for row in self.rows if row["record"] == identity and row["field"] == "Data"]

    def test_stale_forward(self):
        rows = self.values("000800:skyrim.esm")
        self.assertEqual([(r["base"], r["old"], r["new"], r["later"], r["verdict"]) for r in rows],
                         [(1, 2, 3, 2, "stale forward")])

    def test_possible_stale_has_historical_evidence(self):
        rows = self.values("000801:skyrim.esm")
        self.assertEqual([r["verdict"] for r in rows], ["possible stale"])
        self.assertTrue(rows[0]["old_build_evidence"])

    def test_independent_edit(self):
        self.assertEqual([r["verdict"] for r in self.values("000802:skyrim.esm")], ["intentional"])

    def test_new_forward_is_not_reported(self):
        self.assertEqual(self.values("000803:skyrim.esm"), [])

    def test_removed_definition_and_moved_identity(self):
        self.assertTrue(any(r["verdict"] == "removed definition override" and r["record"] == "000810:mod.esp" for r in self.rows))
        moved = [r for r in self.report["mods"][0]["record_changes"] if r["edid"] == "Moved"]
        self.assertEqual([(r["old_key"], r["new_key"], r["status"]) for r in moved],
                         [("000811:mod.esp", "000821:mod.esp", "moved")])
        self.assertTrue(any(r["verdict"] == "moved identity override" and r["old"] == "000811:mod.esp" and r["new"] == "000821:mod.esp" for r in self.rows))
        self.assertTrue(any(r["verdict"] == "deleted record resurrected" and r["record"] == "000830:skyrim.esm" for r in self.rows))
        tombstone = [r for r in self.rows if r["record"] == "000850:skyrim.esm"]
        self.assertEqual([(r["field"], r["old"], r["new"], r["later"], r["verdict"]) for r in tombstone],
                         [("$record.IsDeleted", True, False, True, "stale forward")])

    def test_new_override_inherits_base_as_old(self):
        rows = self.values("000840:skyrim.esm")
        self.assertEqual([(r["base"], r["old"], r["new"], r["later"], r["verdict"]) for r in rows],
                         [(1, 1, 3, 1, "possible stale")])

    def test_report_is_written_with_all_values(self):
        saved = json.loads((self.root / "report/report.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["counts"]["stale forward"], 2)
        self.assertIn("Later.esp", (self.root / "report/report.md").read_text(encoding="utf-8"))
        self.assertEqual(saved["excluded_child_groups"], {"Cell.Persistent": 0, "Cell.Temporary": 0,
                                                        "Worldspace.SubCells": 0, "Worldspace.SubCellsUnknown": 0,
                                                        "DialogTopic.Responses": 0})
        self.assertIn("Excluded child groups", (self.root / "report/report.md").read_text(encoding="utf-8"))

    def test_ad_hoc_archives_and_ledger(self):
        archive = self.root / "current/downloads/old.zip"
        archive.parent.mkdir(exist_ok=True)
        with zipfile.ZipFile(archive, "w") as package:
            package.write(self.root / "original/mods/Upgrade/Mod.esp", "Data/Mod.esp")
        candidate = self.root / "candidate.zip"
        with zipfile.ZipFile(candidate, "w") as package:
            package.write(self.root / "current/mods/Upgrade/Mod.esp", "Data/Mod.esp")
        ledger = self.root / "ledger.toml"
        ledger.write_text('[[fix]]\nid="fixture-fix"\nmod="Upgrade"\nstatus="applied"\nversion="1"\nrecheck="Recheck Reward"\napply="Rebuild patch"\n')
        command = [__import__("sys").executable, str(audit.ROOT / "tools/upgrade/stale_forwards.py"),
                   "--current", str(self.root / "current"), "--original", str(self.root / "original"),
                   "--manifest", str(self.root / "manifest.toml"), "--ledger", str(ledger),
                   "--mod", "Upgrade", "--old", "old.zip", "--new", str(candidate),
                   "--out", str(self.root / "ad-hoc"), "--json"]
        result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(result.returncode, 1, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["counts"]["stale forward"], 2)
        self.assertEqual([entry["id"] for entry in report["mods"][0]["ledger"]], ["fixture-fix"])
        self.assertEqual(report["mode"], "ad-hoc")
        self.assertIn("archives", report["mods"][0]["old_plugins"][0])
        self.assertEqual(report["reference_audit"]["problems"], [])
        self.assertIn("candidate graph", report["reference_audit"]["scope"])

    def test_list_owned_successor_does_not_require_installed_payload(self):
        item = {"name": "Missing", "source": "tools/builder/dist", "replaces": ["Never installed"]}
        rows = audit.inventory({"mod": [item]}, self.root / "original", self.root / "current", self.root / "preserved")
        self.assertEqual(len(rows), 1)
        self.assertIn("repository builder", rows[0]["excluded_reason"])

    def test_json_exit_codes_clean_and_input_error(self):
        command = [__import__("sys").executable, str(audit.ROOT / "tools/upgrade/stale_forwards.py"),
                   "--current", str(self.root / "current"), "--manifest", str(self.root / "manifest.toml"),
                   "--mod", "Upgrade", "--old", str(self.root / "current/mods/Upgrade/Mod.esp"),
                   "--out", str(self.root / "clean"), "--skip-reference-audit", "--json"]
        clean = subprocess.run(command, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(clean.returncode, 0, clean.stdout + clean.stderr)
        self.assertEqual(json.loads(clean.stdout)["exit_code"], 0)
        command[command.index("--old") + 1] = str(self.root / "does-not-exist.esp")
        broken = subprocess.run(command, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(broken.returncode, 2)
        self.assertEqual(json.loads(broken.stdout)["exit_code"], 2)

    def test_7zip_archive_extracts_every_plugin(self):
        __import__("sys").path.insert(0, str(audit.ROOT / "tools/reconstruct"))
        from paths import SEVENZIP
        if not SEVENZIP or not SEVENZIP.is_file():
            self.skipTest("Configured Wabbajack 7-Zip extractor is unavailable")
        source = self.root / "seven-source"
        plugin(source / "A.esp", [glob(0x800, 1)])
        plugin(source / "B.esm", [glob(0x800, 2)])
        archive = self.root / "plugins.7z"
        subprocess.run([str(SEVENZIP), "a", str(archive), "A.esp", "B.esm"], cwd=source, check=True, capture_output=True)
        plugins, _ = audit.input_plugins(archive, self.root / "current", self.root / "seven", "old")
        self.assertEqual({p.name for p in plugins}, {"A.esp", "B.esm"})
        for path in plugins:
            self.assertEqual(path.read_bytes(), (source / path.name).read_bytes())

    def overlay_report(self, name, **options):
        args = Namespace(current=self.root / "current", original=self.root / "original",
                         profile=audit.PROFILE, manifest=self.root / "manifest.toml",
                         out=self.root / name, skip_reference_audit=True, **options)
        with contextlib.redirect_stdout(io.StringIO()):
            return audit.run(args)

    def test_overlay_repairs_and_new_reversions(self):
        staged = self.root / "overlays/fields/Later.esp"
        plugin(staged, [glob(0x800, 3), glob(0x803, 2)], ["Skyrim.esm"])
        report = self.overlay_report("overlaid-fields", overlay=[staged])
        rows = report["mods"][0]["findings"]
        self.assertFalse(any(row["record"] == "000800:skyrim.esm" for row in rows))
        self.assertEqual([(row["record"], row["later"], row["verdict"]) for row in rows if row["field"] == "Data"],
                         [("000803:skyrim.esm", 2, "stale forward")])
        applied = report["overlays"][0]
        self.assertEqual((applied["name"], applied["position"], applied["action"]), ("Later.esp", 6, "replace"))
        self.assertEqual(applied["sha256"], audit.digest(staged))
        self.assertIn(applied["sha256"], (self.root / "overlaid-fields/report.md").read_text(encoding="utf-8"))
        self.assertEqual(report["current_load_order"][-1], audit.relative(staged))
        self.assertEqual(report["input_sha256"][audit.relative(staged)], audit.digest(staged))

    def test_overlay_directory_is_top_level_and_case_insensitive(self):
        directory = self.root / "overlays/directory"
        plugin(directory / "later.ESP")
        plugin(directory / "optional/Inactive.esp", [glob(0x800, 2)], ["Skyrim.esm"])
        report = self.overlay_report("overlaid-directory", overlay_dir=[directory])
        self.assertEqual(report["mods"][0]["findings"], [])
        self.assertEqual([row["name"] for row in report["overlays"]], ["later.ESP"])

    def test_inserted_overlay_order_changes_downstream_findings(self):
        staged = self.root / "overlays/insert/Inserted.esp"
        plugin(staged, [glob(0x803, 2)], ["Skyrim.esm"])
        before = self.overlay_report("insert-before", overlay=[staged], insert_after="Dragonborn.esm")
        after = self.overlay_report("insert-after", overlay=[staged], insert_after="Mod.esp")
        self.assertFalse(any(row["plugin"] == "Inserted.esp" for row in before["mods"][0]["findings"]))
        inserted = [row for row in after["mods"][0]["findings"] if row["plugin"] == "Inserted.esp"]
        self.assertEqual([(row["record"], row["verdict"], row["winning"]) for row in inserted],
                         [("000803:skyrim.esm", "shadowed (not effective)", False)])
        self.assertEqual(after["overlays"][0]["position"], 6)
        self.assertEqual([Path(path).name for path in after["current_load_order"]][-3:],
                         ["Mod.esp", "Inserted.esp", "Later.esp"])

    def test_manifest_relative_paths_chained_anchors_and_candidate_references(self):
        directory = self.root / "overlays/manifest"
        plugin(directory / "Later.esp")
        plugin(directory / "First.esp", [glob(0x800, 3)], ["Skyrim.esm"])
        plugin(directory / "Second.esp", [glob(0x800, 3)], ["Skyrim.esm", "First.esp"])
        manifest = directory / "overlays.json"
        audit.dump(manifest, [{"name": "Second.esp", "path": "Second.esp", "after": "First.esp"},
                              {"name": "First.esp", "path": "First.esp", "after": "Later.esp"},
                              {"name": "Later.esp", "path": "Later.esp"}])
        args = Namespace(current=self.root / "current", original=self.root / "original",
                         profile=audit.PROFILE, manifest=self.root / "manifest.toml", out=self.root / "overlay-manifest",
                         skip_reference_audit=False, overlay_manifest=manifest)
        with contextlib.redirect_stdout(io.StringIO()):
            report = audit.run(args)
        self.assertEqual(report["mods"][0]["findings"], [])
        self.assertEqual([(row["name"], row["position"]) for row in report["overlays"]],
                         [("Later.esp", 6), ("First.esp", 7), ("Second.esp", 8)])
        self.assertEqual(report["reference_audit"]["problems"], [])
        self.assertIn("staged overlays", report["reference_audit"]["scope"])
        graph = json.loads((args.out / "candidate-references-plan.json").read_text(encoding="utf-8"))
        self.assertEqual([Path(path).name for path in graph][-3:], ["Later.esp", "First.esp", "Second.esp"])
        self.assertEqual(report["input_sha256"][audit.relative(manifest)], audit.digest(manifest))

    def test_invalid_overlays_are_rejected(self):
        directory = self.root / "overlays/invalid"
        plugin(directory / "New.esp")
        plugin(directory / "Later.esp")
        cases = [
            {"overlay": [directory / "New.esp"]},
            {"overlay": [directory / "New.esp"], "insert_after": "Missing.esp"},
            {"overlay": [directory / "Later.esp", directory / "Later.esp"]},
            {"overlay": [directory / "Missing.esp"]},
        ]
        for index, options in enumerate(cases):
            with self.subTest(options=options), self.assertRaises(ValueError):
                self.overlay_report(f"bad-overlay-{index}", **options)
        manifest = directory / "cycle.json"
        audit.dump(manifest, [{"name": "New.esp", "path": "New.esp", "after": "Other.esp"},
                              {"name": "Other.esp", "path": "Other.esp", "after": "New.esp"}])
        plugin(directory / "Other.esp")
        with self.assertRaises(ValueError):
            self.overlay_report("bad-cycle", overlay_manifest=manifest)

    def test_ad_hoc_candidate_and_downstream_overlay_work_together(self):
        staged = self.root / "overlays/ad-hoc/Later.esp"
        plugin(staged)
        report = self.overlay_report("overlaid-ad-hoc", mod="Upgrade",
                                     old=self.root / "original/mods/Upgrade/Mod.esp",
                                     new=self.root / "current/mods/Upgrade/Mod.esp", overlay=[staged])
        self.assertEqual(report["mods"][0]["findings"], [])
        self.assertEqual(report["mode"], "ad-hoc")
        self.assertEqual(report["exit_code"], 0)

    def test_final_winner_restores_new_without_hiding_effective_stale_fields(self):
        middle = self.root / "overlays/shadowed/Middle.esp"
        plugin(middle, [glob(0x800, 2), glob(0x801, 1), glob(0x803, 2)], ["Skyrim.esm"])
        report = self.overlay_report("shadowed-findings", overlay=[middle], insert_after="Mod.esp")
        rows = report["mods"][0]["findings"]
        shadowed = [row for row in rows if row["verdict"] == "shadowed (not effective)"]
        self.assertEqual([(row["plugin"], row["record"], row["prior_verdict"], row["shadowing_plugin"]) for row in shadowed],
                         [("Middle.esp", "000803:skyrim.esm", "stale forward", "Later.esp")])
        self.assertEqual(shadowed[0]["effective_value"], 3)
        self.assertTrue(any(row["plugin"] == "Later.esp" and row["record"] == "000800:skyrim.esm"
                            and row["verdict"] == "stale forward" and row["winning"] for row in rows))
        self.assertTrue(any(row["plugin"] == "Middle.esp" and row["record"] == "000800:skyrim.esm"
                            and row["verdict"] == "stale forward" for row in rows))
        self.assertFalse(any(row["verdict"] == "shadowed (not effective)" for row in report["top_findings"]))
        text = (self.root / "shadowed-findings/report.md").read_text(encoding="utf-8")
        self.assertIn("### Shadowed (not effective)", text)
        self.assertIn("| Middle.esp | 000803:skyrim.esm | Data | stale forward | Later.esp |", text)

    def test_only_shadowed_findings_do_not_fail_the_audit(self):
        middle = self.root / "overlays/shadow-only/Middle.esp"
        later = self.root / "overlays/shadow-only/Later.esp"
        plugin(middle, [glob(0x800, 2), glob(0x801, 1)], ["Skyrim.esm"])
        plugin(later, [glob(0x800, 3), glob(0x801, 3)], ["Skyrim.esm"])
        report = self.overlay_report("only-shadowed", overlay=[middle, later], insert_after="Mod.esp")
        self.assertEqual(report["counts"], {"shadowed (not effective)": 2})
        self.assertEqual(report["exit_code"], 0)
        self.assertEqual({row["prior_verdict"] for row in report["mods"][0]["findings"]},
                         {"stale forward", "base reversion, provenance unknown"})

    def test_ledger_fix_without_manifest_replacement_and_list_patch_winner(self):
        source = self.root / "overlays/fix-source/Fixed.esp"
        old_source = self.root / "overlays/fix-old/Fixed.esp"
        late = self.root / "overlays/fix-late/Elder Souls - General Patch.esp"
        plugin(old_source, [glob(0x800, 2, "Fixed")], ["Skyrim.esm"])
        plugin(source, [glob(0x800, 3, "Fixed")], ["Skyrim.esm"])
        plugin(late, [glob(0x800, 2, "Fixed")], ["Skyrim.esm"])
        ledger = {"fix": [{"id": "record-fix", "mod": source.parent.name,
                           "affected": ["Skyrim.esm:000800 Data"]}]}
        items, targets, fixes = audit.fix_inventory(ledger, [source, late], [old_source], [])
        self.assertEqual(fixes, {"000800:skyrim.esm": ["record-fix"]})
        self.assertIn("000800:skyrim.esm", targets)
        item = next(item for item in items if item["new_plugins"] == [source])
        records, _ = audit.export([old_source, source, late], None, self.root, "ledger-fix")
        result = audit.audit_mod(item, records, records, records, [source, late], [old_source, late])
        rows = [r for r in result["findings"] if r["field"] == "Data"]
        self.assertEqual([(r["plugin"], r["new"], r["later"], r["winning"]) for r in rows],
                         [("Elder Souls - General Patch.esp", 3, 2, True)])

    def test_ledger_record_identity_accepts_both_notations(self):
        paths = [self.root / "source/Skyrim.esm"]
        ledger = {"fix": [{"id": "fix", "mod": "source",
                           "affected": ["Skyrim.esm:000800 Data", "000801:Skyrim.esm / field"]}]}
        _, targets, fixes = audit.fix_inventory(ledger, paths, [], [])
        self.assertEqual(targets, {"000800:skyrim.esm", "000801:skyrim.esm"})
        self.assertEqual(set(fixes), targets)

    def test_list_owned_sources_are_audited_without_manifest_or_ledger_membership(self):
        patch = self.root / "mods/Elder Souls - Patches/Repair.esp"
        synthesis = patch.with_name("Synthesis.esp")
        occlusion = self.root / "mods/Elder Souls - LOD Output/Occlusion.esp"
        items, _, _ = audit.fix_inventory({}, [patch, synthesis, occlusion], [], [])
        self.assertEqual([item["new_plugins"] for item in items], [[patch]])
        self.assertNotIn("targets", items[0])

    def test_changed_records_without_explicit_ledger_formids_are_selected(self):
        old = self.root / "overlays/unlisted-old/Mod.esp"
        new = self.root / "overlays/unlisted-new/Mod.esp"
        plugin(old, [glob(0x800, 1), glob(0x801, 2)], ["Skyrim.esm"])
        plugin(new, [glob(0x800, 3), glob(0x801, 2)], ["Skyrim.esm"])
        self.assertEqual(audit.changed_record_targets(old, new), {"000800:skyrim.esm"})

    def test_cli_failure_preserves_traceback(self):
        manifest = self.root / "nameless.toml"
        manifest.write_text('[[mod]]\nreplaces=["Upgrade"]\n')
        command = [__import__("sys").executable, str(audit.ROOT / "tools/upgrade/stale_forwards.py"),
                   "--current", str(self.root / "current"), "--original", str(self.root / "original"),
                   "--manifest", str(manifest), "--out", str(self.root / "error-trace")]
        result = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("Traceback (most recent call last)", result.stderr)
        self.assertIn("KeyError: 'name'", result.stderr)


class ElementComparisons(unittest.TestCase):
    def test_added_spell_does_not_shift_existing_elements(self):
        old = {"fields": {"Spells": [{"$form": "001000:Mod.esp"}]}}
        new = {"fields": {"Spells": [{"$form": "001001:Mod.esp"}, {"$form": "001000:Mod.esp"}]}}
        rows = list(audit.field_rows(None, old, new, old, old, ({},) * 5))
        self.assertTrue(any("001001:mod.esp" in r["field"] and r["verdict"] == "possible stale" for r in rows))
        self.assertFalse(any("001000:mod.esp" in r["field"] for r in rows))

    def test_vmad_property_and_faction_rank_are_separate_fields(self):
        old = {"fields": {"VirtualMachineAdapter": {"Scripts": [{"Name": "Test", "Properties": [{"Name": "Reward", "Data": 2}]}]},
                          "Factions": [{"Faction": {"$form": "000100:Skyrim.esm"}, "Rank": 1}]}}
        new = {"fields": {"VirtualMachineAdapter": {"Scripts": [{"Name": "Test", "Properties": [{"Name": "Reward", "Data": 3}]}]},
                          "Factions": [{"Faction": {"$form": "000100:Skyrim.esm"}, "Rank": 2}]}}
        rows = list(audit.field_rows(None, old, new, old, old, ({},) * 5))
        self.assertEqual({r["verdict"] for r in rows}, {"stale forward"})
        self.assertTrue(any(r["field"].endswith(".Rank") for r in rows))
        self.assertTrue(any('Name="Reward"' in r["field"] and r["field"].endswith(".Data") for r in rows))

    def test_base_reversion_without_old_plugin_is_not_asserted_old_build(self):
        self.assertEqual(audit.verdict(1, 1, 3, 1, False), "base reversion, provenance unknown")

    def test_form_link_or_index_ignores_master_table_indices(self):
        old = {"Data": {"UseAliases": False, "Target": {"Index": 0x01000100, "Link": {"$form": "000100:Skyrim.esm"}}}}
        new = {"Data": {"UseAliases": False, "Target": {"Index": 0x04000100, "Link": {"$form": "000100:Skyrim.esm"}}}}
        self.assertEqual(audit.normalize(old, {}), audit.normalize(new, {}))
        old["Data"]["UseAliases"] = True
        new["Data"]["UseAliases"] = True
        self.assertNotEqual(audit.normalize(old, {}), audit.normalize(new, {}))

    def test_absent_optional_fields_and_empty_collections_are_equal(self):
        a = {"fields": {"VirtualMachineAdapter": None, "Factions": []}}
        b = {"fields": {}}
        self.assertEqual(list(audit.field_rows(b, a, b, a, a, ({},) * 5)), [])


    def test_vmad_fragments_and_aliases_align_by_binding_not_position(self):
        fragments = [{"Stage": 110, "StageIndex": 0, "FragmentName": "Fragment_72"},
                     {"Stage": 140, "StageIndex": 0, "FragmentName": "Fragment_87"}]
        phases = [{"Index": 0, "Flags": 1, "FragmentName": "Begin"},
                  {"Index": 0, "Flags": 2, "FragmentName": "End"}]
        aliases = [{"Property": {"Object": {"$form": "000100:Mod.esp"}, "Alias": alias},
                    "Scripts": [{"Name": "AliasScript", "Properties": [{"Name": "Reward", "Data": alias}]}]}
                   for alias in (0, 1)]
        old = {"fields": {"VirtualMachineAdapter": {"Fragments": fragments, "Aliases": aliases, "PhaseFragments": phases}}}
        reordered = {"fields": {"VirtualMachineAdapter": {"Fragments": fragments[::-1], "Aliases": aliases[::-1], "PhaseFragments": phases[::-1]}}}
        self.assertEqual(list(audit.field_rows(None, old, reordered, old, old, ({},) * 5)), [])
        changed = {"fields": {"VirtualMachineAdapter": {"Fragments": [{"Stage": 110, "StageIndex": 0, "FragmentName": "Updated"}, fragments[1]],
                                                       "Aliases": aliases, "PhaseFragments": phases}}}
        rows = list(audit.field_rows(None, old, changed, old, old, ({},) * 5))
        self.assertEqual([(row["field"], row["old"], row["new"], row["verdict"]) for row in rows],
                         [("VirtualMachineAdapter.Fragments[Stage=110,Entry=0].FragmentName", "Fragment_72", "Updated", "stale forward")])


    def test_asset_paths_ignore_case_and_data_prefix(self):
        old = {"GivenPath": "data\\textures\\A.dds", "DataRelativePath": {"Path": "textures\\A.dds"}}
        new = {"GivenPath": "Textures/A.dds", "DataRelativePath": {"Path": "Textures\\A.dds"}}
        self.assertEqual(audit.normalize(old, {}), audit.normalize(new, {}))

    def test_location_references_align_by_reference_not_position(self):
        refs = [{"Ref": {"$form": f"00000{i}:Skyrim.esm"}, "Actor": {"$form": f"00010{i}:Skyrim.esm"}} for i in (1, 2)]
        old = {"fields": {"UniqueActorReferencesAdded": refs}}
        new = {"fields": {"UniqueActorReferencesAdded": refs[::-1]}}
        self.assertEqual(list(audit.field_rows(None, old, new, old, old, ({},) * 5)), [])


class ChildGroupPlugins(unittest.TestCase):
    def test_missing_children_are_not_overrides_but_scalars_are(self):
        def group(label, kind, body):
            if isinstance(label, str):
                label = label.encode("ascii")
            elif isinstance(label, int):
                label = struct.pack("<I", label)
            return b"GRUP" + struct.pack("<I", len(body) + 24) + label + struct.pack("<I", kind) + bytes(8) + body

        def containers(value, children):
            cell = record("CELL", 0x800, [("EDID", b"AuditCell\0"), ("DATA", struct.pack("<H", value))])
            if children:
                reference = record("REFR", 0x810, [("EDID", b"AuditReference\0"), ("NAME", bytes(4)), ("DATA", bytes(24))])
                temporary = record("REFR", 0x811, [("EDID", b"AuditTemporary\0"), ("NAME", bytes(4)), ("DATA", bytes(24))])
                cell += group(0x800, 6, group(0x800, 8, reference) + group(0x800, 9, temporary))
            cells = group("CELL", 0, group(0, 2, group(0, 3, cell)))
            world = record("WRLD", 0x820, [("EDID", b"AuditWorld\0"), ("DATA", bytes([value]))])
            if children:
                exterior = record("CELL", 0x821, [("EDID", b"AuditExterior\0"), ("DATA", bytes(2)), ("XCLC", bytes(12))])
                world += group(0x820, 1, group(0, 4, group(0, 5, exterior)))
            worlds = group("WRLD", 0, world)
            topic = record("DIAL", 0x830, [("EDID", b"AuditTopic\0"), ("PNAM", struct.pack("<f", value)),
                                           ("DATA", bytes(4)), ("TIFC", struct.pack("<I", int(children)))])
            if children:
                response = record("INFO", 0x831, [("DATA", bytes(4))])
                topic += group(0x830, 7, response)
            return cells + worlds + group("DIAL", 0, topic)

        with tempfile.TemporaryDirectory(dir=audit.ROOT / ".scratch", prefix="stale-children-") as directory:
            root = Path(directory)
            files = [root / name / "Mod.esp" for name in ("base", "old", "new", "later", "scalar-later")]
            for path, value, children in zip(files, (1, 2, 4, 4, 2), (True, True, True, False, False)):
                plugin(path)
                with path.open("ab") as stream:
                    stream.write(containers(value, children))
            records, headers = audit.export(files, None, root, "children")
            for key, field in (("000800:mod.esp", "Flags"), ("000820:mod.esp", "Flags"), ("000830:mod.esp", "Priority")):
                with self.subTest(key=key):
                    base, old, new, later, scalar = [records[str(path)][key] for path in files]
                    absent = list(audit.field_rows(base, old, new, later, old, ({},) * 5))
                    self.assertEqual(absent, [])
                    found = list(audit.field_rows(base, old, new, scalar, old, ({},) * 5))
                    self.assertEqual([(row["field"], row["old"], row["new"], row["later"], row["verdict"]) for row in found],
                                     [(field, 2, 4, 2, "stale forward")])
            excluded = headers[str(files[0])]["excluded_child_groups"]
            self.assertEqual(excluded, {"Cell.Persistent": 2, "Cell.Temporary": 2,
                                       "Worldspace.SubCells": 1, "Worldspace.SubCellsUnknown": 1, "DialogTopic.Responses": 1})
            self.assertIn("000810:mod.esp", records[str(files[0])])
            self.assertIn("000831:mod.esp", records[str(files[0])])


class TypedArrayPlugins(unittest.TestCase):
    def test_binary_npc_arrays_vmad_and_package_conditions(self):
        def string(value):
            return struct.pack("<H", len(value)) + value.encode()

        def rows(rank, shift):
            vmad = struct.pack("<HHH", 5, 2, 1) + string("AuditScript") + b"\0" + struct.pack("<H", 1)
            vmad += string("Reward") + bytes([3, 1]) + struct.pack("<i", rank + 1)
            fields = [("EDID", b"AuditNpc\0"), ("ACBS", bytes(24)), ("VMAD", vmad),
                      ("SNAM", struct.pack("<Ib3x", shift + 0x910, rank)),
                      ("PRKZ", struct.pack("<I", 1)), ("PRKR", struct.pack("<IB3s", shift + 0x920, rank, bytes([rank + 1]) * 3)),
                      ("COCT", struct.pack("<I", 1)), ("CNTO", struct.pack("<Ii", shift + 0x940, rank + 1))]
            if rank:
                fields += [("SPCT", struct.pack("<I", rank))]
                fields += [("SPLO", struct.pack("<I", shift + 0x900 + i)) for i in range(rank)]
                fields += [("PKID", struct.pack("<I", shift + 0x930 + i)) for i in range(rank)]
            condition = struct.pack("<B3xfH2xIIIII", 0, rank + 1, 560, shift + 0x950, 0, 0, 0, 0)
            return [record("NPC_", shift + 0x820, fields),
                    record("PACK", shift + 0x830, [("EDID", b"AuditPackage\0"), ("PKDT", bytes(12)), ("PSDT", bytes(12)),
                                                 ("PKCU", bytes(12)), ("CTDA", condition)])]

        with tempfile.TemporaryDirectory(dir=audit.ROOT / ".scratch", prefix="stale-arrays-") as directory:
            root = Path(directory)
            files = [root / name / ("Skyrim.esm" if name == "base" else "Mod.esp") for name in ("base", "old", "new", "later")]
            for path, rank, shift in zip(files, (0, 1, 2, 1), (0, 0, 0, 0x01000000)):
                masters = () if path.name == "Skyrim.esm" else ("Update.esm", "Skyrim.esm") if shift else ("Skyrim.esm",)
                plugin(path, rows(rank, shift), masters)
            try:
                records, _ = audit.export(files, None, root, "arrays")
            except subprocess.CalledProcessError as error:
                self.fail((root / "arrays.log").read_text(encoding="utf-8") + str(error))
            for key in ("000820:skyrim.esm", "000830:skyrim.esm"):
                base, old, new, later = [records[str(path)][key] for path in files]
                found = list(audit.field_rows(base, old, new, later, old, ({},) * 5))
                self.assertFalse(any(row["field"].endswith(".Fluff") for row in found))
                if key.startswith("000820"):
                    self.assertTrue(any(".Rank" in row["field"] and row["verdict"] == "stale forward" for row in found))
                    self.assertTrue(any('Name="Reward"' in row["field"] and row["old"] == 2 and row["new"] == 3 for row in found))
                    self.assertTrue(any(row["field"].startswith("Items") and row["old"] == 2 and row["new"] == 3 for row in found),
                                    json.dumps({"old_items": old["fields"].get("Items"), "new_items": new["fields"].get("Items"),
                                                "findings": [row for row in found if "Item" in row["field"]]}, indent=2))
                    self.assertTrue(any(row["field"].startswith("ActorEffect[") and row["verdict"] == "possible stale" for row in found))
                else:
                    values = [row for row in found if row["field"].endswith(".ComparisonValue")]
                    self.assertEqual([(row["base"], row["old"], row["new"], row["later"], row["verdict"]) for row in values],
                                     [(1, 2, 3, 2, "stale forward")])


class UpgradeIdentityPlugins(unittest.TestCase):
    def test_record_moves_between_surviving_plugins(self):
        with tempfile.TemporaryDirectory(dir=audit.ROOT / ".scratch", prefix="stale-moves-") as directory:
            root = Path(directory)
            old_a, old_b = root / "old/A.esp", root / "old/B.esp"
            new_a, new_b, patch = root / "new/A.esp", root / "new/B.esp", root / "new/Patch.esp"
            plugin(old_a, [glob(0x800, 2, "Moved")])
            plugin(old_b)
            plugin(new_a)
            plugin(new_b, [glob(0x900, 3, "Moved")])
            plugin(patch, [glob(0x800, 2, "Moved")], ["A.esp"])
            records, _ = audit.export([old_a, old_b, new_a, new_b, patch], None, root, "moves")
            report = audit.audit_mod({"mod": "Upgrade", "replaces": ["Old"], "old_plugins": [old_a, old_b],
                                      "new_plugins": [new_a, new_b]}, records, records, records,
                                     [new_a, new_b, patch], [old_a, old_b, patch])
            moved = [row for row in report["record_changes"] if row["edid"] == "Moved"]
            self.assertEqual([(row["old_key"], row["new_key"], row["status"]) for row in moved],
                             [("000800:a.esp", "000900:b.esp", "moved")])
            self.assertEqual(report["counts"], {"moved identity override": 1})
            self.assertTrue(report["findings"][0]["new_source"].endswith("/new/B.esp"))

    def test_editor_id_rename_keeps_the_same_form_identity(self):
        key = "000800:mod.esp"
        pairs = audit.pair_records({key: {"type": "Npc", "edid": "Before"}},
                                   {key: {"type": "Npc", "edid": "After"}})
        self.assertEqual(pairs, [(key, key)])

    def test_merge_membership_keeps_defining_master_before_the_source(self):
        with tempfile.TemporaryDirectory(dir=audit.ROOT / ".scratch", prefix="stale-merge-order-") as directory:
            root = Path(directory)
            base, merged, later = root / "base/Skyrim.esm", root / "merged/Records Merged.esp", root / "later/Patch.esp"
            old, new = root / "old/Source.esp", root / "new/Source.esp"
            plugin(base, [glob(0x800, 1, "Shared")])
            plugin(old, [glob(0x800, 2, "Shared")], ["Skyrim.esm"])
            plugin(new, [glob(0x800, 3, "Shared"), glob(0x01000810, 5, "NewDefinition")], ["Skyrim.esm"])
            plugin(merged, [glob(0x800, 2, "Shared")], ["Skyrim.esm"])
            plugin(later, [glob(0x800, 2, "Shared")], ["Skyrim.esm"])
            metadata = merged.parent / "merge - Records/merge.json"
            audit.dump(metadata, {"filename": merged.name, "plugins": [{"filename": "Source.esp"}]})
            members, files = audit.merge_provenance(root, [base, merged, later])
            self.assertEqual(files, [metadata])
            records, _ = audit.export([base, old, new, merged, later], None, root, "merge-order")
            item = {"mod": "Upgrade", "replaces": ["Old"], "old_plugins": [old], "new_plugins": [new], "merge_carriers": members}
            report = audit.audit_mod(item, records, records, records, [base, merged, later], [base, old, later])
            self.assertEqual(report["counts"], {"stale forward": 2, "unmapped merged definition": 1})
            forwards = [row for row in report["findings"] if row["verdict"] == "stale forward"]
            self.assertEqual({row["plugin"] for row in forwards}, {"Records Merged.esp", "Patch.esp"})
            self.assertEqual({row["base_plugin"] for row in forwards}, {"Skyrim.esm"})
            item["merge_carriers"] = {}
            inactive = audit.audit_mod(item, records, records, records, [base, merged, later], [base, old, later])
            self.assertEqual(inactive["findings"], [])


if __name__ == "__main__":
    unittest.main()
