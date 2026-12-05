"""Synthetic fixtures for the script audit; no installed game or third-party files."""
from pathlib import Path
import struct
import tempfile
import unittest

from tools.audit import script_conflicts as audit
from tools.reconstruct.wjlib import write_bsa


def text(value):
    raw = value.encode("cp1252")
    return struct.pack("<H", len(raw)) + raw


def record(tag, fid, subs, flags=0):
    body = b"".join(t + struct.pack("<H", len(v)) + v for t, v in subs)
    return tag + struct.pack("<IIIIHH", len(body), flags, fid, 0, 44, 0) + body


def attachment(name, properties=(), status=0):
    raw = text(name) + bytes([status]) + struct.pack("<H", len(properties))
    for prop, value in properties:
        raw += text(prop) + b"\x03\x00" + struct.pack("<i", value)
    return raw


def vmad(name="Shared", properties=()):
    return struct.pack("<HHH", 5, 2, 1) + attachment(name, properties)


def pex(name="Shared", parent="Quest", prop="Value", prop_type="Int", state="", function="OnInit", returns="None", params=(), instructions=(), default=None):
    strings = []
    def index(value):
        if value not in strings:
            strings.append(value)
        return struct.pack(">H", strings.index(value))
    def val(value):
        if value is None:
            return b"\x00"
        if isinstance(value, int):
            return b"\x03" + struct.pack(">i", value)
        return b"\x01" + index(value)
    fn = index(returns) + index("") + struct.pack(">IBH", 0, 0, len(params))
    fn += b"".join(index(n) + index(t) for n, t in params)
    fn += struct.pack(">HH", 0, len(instructions))
    for opcode, args in instructions:
        fn += bytes([opcode]) + b"".join(val(v) for v in args)
    obj = index(parent) + index("") + struct.pack(">I", 0) + index(state)
    obj += struct.pack(">H", 1 if prop else 0)
    if prop:
        obj += index("::" + prop + "_var") + index(prop_type) + struct.pack(">I", 0) + val(default)
    obj += struct.pack(">H", 1 if prop else 0)
    if prop:
        obj += index(prop) + index(prop_type) + index("") + struct.pack(">IB", 0, 7) + index("::" + prop + "_var")
    obj += struct.pack(">H", 1) + index(state) + struct.pack(">H", 1) + index(function) + fn
    obj = index(name) + struct.pack(">I", len(obj) + 4) + obj
    def wide(value):
        raw = value.encode()
        return struct.pack(">H", len(raw)) + raw
    return struct.pack(">IBBHQ", 0xFA57C0DE, 3, 2, 1, 0) + wide(name + ".psc") + wide("") + wide("") + struct.pack(">H", len(strings)) + b"".join(wide(s) for s in strings) + b"\x00" + struct.pack(">HH", 0, 1) + obj


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def lane(self, mods, active=("A.esp", "B.esp")):
        profile = self.root / "profiles/1. Elder Souls"
        profile.mkdir(parents=True)
        (profile / "modlist.txt").write_text("\n".join("+" + m for m in mods))
        (profile / "plugins.txt").write_text("\n".join("*" + p for p in active))
        (profile / "loadorder.txt").write_text("\n".join(active))
        (profile / "Skyrim.ini").write_text("[Archive]\n")
        for name in audit.BASE_MASTERS:
            self.plugin("Base", name)
        return profile

    def plugin(self, mod, name, records=(), masters=()):
        directory = self.root / "Stock Game/Data" if mod == "Base" else self.root / "mods" / mod
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / name
        path.write_bytes(record(b"TES4", 0, [(b"MAST", m.encode() + b"\0") for m in masters]) + b"".join(records))
        return path

    def bsa(self, mod, name, raw):
        directory = self.root / "mods" / mod
        directory.mkdir(parents=True, exist_ok=True)
        source = self.root / (mod + ".pex")
        source.write_bytes(raw)
        write_bsa(directory / name, {"ArchiveFlags": 3, "FileFlags": 0}, [("scripts/shared.pex", source, False)])

    def test_loose_priority_beats_plugin_archive_order(self):
        self.lane(["High", "Low"])
        self.plugin("High", "A.esp")
        self.plugin("Low", "B.esp")
        self.bsa("High", "A.bsa", pex(prop="High"))
        self.bsa("Low", "B.bsa", pex(prop="Low"))
        directory = self.root / "mods/High/Scripts"
        directory.mkdir()
        (directory / "shared.pex").write_bytes(pex(prop="Loose"))
        scripts, errors, _ = audit.providers(audit.release(self.root, "1. Elder Souls"), self.root, {})
        self.assertFalse(errors)
        self.assertEqual([r["mod"] for r in scripts["scripts/shared.pex"]], ["High", "Low", "High"])
        self.assertEqual(scripts["scripts/shared.pex"][-1]["kind"], "loose")

    def test_archive_itself_resolves_in_vfs_and_disabled_archive_does_not_mount(self):
        self.lane(["High", "Low"], active=("A.esp",))
        self.plugin("High", "A.esp")
        self.bsa("High", "A.bsa", pex(prop="High"))
        self.bsa("Low", "A.bsa", pex(prop="Low"))
        self.bsa("Low", "Disabled.bsa", pex())
        layout = audit.release(self.root, "1. Elder Souls")
        scripts, _, _ = audit.providers(layout, self.root, {})
        self.assertEqual(scripts["scripts/shared.pex"][-1]["mod"], "High")
        self.assertFalse(scripts["scripts/shared.pex"][0]["eligible"])
        self.assertEqual(len(layout["inactive_archives"]), 1)

    def test_signatures_states_properties_and_calls_are_compared(self):
        loser = audit.script_contract(pex(prop="Lost", instructions=[(25, ["Utility", "Wait", None, 1, 1])]))
        winner = audit.script_contract(pex(prop="Kept", returns="Int"))
        diff = audit.compare(winner, loser)
        self.assertEqual([p["name"] for p in diff["missing_properties"]], ["lost"])
        self.assertEqual(diff["changed_signatures"][0]["function"], "::oninit")
        self.assertEqual(diff["missing_calls"][0]["target"], "utility")
        self.assertEqual(diff["missing_calls"][0]["method"], "wait")
        removed = audit.compare(audit.script_contract(pex(state="New", function="Other")), loser)
        self.assertEqual(removed["missing_states"], ["shared:"])
        self.assertEqual(removed["missing_functions"][0]["function"], "::oninit")

    def test_typed_method_calls_keep_receiver_and_arguments(self):
        obj = audit.script_contract(pex(prop="Target", prop_type="Actor", instructions=[(23, ["Kill", "Target", None, 0])]))["objects"]["shared"]
        self.assertEqual(obj["calls"][0]["target"], "actor")
        self.assertEqual(obj["calls"][0]["receiver"], "Target")
        self.assertEqual(obj["calls"][0]["arguments"], [])

    def test_vmad_quest_alias_scripts_are_included(self):
        raw = vmad() + struct.pack("<BH", 2, 0) + text("") + struct.pack("<H", 1)
        raw += struct.pack("<HhIHHH", 0, 7, 0x14, 5, 2, 1) + attachment("AliasScript", [("Target", 4)])
        parsed = audit.vmad(raw, lambda fid: f"id:{fid}", quest=True)
        self.assertEqual(parsed[1]["name"], "AliasScript")
        self.assertEqual(parsed[1]["alias_attachment"]["alias"], 7)
        self.assertEqual(parsed[1]["properties"][0]["value"], 4)

    def test_later_record_without_vmad_erases_attachment(self):
        self.lane(["High", "Low"])
        base = record(b"QUST", 0x800, [(b"VMAD", vmad())])
        self.plugin("Low", "A.esp", [base])
        self.plugin("High", "B.esp", [record(b"QUST", 0x800, [(b"EDID", b"NoScript\0")])], masters=["A.esp"])
        records, errors = audit.attachments(audit.release(self.root, "1. Elder Souls"))
        self.assertFalse(errors)
        self.assertFalse(records)

    def test_effective_vmad_and_inherited_declarations(self):
        parent = audit.script_contract(pex(name="Parent", prop="Inherited"))["objects"]["parent"]
        child = audit.script_contract(pex(parent="Parent", prop="Own"))["objects"]["shared"]
        index = {"parent": (parent, {}), "shared": (child, {})}
        records = {"id": dict(key="id", type="QUST", edid="Fixture", plugin="Fixture.esp", scripts=[dict(name="Shared", properties=[dict(name="Inherited", value=2), dict(name="Removed", value=1)])])}
        result = audit.property_audit(records, index)
        self.assertEqual([r["property"] for r in result["stale"]], ["removed"])
        self.assertEqual([r["property"] for r in result["unset"]], ["own"])
        self.assertEqual(result["unset"][0]["status"], "no_serialized_value")

    def test_default_and_runtime_assignment_do_not_claim_runtime_none(self):
        for default, ins, status in [(3, (), "computed_or_default"), (None, [(13, ["::Value_var", 2])], "runtime_assignment")]:
            obj = audit.script_contract(pex(default=default, instructions=ins))["objects"]["shared"]
            records = {"id": dict(key="id", type="QUST", edid="Fixture", plugin="Fixture.esp", scripts=[dict(name="Shared", properties=[])])}
            result = audit.property_audit(records, {"shared": (obj, {})})
            self.assertEqual(result["unset"][0]["status"], status)

    def test_missing_winning_script_is_reported(self):
        records = {"id": dict(key="id", type="QUST", edid="Fixture", plugin="Fixture.esp", scripts=[dict(name="Absent", properties=[])])}
        result = audit.property_audit(records, {})
        self.assertEqual(result["missing_scripts"][0]["script"], "absent")


    def test_removed_primary_and_alias_scripts_do_not_create_findings(self):
        raw = struct.pack("<HHH", 5, 2, 4)
        raw += attachment("LocalMissing")
        raw += attachment("InheritedMissing", status=1)
        raw += attachment("RemovedMissing", status=3)
        raw += attachment("Shared", [("Obsolete", 7)], status=3)
        raw += struct.pack("<BH", 2, 0) + text("") + struct.pack("<H", 1)
        raw += struct.pack("<HhIHHH", 0, 7, 0x14, 5, 2, 2)
        raw += attachment("RemovedAlias", status=3)
        raw += attachment("InheritedAlias", status=1)
        self.lane(["Fixture"], active=("A.esp",))
        self.plugin("Fixture", "A.esp", [record(b"QUST", 0x800, [(b"VMAD", raw)])])
        records, errors = audit.attachments(audit.release(self.root, "1. Elder Souls"))
        self.assertFalse(errors)
        obj = audit.script_contract(pex())["objects"]["shared"]
        result = audit.property_audit(records, {"shared": (obj, {})})
        self.assertEqual([r["script"] for r in result["missing_scripts"]],
                         ["localmissing", "inheritedmissing", "inheritedalias"])
        self.assertFalse(result["stale"])
        self.assertFalse(result["unset"])
        self.assertEqual(result["attachment_count"], 0)
        self.assertEqual(result["attached_scripts"], 0)

    def test_pre_status_vmad_scripts_remain_live(self):
        raw = struct.pack("<HHH", 3, 2, 1) + text("LegacyMissing") + struct.pack("<H", 0)
        scripts = audit.vmad(raw, lambda fid: str(fid))
        records = {"id": dict(key="id", type="MGEF", edid="Legacy", plugin="Fixture.esp", scripts=scripts)}
        result = audit.property_audit(records, {})
        self.assertEqual([r["script"] for r in result["missing_scripts"]], ["legacymissing"])
    def test_signature_parameter_names_are_not_signature_changes(self):
        a = audit.script_contract(pex(params=[("old", "Actor")]))
        b = audit.script_contract(pex(params=[("renamed", "Actor")]))
        self.assertFalse(audit.compare(a, b)["changed_signatures"])



    def test_native_and_inherited_call_resolution(self):
        caller = audit.script_contract(pex(instructions=[(25, ["Utility", "Wait", None, 0])]))
        native = audit.script_contract(pex(name="Utility", function="Wait"))["objects"]["utility"]
        native["functions"]["::wait"]["native"] = True
        providers = {"scripts/shared.pex": [{"sha256": "fixture"}]}
        calls = audit.call_audit(providers, {"fixture": caller}, {"utility": (native, {})})
        self.assertEqual(calls["fixture"][0]["dispatch"], "native")
        self.assertEqual(calls["fixture"][0]["declaring_script"], "utility")

    def test_new_losing_patch_is_not_hidden_by_same_baseline_winner(self):
        plain = audit.script_contract(pex())
        patched = audit.script_contract(pex(instructions=[(25, ["Guard", "Confirm", None, 0])]))
        winner = dict(sha256="plain", code_sha256=plain["code_sha256"])
        loser = dict(mod="New patch", sha256="patched", code_sha256=patched["code_sha256"])
        conflict = dict(script="scripts/shared.pex", winner=winner, overridden=[loser],
                        comparisons=[dict(loser=loser, equal_code=False, diff=audit.compare(plain, patched))])
        props = dict(stale=[], unset=[], missing_scripts=[])
        current = dict(conflicts=[conflict], properties=props)
        old = dict(providers={"scripts/shared.pex": [winner]}, properties=props)
        findings = audit.findings(current, old, {"plain": plain, "patched": patched})
        self.assertEqual(findings[0]["classification"], "likely_defect")
        self.assertEqual(conflict["baseline"], "new_or_changed_conflict")

    def test_priority_simulation_reports_only_changed_winning_files(self):
        self.lane(["High", "Death"], active=("A.esp",))
        self.plugin("High", "A.esp")
        for mod, value in [("High", b"original"), ("Death", b"patched")]:
            directory = self.root / "mods" / mod / "Scripts"
            directory.mkdir(parents=True, exist_ok=True)
            (directory / "shared.pex").write_bytes(value)
        (self.root / "mods/Death/unique.bin").write_bytes(b"unchanged")
        impact = audit.priority_impact(self.root, "1. Elder Souls", "Death", "High")
        self.assertEqual([r["asset"] for r in impact["flips"]], ["Scripts/shared.pex"])
        self.assertEqual(impact["flips"][0]["before"], "High")
        self.assertEqual(impact["flips"][0]["after"], "Death")

    def test_winning_call_reports_changed_parameter_count(self):
        caller = audit.script_contract(pex(instructions=[(25, ["Utility", "Wait", None, 0])]))
        target = audit.script_contract(pex(name="Utility", function="Wait", params=[("Seconds", "Float")]))["objects"]["utility"]
        calls = audit.call_audit({"scripts/shared.pex": [{"sha256": "fixture"}]},
                                {"fixture": caller}, {"utility": (target, {})})
        self.assertTrue(calls["fixture"][0]["arity_mismatch"])
        self.assertEqual(calls["fixture"][0]["expected_arguments"], [1])
        self.assertEqual(calls["fixture"][0]["argument_count"], 0)

    def test_baseline_pinned_winner_is_not_a_new_stock_runtime_regression(self):
        plain = audit.script_contract(pex())
        updated_stock = audit.script_contract(pex(instructions=[(25, ["Guard", "Confirm", None, 0])]))
        winner = dict(mod="Pinned fix", sha256="plain", code_sha256=plain["code_sha256"])
        loser = dict(mod="Stock Game", sha256="stock", code_sha256=updated_stock["code_sha256"])
        conflict = dict(script="scripts/shared.pex", winner=winner, overridden=[loser],
                        comparisons=[dict(loser=loser, equal_code=False, diff=audit.compare(plain, updated_stock))])
        props = dict(stale=[], unset=[], missing_scripts=[])
        current = dict(conflicts=[conflict], properties=props)
        old = dict(providers={"scripts/shared.pex": [winner]}, properties=props)
        self.assertFalse(audit.findings(current, old, {"plain": plain, "stock": updated_stock}))
        self.assertEqual(conflict["classification"], "intentional")

    def test_property_default_change_is_not_hidden_by_same_type(self):
        loser = audit.script_contract(pex(default=7))
        winner = audit.script_contract(pex(default=3))
        diff = audit.compare(winner, loser)
        self.assertEqual(diff["changed_properties"][0]["name"], "value")
        self.assertEqual(diff["changed_properties"][0]["loser"]["default"]["value"], 7)
        self.assertEqual(diff["changed_properties"][0]["winner"]["default"]["value"], 3)

if __name__ == "__main__":
    unittest.main()
