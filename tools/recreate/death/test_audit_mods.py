"""Exercise the release audit rules on in-memory fixtures.

Every fixture builds its own records and writes only to a temporary directory, so the
tests never read the selected instance or the audit cache.
"""
import hashlib
import struct
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import io
import audit_mods
import build_realm_policy
from scan.player import player_reference
from scan import report as realm_report
from scan import inventory, supplement


def fixture_pex(time, variables):
    """A one-object PEX with the given (name, type) variables, in the given order."""
    strings = []
    def ref(text):
        if text not in strings:
            strings.append(text)
        return struct.pack('>H', strings.index(text))
    def wstring(text):
        return struct.pack('>H', len(text)) + text.encode('cp1252')
    body = ref('ObjectReference') + ref('') + struct.pack('>I', 0) + ref('') + struct.pack('>H', len(variables))
    for name, kind in variables:
        body += ref(name) + ref(kind) + struct.pack('>IB', 0, 0)
    body += struct.pack('>HH', 0, 0)
    name = ref('Trigger')
    header = struct.pack('>IBBHQ', 0xFA57C0DE, 3, 2, 1, time) + wstring('Trigger.psc') + wstring('user') + wstring('host')
    table = struct.pack('>H', len(strings)) + b''.join(wstring(text) for text in strings)
    return header + table + struct.pack('>BHH', 0, 0, 1) + name + struct.pack('>I', len(body) + 4) + body


class AuditRulesFixture(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.output = Path(self.directory.name)
        self.data = {'records': {}, 'refs': {}, 'attachments': {}, 'bed_bases': [], 'errors': []}
        self.compiled_overrides = {}
        self.payloads = {'scan-cache.json': self.data, 'references.json': {},
                         'realms.json': {'worldspaces': [], 'interiors': [], 'quest_gate_events': []},
                         'transitions.json': [], 'reviewed_realms.json': {'realms': {}},
                         'script-summary.json': [], 'script-errors.json': [], 'supplement-errors.json': [],
                         'script-provider-inventory.json': {},
                         'realm_policy.json': {'domains': [], 'flag_allowlist': []},
                         'guard_policy.json': {}, 'realm_corrections.json': {},
                         'realm-records.json': {'forms': [], 'domains': 0}, 'guard-records.json': {'keywords': []},
                         'audit_decisions.json': {}, 'entry-review.json': {'entries': []}, 'script-overrides.json': {'scripts': []}}
        self.payloads['audit_review_migrations.json'] = {'migrations': {}}
        self.review_records = {}

    def result(self):
        with patch.object(audit_mods, 'OUT', self.output), patch.object(audit_mods, 'load', side_effect=lambda path: self.payloads[Path(path).name]):
            return audit_mods.audit(self.payloads['realm_policy.json'], self.payloads['guard_policy.json'], {}, self.payloads['realm-records.json'],
                                    self.payloads['guard-records.json'], self.payloads['audit_decisions.json'],
                                    compiled_overrides=self.compiled_overrides, review_records=self.review_records)

    def run_main(self):
        output = io.StringIO()
        with patch.object(audit_mods, 'OUT', self.output), patch.object(audit_mods, 'load', side_effect=lambda path: self.payloads[Path(path).name]), patch.object(audit_mods, 'run'), patch('sys.stdout', output):
            exit_code = audit_mods.main(['--stage', str(self.output), '--cached', '--json'])
        return exit_code, json.loads(output.getvalue())

    def test_complete_inventory_exits_zero_with_json(self):
        exit_code, result = self.run_main()
        self.assertEqual(exit_code, 0)
        self.assertEqual(result['unclassified_count'], 0)

    def test_removed_world_domain_is_reported(self):
        world = 'Example.esp:000100'
        self.data['records'][world] = {'id': world, 'type': 'WRLD'}
        self.payloads['reviewed_realms.json']['realms'][world] = {'classification': 'Locked', 'required_domain': 'fixture'}
        self.payloads['realms.json']['worldspaces'] = [{'id': world, 'classification': 'Locked'}]
        self.payloads['realm_policy.json']['domains'] = [
            {'key': 'fixture', 'worlds': [world], 'cells': [], 'locations': [], 'quest_owned': False,
             'classification': 'Locked', 'windows': [], 'checkpoint': None}]
        self.payloads['realm-records.json'] = {'domains': 1, 'forms': [{'id': world}]}
        baseline_exit, baseline = self.run_main()
        self.payloads['realm_policy.json']['domains'] = []
        fixture_exit, fixture = self.run_main()
        self.assertEqual(baseline_exit, 0)
        self.assertNotIn('worlds', baseline['unclassified'])
        after = {row['id']: row for row in fixture['unclassified'].get('worlds', [])}
        self.assertIn('missing from realm_policy.json', after[world]['reason'])
        self.assertEqual(fixture_exit, 1)

    def test_npc_and_player_named_objects_are_not_player_recovery(self):
        self.payloads['transitions.json'] = [
            {'method': 'Resurrect', 'object': {'form': 'Example.esp:000123'}, 'record': 'Example.esp:000111'},
            {'method': 'SetEssential', 'object': 'Quest.GetPlayerHorse().GetActorBase()', 'record': 'Example.esp:000111'}]
        self.assertNotIn('death_owners', self.result()['unclassified'])
        records = {'Example.esp:000111': {'aliases': [
            {'index': 1, 'name': 'PlayerGearContainer', 'ALFR': 'Example.esp:000123'},
            {'index': 2, 'name': 'PlayerWitness01'}, {'index': 3, 'name': 'Player'}, {'index': 4, 'name': 'PlayerEssential'}]}}
        self.assertFalse(player_reference({'form': 'Example.esp:000111', 'alias': 1}, records))
        self.assertFalse(player_reference({'form': 'Example.esp:000111', 'alias': 2}, records))
        self.assertTrue(player_reference({'form': 'Example.esp:000111', 'alias': 3}, records))
        self.assertTrue(player_reference({'form': 'Example.esp:000111', 'alias': 4}, records))

    def test_bed_reference_owner_and_rank_precede_cell(self):
        self.data['records'] = {'Example.esp:000100': {'id': 'Example.esp:000100', 'type': 'CELL', 'XOWN': 'Example.esp:000200', 'XRNK': 9},
                                'Example.esp:000200': {'id': 'Example.esp:000200', 'type': 'FACT'},
                                'Skyrim.esm:000007': {'id': 'Skyrim.esm:000007', 'type': 'NPC_'}}
        self.data['bed_bases'] = ['Example.esp:000300']
        self.data['refs'] = {'Example.esp:000400': {'id': 'Example.esp:000400', 'base': 'Example.esp:000300', 'cell': 'Example.esp:000100', 'owner': 'Skyrim.esm:000007', 'rank': 2}}
        self.result()
        evidence = json.loads((self.output / 'inventory.json').read_text())['beds'][0]['evidence']
        self.assertEqual(evidence['effective_owner'], 'Skyrim.esm:000007')
        self.assertEqual(evidence['required_rank'], 2)
        self.assertEqual(evidence['ownership_source'], 'reference')

    def test_new_location_keyword_is_reported(self):
        self.data['records'] = {'Example.esp:000123': {'id': 'Example.esp:000123', 'type': 'KYWD', 'edid': 'LocTypeNewDungeon'}}
        result = self.result()
        self.assertEqual(result['unclassified']['dungeon_keywords'][0]['id'], 'Example.esp:000123')

    def test_exterior_guard_cell_is_reported_and_cannot_be_accepted(self):
        world, exterior, interior = 'Example.esp:000100', 'Example.esp:000101', 'Example.esp:000102'
        self.data['records'] = {world: {'id': world, 'type': 'WRLD'},
                                exterior: {'id': exterior, 'type': 'CELL', 'world': world},
                                interior: {'id': interior, 'type': 'CELL', 'world': None}}
        self.payloads['guard_policy.json'] = {'cells': [{'id': exterior, 'edid': 'PrisonExterior'}, {'id': interior, 'edid': 'Jail'}]}
        finding = self.result()['unclassified']['guard_cells']
        self.assertEqual([row['id'] for row in finding], [exterior])
        self.payloads['audit_decisions.json'] = {finding[0]['review_key']: {
            'classification': 'accepted', 'evidence': 'fixture', 'reason_code': 'fixture', 'reviewer': 'fixture',
            'date': '2026-12-04', 'fingerprint': finding[0]['fingerprint']}}
        self.assertEqual([row['id'] for row in self.result()['unclassified']['guard_cells']], [exterior])


    def test_dynamic_player_teleport_is_reported(self):
        self.payloads['transitions.json'] = [{'method': 'MoveTo', 'object': {'form': 'Skyrim.esm:000014'},
            'args': ['RuntimeDestination'], 'record': 'Example.esp:000111', 'script': 'ExampleTeleport',
            'function': 'OnActivate', 'instruction': 3}]
        finding = self.result()['unclassified']['teleports'][0]
        self.assertEqual(finding['id'], 'Example.esp:000111')
        self.assertIn('no resolved playable destination', finding['reason'])

    def test_teleport_to_reviewed_returnable_cell_is_classified(self):
        cell = 'Example.esp:000100'
        self.data['records'] = {cell: {'id': cell, 'type': 'CELL'}}
        self.payloads['reviewed_realms.json']['realms'][cell] = {'classification': 'Returnable'}
        self.payloads['realms.json']['interiors'] = [{'id': cell, 'classification': 'Returnable',
            'player_teleports': [{'record': 'Example.esp:000300', 'target': 'Example.esp:000200', 'target_cell': cell,
                                  'target_world': None, 'script': 'Teleporter', 'function': 'Move', 'instruction': 0}]}]
        result = self.result()
        self.assertNotIn('teleports', result['unclassified'])
        self.assertEqual(result['classified']['teleports_reviewed_returnable'], 1)

    def test_unreviewed_door_into_nested_domain_is_reported(self):
        world, inner_cell, outer_cell = 'Example.esp:000100', 'Example.esp:000101', 'Example.esp:000102'
        self.data['records'] = {
            world: {'id': world, 'type': 'WRLD'},
            inner_cell: {'id': inner_cell, 'type': 'CELL', 'world': world},
            outer_cell: {'id': outer_cell, 'type': 'CELL', 'world': world}}
        self.payloads['realm_policy.json']['domains'] = [
            {'key': 'outer', 'worlds': [world], 'cells': [], 'locations': [], 'quest_owned': False,
             'classification': 'Locked', 'windows': [], 'checkpoint': None},
            {'key': 'inner', 'worlds': [], 'cells': [inner_cell], 'locations': [], 'quest_owned': False,
             'classification': 'Locked', 'windows': [], 'checkpoint': None}]
        self.payloads['realm-records.json'] = {'domains': 2, 'forms': [{'id': world}, {'id': inner_cell}]}
        self.payloads['references.json'] = {
            'Example.esp:000201': {'id': 'Example.esp:000201', 'cell': outer_cell, 'target': 'Example.esp:000202'},
            'Example.esp:000202': {'id': 'Example.esp:000202', 'cell': inner_cell}}
        finding = self.result()['unclassified']['entries'][0]
        self.assertEqual(finding['id'], 'Example.esp:000201')
        self.assertEqual(finding['evidence']['domains'], ['inner'])

    def test_cell_in_reviewed_world_is_classified(self):
        world, cell = 'Example.esp:000100', 'Example.esp:000101'
        self.data['records'] = {world: {'type': 'WRLD'}, cell: {'type': 'CELL', 'world': world}}
        self.payloads['reviewed_realms.json']['realms'][world] = {'classification': 'Returnable'}
        self.payloads['realms.json']['worldspaces'] = [{'id': world, 'classification': 'Returnable'}]
        self.payloads['realms.json']['interiors'] = [{'id': cell, 'classification': 'Conditional'}]
        self.assertEqual(self.result()['unclassified_count'], 0)

    def test_ordinary_route_requires_no_gate_or_domain(self):
        cell = 'Example.esp:000100'
        row = {'id': cell, 'classification': 'Returnable', 'route': {'nodes': [cell], 'doors': []}}
        self.payloads['realms.json']['interiors'] = [row]
        self.assertEqual(self.result()['unclassified_count'], 0)
        row['gate_calls'] = [{'method': 'Lock'}]
        self.assertIn('cells', self.result()['unclassified'])

    def test_gate_inside_guarded_domain_is_classified(self):
        cells = ['Example.esp:000101', 'Example.esp:000102']
        self.data['records'] = {key: {'id': key, 'type': 'CELL'} for key in cells}
        self.payloads['realm_policy.json']['domains'] = [
            {'key': 'resident', 'worlds': [], 'cells': cells, 'locations': [], 'quest_owned': False,
             'classification': 'Locked', 'windows': [], 'checkpoint': None}]
        self.payloads['realm-records.json'] = {'domains': 1, 'forms': [{'id': key} for key in cells]}
        self.payloads['realms.json']['quest_gate_events'] = [
            {'door': 'Example.esp:000200', 'source_cell': cells[0], 'destination_cell': cells[1],
             'start_call': {'record': 'Example.esp:000300'}, 'start_stage': 10}]
        self.assertEqual(self.result()['unclassified_count'], 0)
        self.payloads['realm_policy.json']['domains'][0]['classification'] = 'Conditional'
        self.assertIn('gates', self.result()['unclassified'])
        self.payloads['realm_policy.json']['domains'][0]['classification'] = 'Locked'
        self.payloads['realms.json']['quest_gate_events'][0]['destination_cell'] = 'Example.esp:000999'
        self.assertIn('gates', self.result()['unclassified'])

    def test_gate_requires_alternate_return_on_both_sides(self):
        cells = ['Example.esp:000101', 'Example.esp:000102']
        for cell in cells:
            self.payloads['reviewed_realms.json']['realms'][cell] = {'classification': 'Returnable'}
            self.payloads['realms.json']['interiors'].append(
                {'id': cell, 'classification': 'Returnable', 'route': {'nodes': [cell], 'doors': [['Example.esp:000201', 'Example.esp:000202']]}})
        self.payloads['realms.json']['quest_gate_events'] = [
            {'door': 'Example.esp:000200', 'source_cell': cells[0], 'destination_cell': cells[1],
             'start_call': {'record': 'Example.esp:000300'}, 'start_stage': 10}]
        self.assertEqual(self.result()['unclassified_count'], 0)
        self.payloads['realms.json']['interiors'][0]['route']['doors'][0][0] = 'Example.esp:000200'
        self.assertIn('gates', self.result()['unclassified'])

    def test_changed_content_reopens_accepted_item(self):
        key = 'Example.esp:000111'
        self.data['records'][key] = {'id': key, 'type': 'ACTI', 'record_sha256': 'original'}
        self.payloads['transitions.json'] = [{'method': 'MoveTo', 'object': {'form': 'Skyrim.esm:000014'},
            'args': ['RuntimeDestination'], 'record': key, 'script': 'ExampleTeleport',
            'function': 'OnActivate', 'instruction': 3, 'sha256': 'original-pex'}]
        finding = self.result()['unclassified']['teleports'][0]
        self.payloads['audit_decisions.json'][finding['review_key']] = {
            'classification': 'Reviewed static candidate', 'evidence': 'Fixture review',
            'reason_code': 'fixture-reviewed', 'reviewer': 'fixture', 'date': '2026-12-04',
            'fingerprint': finding['fingerprint']}
        self.assertEqual(self.result()['unclassified_count'], 0)
        self.data['records'][key]['record_sha256'] = 'changed'
        self.assertIn('teleports', self.result()['unclassified'])
        self.data['records'][key]['record_sha256'] = 'original'
        self.payloads['transitions.json'][0]['sha256'] = 'changed-pex'
        self.assertIn('teleports', self.result()['unclassified'])

    def test_generated_overrides_preserve_reviews_but_source_changes_reopen_them(self):
        key, related = 'Example.esp:000111', 'Skyrim.esm:000123'
        source = {'id': key, 'type': 'ACTI', 'winner': 'Example.esp', 'record_sha256': 'source'}
        target = {'id': related, 'type': 'CELL', 'winner': 'Skyrim.esm', 'record_sha256': 'target'}
        self.data['records'].update({key: source, related: target})
        self.payloads['transitions.json'] = [{'method': 'MoveTo', 'object': {'form': 'Skyrim.esm:000014'},
            'args': [related], 'record': key, 'script': 'Teleport', 'function': 'OnActivate', 'instruction': 3}]
        finding = self.result()['unclassified']['teleports'][0]
        self.payloads['audit_decisions.json'][finding['review_key']] = {
            'classification': 'Reviewed', 'evidence': 'Fixture', 'reason_code': 'fixture',
            'reviewer': 'fixture', 'date': '2026-12-04', 'fingerprint': finding['fingerprint']}
        for generated in audit_mods.GENERATED_PLUGINS:
            self.data['records'][key] = {**source, 'winner': generated, 'record_sha256': 'lod'}
            self.data['records'][related] = {**target, 'winner': generated, 'record_sha256': 'lod-target'}
            self.review_records = {key: source, related: target}
            self.assertEqual(self.result()['unclassified_count'], 0)
        self.review_records[key] = {**source, 'record_sha256': 'changed-source'}
        self.assertEqual(self.result()['unclassified_count'], 1)
        self.review_records[key] = source
        self.review_records[related] = {**target, 'record_sha256': 'changed-target'}
        self.assertEqual(self.result()['unclassified_count'], 1)

    def test_generated_flags_still_control_runtime_classification(self):
        key = 'Example.esp:000111'
        self.data['records'][key] = {'id': key, 'type': 'CELL', 'winner': 'DynDOLOD.esp', 'flags': 0x20}
        self.review_records[key] = {'id': key, 'type': 'CELL', 'winner': 'Example.esp', 'flags': 0}
        self.payloads['realms.json']['interiors'] = [{'id': key, 'classification': 'Unknown'}]
        self.assertEqual(self.result()['unclassified_count'], 0)
        self.data['records'][key]['flags'] = 0
        self.assertEqual(self.result()['unclassified_count'], 1)

    def test_generated_destination_changes_reopen_reviewed_entry(self):
        door, destination, cell = 'Example.esp:000111', 'Example.esp:000112', 'Example.esp:000113'
        source_door = {'id': door, 'winner': 'Example.esp', 'target': destination, 'cell': None}
        source_target = {'id': destination, 'winner': 'Example.esp', 'cell': cell, 'world': None}
        self.payloads['references.json'] = {door: source_door, destination: source_target}
        self.data['records'][cell] = {'id': cell, 'type': 'CELL'}
        self.payloads['realm_policy.json']['domains'] = [{
            'key': 'guarded', 'classification': 'Locked', 'worlds': [], 'cells': [cell], 'locations': [],
            'windows': [], 'quest_owned': False}]
        self.payloads['realm-records.json'] = {'forms': [{'id': cell}], 'domains': 1}
        finding = self.result()['unclassified']['entries'][0]
        self.payloads['audit_decisions.json'][finding['review_key']] = {
            'classification': 'Reviewed', 'evidence': 'Fixture', 'reason_code': 'fixture',
            'reviewer': 'fixture', 'date': '2026-12-04', 'fingerprint': finding['fingerprint']}
        self.payloads['references.json'][destination] = {**source_target, 'winner': 'DynDOLOD.esp'}
        self.review_records[destination] = source_target
        self.assertEqual(self.result()['unclassified_count'], 0)
        self.payloads['references.json'][destination]['world'] = 'Example.esp:000114'
        self.assertEqual(self.result()['unclassified_count'], 1)

    def test_verified_legacy_migration_does_not_accept_unverified_or_changed_reviews(self):
        self.payloads['transitions.json'] = [{'method': 'MoveTo', 'object': {'form': 'Skyrim.esm:000014'},
            'args': ['Dynamic'], 'record': 'Example.esp:000111', 'script': 'Teleport',
            'function': 'OnActivate', 'instruction': 3}]
        finding = self.result()['unclassified']['teleports'][0]
        legacy = 'teleports:Example.esp:000111:' + 'a' * 64
        self.payloads['audit_decisions.json'][legacy] = {
            'classification': 'Reviewed', 'evidence': 'Fixture', 'reason_code': 'fixture',
            'reviewer': 'fixture', 'date': '2026-12-04', 'fingerprint': 'a' * 64}
        self.assertEqual(self.result()['unclassified_count'], 1)
        self.payloads['audit_review_migrations.json']['migrations'][legacy] = {
            'legacy_fingerprint': 'a' * 64, 'fingerprint': finding['fingerprint'],
            'kind': 'teleports', 'id': finding['id'], 'review_key': finding['review_key']}
        self.assertEqual(self.result()['unclassified_count'], 0)
        self.payloads['audit_decisions.json'][legacy]['fingerprint'] = 'b' * 64
        self.assertEqual(self.result()['unclassified_count'], 1)
        self.payloads['audit_decisions.json'][legacy]['fingerprint'] = 'a' * 64
        self.payloads['transitions.json'][0]['instruction'] = 4
        self.assertEqual(self.result()['unclassified_count'], 1)

    def test_migration_generator_leaves_unverifiable_review_unmigrated(self):
        from migrate_audit_reviews import migrate
        legacy = 'cells:Example.esp:000111:' + 'a' * 64
        decisions = {legacy: {'fingerprint': 'a' * 64}}
        migrations, unmigrated = migrate(decisions, [{
            'review_key': 'cells:Example.esp:000111:' + 'b' * 64, 'fingerprint': 'b' * 64,
            'kind': 'cells', 'id': 'Example.esp:000111', 'content': {}}], {}, {})
        self.assertEqual(migrations, {})
        self.assertIn(legacy, unmigrated)

    def test_source_scan_keeps_runtime_winners_and_underlying_review_records(self):
        def raw(tag, fid, name):
            value = name.encode() + b'\0'
            body = b'EDID' + struct.pack('<H', len(value)) + value
            return tag + struct.pack('<IIIIHH', len(body), 0, fid, 0, 44, 0) + body
        plugins = []
        for name, masters in [('Fixture.esp', []), ('DynDOLOD.esp', ['Fixture.esp'])]:
            plugins.append({'name': name, 'path': name, 'masters': masters, 'localized': False})
            (self.output / name).write_bytes(raw(b'CELL', 0x800, name) + raw(b'REFR', 0x801, name))
        with patch.object(inventory, 'ROOT', self.output), patch.object(inventory, 'OUT', self.output), \
                patch.object(inventory, 'release', return_value=(plugins, [], {})), \
                patch.object(supplement, 'ROOT', self.output), patch.object(supplement, 'OUT', self.output), \
                patch('sys.stdout', io.StringIO()):
            data = inventory.scan()
            supplement.run()
        overlay = json.loads((self.output / 'review-records.json').read_text())
        self.assertEqual(data['records']['Fixture.esp:000800']['winner'], 'DynDOLOD.esp')
        self.assertEqual(overlay['Fixture.esp:000800']['winner'], 'Fixture.esp')
        self.assertEqual(overlay['Fixture.esp:000801']['winner'], 'Fixture.esp')

    def test_default_script_status_preserves_acceptance_but_real_status_changes_do_not(self):
        key = 'Example.esp:000111'
        script = {'name': 'Trigger', 'properties': [{'name': 'Target', 'status': 1, 'value': 7}]}
        self.data['records'][key] = {'id': key, 'type': 'ACTI', 'record_sha256': 'unchanged', 'scripts': [script]}
        self.payloads['transitions.json'] = [{'method': 'MoveTo', 'object': {'form': 'Skyrim.esm:000014'},
            'args': ['RuntimeDestination'], 'record': key, 'script': 'Trigger', 'function': 'OnActivate', 'instruction': 3}]
        finding = self.result()['unclassified']['teleports'][0]
        self.payloads['audit_decisions.json'][finding['review_key']] = {
            'classification': 'Reviewed', 'evidence': 'Fixture review', 'reason_code': 'fixture',
            'reviewer': 'fixture', 'date': '2026-12-04', 'fingerprint': finding['fingerprint']}
        script['status'] = 0
        self.assertEqual(self.result()['unclassified_count'], 0)
        script['status'] = 1
        self.assertIn('teleports', self.result()['unclassified'])
        script['status'] = 0
        script['properties'][0]['status'] = 0
        self.assertIn('teleports', self.result()['unclassified'])

    def test_removed_scripts_are_not_attached_in_any_death_scan_cache(self):
        def text(value):
            raw = value.encode('cp1252')
            return struct.pack('<H', len(raw)) + raw
        def attachment(name, status):
            return text(name) + struct.pack('<BH', status, 0)
        def record(tag, fid, vmad):
            body = b'VMAD' + struct.pack('<H', len(vmad)) + vmad
            return tag + struct.pack('<IIIIHH', len(body), 0, fid, 0, 44, 0) + body
        raw = struct.pack('<HHH', 5, 2, 3)
        raw += attachment('Live', 0) + attachment('Inherited', 1) + attachment('Removed', 3)
        quest = raw + struct.pack('<BH', 2, 0) + text('') + struct.pack('<H', 1)
        quest += struct.pack('<HhIHHH', 0, 7, 0x14, 5, 2, 2)
        quest += attachment('RemovedAlias', 3) + attachment('LiveAlias', 0)
        parsed = inventory.vmad(quest, lambda fid: f'Fixture.esp:{fid:06X}', quest=True)
        self.assertEqual([(script['name'], script['status']) for script in parsed],
                         [('Live', 0), ('Inherited', 1), ('Removed', 3), ('RemovedAlias', 3), ('LiveAlias', 0)])
        plugin = {'name': 'Fixture.esp', 'path': 'Fixture.esp', 'masters': [], 'localized': False}
        (self.output / 'Fixture.esp').write_bytes(record(b'ACTI', 0x800, raw) + record(b'REFR', 0x801, raw)
            + record(b'MGEF', 0x802, raw) + record(b'QUST', 0x803, quest))
        with patch.object(inventory, 'ROOT', self.output), patch.object(inventory, 'OUT', self.output), \
                patch.object(inventory, 'release', return_value=([plugin], [], {})), \
                patch.object(supplement, 'ROOT', self.output), patch.object(supplement, 'OUT', self.output), \
                patch('sys.stdout', io.StringIO()):
            data = inventory.scan()
            supplement.run()
        extra = json.loads((self.output / 'extra-attachments.json').read_text())
        for scripts in (data['records']['Fixture.esp:000800']['scripts'],
                        data['attachments']['Fixture.esp:000801']['scripts'], extra['Fixture.esp:000802']['scripts']):
            self.assertEqual([(script['name'], script['status']) for script in scripts], [('Live', 0), ('Inherited', 1)])
        self.assertEqual([script['name'] for script in data['records']['Fixture.esp:000803']['scripts']],
                         ['Live', 'Inherited', 'LiveAlias'])
        self.assertEqual(data['errors'], [])
        self.assertEqual(json.loads((self.output / 'supplement-errors.json').read_text()), [])

    def test_metadata_is_required_for_acceptance(self):
        self.payloads['transitions.json'] = [{'method': 'MoveTo', 'object': {'form': 'Skyrim.esm:000014'},
            'args': ['RuntimeDestination'], 'record': 'Example.esp:000111', 'script': 'ExampleTeleport',
            'function': 'OnActivate', 'instruction': 3}]
        finding = self.result()['unclassified']['teleports'][0]
        self.payloads['audit_decisions.json'][finding['review_key']] = {'classification': 'Returnable', 'evidence': 'Legacy wildcard'}
        self.assertEqual(self.result()['unclassified_count'], 1)

    def test_recovery_owner_requires_the_covered_player_alias(self):
        quest = 'Example.esp:000100'
        self.data['records'][quest] = {'id': quest, 'type': 'QUST',
            'aliases': [{'index': 0, 'name': 'Player', 'ALFR': 'Skyrim.esm:000014'}]}
        self.payloads['script-summary.json'] = [{'name': 'Recovery', 'source': 'fixture.pex', 'sha256': 'fixture',
            'functions': [{'name': 'OnEnterBleedout', 'calls': []}],
            'bindings': [{'record': quest, 'binding': {'alias_attachment': {'form': quest, 'alias': 0}}}]}]
        self.payloads['realm_policy.json']['recovery_owners'] = [{'key': 'fixture', 'quest': quest, 'alias': 0}]
        self.payloads['realm-records.json']['forms'] = [{'id': quest}]
        self.assertEqual(self.result()['unclassified_count'], 0)
        self.payloads['realm_policy.json']['recovery_owners'][0]['alias'] = 1
        self.assertEqual(self.result()['unclassified']['death_owners'][0]['id'], quest)

    def test_reviewed_recovery_precursor_reopens_when_its_record_changes(self):
        quest, trigger = 'Example.esp:000100', 'Example.esp:000200'
        self.data['records'] = {quest: {'id': quest, 'type': 'QUST'},
                               trigger: {'id': trigger, 'type': 'ACTI', 'record_sha256': 'original'}}
        self.payloads['transitions.json'] = [{'method': 'SetEssential', 'object': 'Game.GetPlayer().GetActorBase()',
            'record': trigger, 'script': 'Trigger', 'sha256': 'original-pex'}]
        self.payloads['reviewed_realms.json']['baseline_reviews'] = {trigger: {
            'precursor_record_sha256': 'original', 'precursor_script_sha256': {'Trigger': 'original-pex'}}}
        self.payloads['realm_policy.json']['recovery_owners'] = [
            {'key': 'fixture', 'quest': quest, 'alias': 0, 'precursors': [trigger]}]
        self.payloads['realm-records.json']['forms'] = [{'id': quest}]
        self.assertEqual(self.result()['unclassified_count'], 0)
        self.data['records'][trigger]['record_sha256'] = 'changed'
        self.assertEqual(self.result()['unclassified']['death_owners'][0]['id'], trigger)

    def test_recovery_precursor_requires_exact_verified_compiled_output(self):
        quest, trigger = 'Example.esp:000100', 'Example.esp:000200'
        self.data['records'] = {quest: {'id': quest, 'type': 'QUST'},
                               trigger: {'id': trigger, 'type': 'ACTI', 'record_sha256': 'original'}}
        self.payloads['transitions.json'] = [{'method': 'SetEssential', 'object': 'Game.GetPlayer().GetActorBase()',
            'record': trigger, 'script': 'Trigger', 'sha256': 'compiled-pex'}]
        self.payloads['reviewed_realms.json']['baseline_reviews'] = {trigger: {
            'precursor_record_sha256': 'original', 'precursor_script_sha256': {'Trigger': 'original-pex'}}}
        self.payloads['realm_policy.json']['recovery_owners'] = [
            {'key': 'fixture', 'quest': quest, 'alias': 0, 'precursors': [trigger]}]
        self.payloads['realm-records.json']['forms'] = [{'id': quest}]
        self.assertIn('death_owners', self.result()['unclassified'])
        self.compiled_overrides['trigger'] = {'original': 'original-pex', 'compiled': 'compiled-pex', 'code': 'code'}
        self.assertEqual(self.result()['unclassified_count'], 0)
        self.payloads['transitions.json'][0]['sha256'] = 'unreviewed-pex'
        self.assertIn('death_owners', self.result()['unclassified'])
        self.payloads['transitions.json'][0]['sha256'] = 'compiled-pex'
        self.compiled_overrides['trigger']['original'] = 'different-upstream-pex'
        self.assertIn('death_owners', self.result()['unclassified'])

    def test_rebuilt_override_keeps_its_acceptance_until_its_code_changes(self):
        self.payloads['transitions.json'] = [{'method': 'MoveTo', 'object': {'form': 'Skyrim.esm:000014'},
            'args': ['RuntimeDestination'], 'record': 'Example.esp:000111', 'script': 'Trigger',
            'function': 'OnActivate', 'instruction': 3, 'sha256': 'first-build'}]
        self.compiled_overrides['trigger'] = {'original': 'upstream', 'compiled': 'first-build', 'code': 'patched-code'}
        finding = self.result()['unclassified']['teleports'][0]
        self.payloads['audit_decisions.json'][finding['review_key']] = {
            'classification': 'Reviewed static candidate', 'evidence': 'Fixture review',
            'reason_code': 'fixture-reviewed', 'reviewer': 'fixture', 'date': '2026-12-04',
            'fingerprint': finding['fingerprint']}
        self.payloads['transitions.json'][0]['sha256'] = 'second-build'
        self.compiled_overrides['trigger']['compiled'] = 'second-build'
        self.assertEqual(self.result()['unclassified_count'], 0)
        self.compiled_overrides['trigger']['code'] = 'changed-code'
        self.assertIn('teleports', self.result()['unclassified'])
        del self.compiled_overrides['trigger']
        self.assertIn('teleports', self.result()['unclassified'])

    def test_moved_pack_keeps_acceptance_but_changed_evidence_reopens_it(self):
        old = 'MO2/mods/Elder Souls - Death/scripts/Trigger.pex'
        new = 'MO2/mods/Elder Souls - Death - example/scripts/Trigger.pex'
        call = {'method': 'MoveTo', 'object': {'form': 'Skyrim.esm:000014'},
                'args': ['RuntimeDestination'], 'record': 'Example.esp:000111', 'script': 'Trigger',
                'function': 'OnActivate', 'instruction': 3, 'sha256': 'compiled-pex', 'source': old}
        self.payloads['transitions.json'] = [call]
        self.compiled_overrides['trigger'] = {
            'original': 'upstream', 'compiled': 'compiled-pex', 'code': 'patched-code',
            'selected_source': old, 'selected_winner': 'Death'}
        finding = self.result()['unclassified']['teleports'][0]
        self.payloads['audit_decisions.json'][finding['review_key']] = {
            'classification': 'Reviewed static candidate', 'evidence': 'Fixture review',
            'reason_code': 'fixture-reviewed', 'reviewer': 'fixture', 'date': '2026-12-04',
            'fingerprint': finding['fingerprint']}
        call['source'] = new
        self.compiled_overrides['trigger']['selected_source'] = new
        self.assertEqual(self.result()['unclassified_count'], 0)
        for field, changed in (('args', ['ChangedDestination']), ('record', 'Example.esp:000222'),
                               ('sha256', 'unverified-pex')):
            previous = call[field]
            call[field] = changed
            self.assertIn('teleports', self.result()['unclassified'])
            call[field] = previous
        self.compiled_overrides['trigger']['code'] = 'changed-code'
        self.assertIn('teleports', self.result()['unclassified'])
        self.compiled_overrides['trigger']['code'] = 'patched-code'
        self.compiled_overrides['trigger']['compiled'] = None
        self.assertIn('teleports', self.result()['unclassified'])

    def test_death_system_transport_is_classified_and_other_entries_are_not(self):
        controller, cell = 'Elder Souls - Death.esp:0DC56B', 'Elder Souls - Death.esp:00AA32'
        move = {'record': controller, 'target': 'Elder Souls - Death.esp:00FB45', 'target_cell': cell,
                'target_world': None, 'script': 'ElderSouls_DeathScript', 'function': 'RunRespawn', 'instruction': 1}
        self.payloads['realms.json']['interiors'] = [{'id': cell, 'classification': 'Conditional', 'player_teleports': [move]}]
        self.payloads['transitions.json'] = [{'method': 'MoveTo', 'object': {'form': 'Skyrim.esm:000014'},
            'args': ['::checkpoint_var'], 'record': controller, 'script': 'ElderSouls_DeathScript',
            'function': 'ForceArrival', 'instruction': 2}]
        result = self.result()
        self.assertEqual(result['unclassified_count'], 0)
        self.assertEqual((result['classified']['cells_death_system'], result['classified']['teleports_death_system']), (1, 2))
        self.payloads['realms.json']['interiors'][0]['player_teleports'].append(
            {**move, 'record': 'Example.esp:000111', 'script': 'Teleporter'})
        unclassified = self.result()['unclassified']
        self.assertEqual([row['id'] for row in unclassified['cells']], [cell])
        self.assertEqual([row['id'] for row in unclassified['teleports']], ['Example.esp:000111'])

    def test_compiled_override_requires_matching_manifest_source_and_code(self):
        source_path = '.scratch/death-entry/source/Trigger.psc'
        override_path = '.scratch/death-entry/script-overrides.json'
        source = self.output / source_path
        source.parent.mkdir(parents=True)
        source.write_bytes(b'reviewed patched source')
        compiled = self.output / '.scratch/death-fix/compiled'
        compiled.mkdir(parents=True)
        pex = compiled / 'Trigger.pex'
        pex.write_bytes(fixture_pex(1, [('::a_var', 'Actor'), ('::b_var', 'Cell')]))
        installed = self.output / 'mods/Death/Scripts/Trigger.pex'
        installed.parent.mkdir(parents=True)
        installed.write_bytes(fixture_pex(2, [('::b_var', 'Cell'), ('::a_var', 'Actor')]))
        installed_hash = hashlib.sha256(installed.read_bytes()).hexdigest()
        summaries = [{'name': 'Trigger', 'source': 'mods/Death/Scripts/Trigger.pex', 'sha256': installed_hash}]
        source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
        overrides = {'scripts': [{'source': source_path, 'source_sha256': source_hash,
            'winning_pex_sha256': 'reviewed-upstream-pex', 'output': 'Scripts/Trigger.pex'}]}
        manifest = self.output / override_path
        manifest.write_text(json.dumps(overrides), encoding='utf-8')
        compile_path = compiled / 'compile.json'
        compile_path.write_text(json.dumps({'scripts': [
            {'source': source_path, 'source_sha256': source_hash, 'pex_sha256': hashlib.sha256(pex.read_bytes()).hexdigest()}],
            'override_manifest': override_path,
            'override_manifest_sha256': hashlib.sha256(manifest.read_bytes()).hexdigest()}), encoding='utf-8')
        with patch.object(audit_mods, 'ROOT', self.output):
            verified = audit_mods.verified_compiled_overrides(compile_path, overrides, summaries)
            self.assertNotEqual(installed_hash, hashlib.sha256(pex.read_bytes()).hexdigest())
            self.assertEqual({key: (row['original'], row['compiled']) for key, row in verified.items()},
                             {'trigger': ('reviewed-upstream-pex', installed_hash)})
            providers = {'scripts/trigger.pex': {'path': summaries[0]['source'], 'member': None}}
            without_summary = audit_mods.verified_compiled_overrides(compile_path, overrides, [], providers)
            self.assertEqual(without_summary['trigger']['compiled'], installed_hash)
            source.write_bytes(b'changed source')
            with self.assertRaises(ValueError):
                audit_mods.verified_compiled_overrides(compile_path, overrides, summaries)
            source.write_bytes(b'reviewed patched source')
            installed.write_bytes(fixture_pex(2, [('::b_var', 'Actor'), ('::a_var', 'Actor')]))
            summaries[0]['sha256'] = hashlib.sha256(installed.read_bytes()).hexdigest()
            mismatched = audit_mods.verified_compiled_overrides(compile_path, overrides, summaries)
            self.assertIsNone(mismatched['trigger']['compiled'])
            self.assertEqual(mismatched['trigger']['selected_winner'], 'Death')
            self.compiled_overrides = mismatched
            finding = self.result()['unclassified']['required_script_overrides'][0]
            self.assertIn('winning mod: Death', finding['reason'])
            self.payloads['audit_decisions.json'][finding['review_key']] = {
                'classification': 'accepted', 'evidence': 'fixture', 'reason_code': 'fixture',
                'reviewer': 'fixture', 'date': '2026-12-04', 'fingerprint': finding['fingerprint']}
            self.assertEqual(self.result()['unclassified_count'], 1)
            installed.write_bytes(fixture_pex(2, [('::b_var', 'Cell'), ('::a_var', 'Actor')]))
            summaries[0]['sha256'] = installed_hash
            manifest.write_text(json.dumps(overrides) + '\n', encoding='utf-8')
            with self.assertRaises(ValueError):
                audit_mods.verified_compiled_overrides(compile_path, overrides, summaries)

    def test_missing_required_script_is_reported(self):
        self.compiled_overrides['trigger'] = {
            'original': 'upstream', 'compiled': None, 'code': 'required-code',
            'selected_source': None, 'selected_winner': None, 'selected_sha256': None}
        finding = self.result()['unclassified']['required_script_overrides'][0]
        self.assertEqual(finding['id'], 'script:trigger')
        self.assertIn('no selected provider', finding['reason'])

    def test_missing_required_domain_cannot_be_accepted(self):
        world = 'Example.esp:000100'
        self.data['records'][world] = {'id': world, 'type': 'WRLD'}
        self.payloads['reviewed_realms.json']['realms'][world] = {'classification': 'Locked', 'required_domain': 'missing'}
        self.payloads['realms.json']['worldspaces'] = [{'id': world, 'classification': 'Locked'}]
        finding = self.result()['unclassified']['worlds'][0]
        self.payloads['audit_decisions.json'][finding['review_key']] = {
            'classification': 'Reviewed', 'evidence': 'This cannot override a required runtime domain.',
            'reason_code': 'fixture', 'reviewer': 'fixture', 'date': '2026-12-04', 'fingerprint': finding['fingerprint']}
        self.assertEqual(self.result()['unclassified']['worlds'][0]['id'], world)

    def test_recovery_owner_requires_a_generated_quest_binding(self):
        quest = 'Example.esp:000100'
        self.data['records'][quest] = {'id': quest, 'type': 'QUST'}
        self.payloads['realm_policy.json']['recovery_owners'] = [{'key': 'fixture', 'quest': quest, 'alias': 0}]
        self.assertEqual(self.result()['unclassified']['bindings'][0]['id'], quest)

class BindingPlanFixture(unittest.TestCase):
    def test_native_window_quest_and_door_remain_in_typed_plan(self):
        quest, end, door = ('Example.esp:000100', 'Example.esp:000101', 'Example.esp:000102')
        domain = {'key': 'fixture', 'worlds': [], 'cells': [], 'locations': [], 'quest_owned': False,
                  'classification': 'Conditional', 'checkpoint': None, 'windows': [
                      {'quest': quest, 'start_stages': [10], 'end_quest': end, 'ends': [20],
                       'door': door, 'require_running': False, 'residence_release': False}]}
        policy = {'domains': [domain], 'flag_allowlist': [], 'unproved_fallback': {'enabled': False}}
        table = {'domains': ['fixture'], 'recovery_owners': [], 'checkpoints': []}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'realm_policy.json').write_text(json.dumps(policy), encoding='utf-8')
            with patch.object(build_realm_policy, 'HERE', root), patch.object(build_realm_policy, 'sync', return_value=table):
                plan = build_realm_policy.generate(root / 'generated')
            forms = {row['id']: row['type'] for row in plan['forms']}
            self.assertEqual({key: forms[key] for key in (quest, end, door)},
                             {quest: 'Quest', end: 'Quest', door: 'ObjectReference'})
            source = Path(plan['source']).read_text(encoding='utf-8')
            self.assertIn('Return ESDeathNative.PolicyDomainBlocked(domain)', source)
            self.assertNotIn('.IsLocked()', source)


class ReturnRouteFixture(unittest.TestCase):
    def test_one_way_entry_is_not_a_return_route(self):
        world = 'Example.esp:000100'
        records = {
            'Skyrim.esm:00003C': {'id': 'Skyrim.esm:00003C', 'type': 'WRLD', 'winner': 'Skyrim.esm'},
            world: {'id': world, 'type': 'WRLD', 'winner': 'Example.esp'},
            'Example.esp:000101': {'id': 'Example.esp:000101', 'type': 'CELL', 'world': 'Skyrim.esm:00003C'},
            'Example.esp:000102': {'id': 'Example.esp:000102', 'type': 'CELL', 'world': world}}
        refs = {
            'Example.esp:000201': {'id': 'Example.esp:000201', 'cell': 'Example.esp:000101', 'target': 'Example.esp:000202'},
            'Example.esp:000202': {'id': 'Example.esp:000202', 'cell': 'Example.esp:000102'},
            'Example.esp:000203': {'id': 'Example.esp:000203', 'cell': 'Example.esp:000101'}}
        payloads = {'scan-cache.json': {'records': records, 'plugins': [], 'errors': []}, 'references.json': refs,
                    'transitions.json': [], 'policy.json': {'groups': []}, 'script-evidence.json': [],
                    'script-errors.json': [], 'supplement-errors.json': [], 'script-provider-inventory.json': {}}
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder)
            (output / 'report-notes.md').write_text('# Fixture', encoding='utf-8')
            with patch.object(realm_report, 'OUT', output), patch.object(realm_report, 'load', side_effect=lambda name: payloads[name]), patch('sys.stdout', io.StringIO()):
                realm_report.run()
                row = json.loads((output / 'realms.json').read_text())['worldspaces'][0]
                self.assertEqual(row['classification'], 'Conditional')
                self.assertIsNone(row['route'])
                refs['Example.esp:000204'] = {'id': 'Example.esp:000204', 'cell': 'Example.esp:000102', 'target': 'Example.esp:000203'}
                realm_report.run()
                row = json.loads((output / 'realms.json').read_text())['worldspaces'][0]
                self.assertEqual(row['classification'], 'Returnable')
                self.assertEqual(row['route']['nodes'][0], 'WORLD:' + world)
                self.assertEqual(row['route']['nodes'][-1], 'WORLD:Skyrim.esm:00003C')
                payloads['transitions.json'] = [
                    {'script': 'FixtureScript', 'record': 'Example.esp:000300', 'function': 'CloseGate', 'stage': 30,
                     'method': 'Disable', 'object': {'form': 'Example.esp:000201', 'alias': -1}, 'args': [False]},
                    {'script': 'FixtureScript', 'record': 'Example.esp:000300', 'function': 'OpenGate', 'stage': 40,
                     'method': 'Enable', 'object': {'form': 'Example.esp:000201', 'alias': -1}, 'args': [False]}]
                realm_report.run()
                events = json.loads((output / 'realms.json').read_text())['quest_gate_events']
                self.assertEqual(len(events), 1)
                self.assertEqual(events[0]['start_call']['method'], 'Disable')
                self.assertEqual(events[0]['end_stage_exclusive_candidate'], 40)
                self.assertEqual([call['method'] for call in events[0]['release_calls']], ['Enable'])

    def test_returnable_corridor_does_not_inherit_unrelated_quest_domain(self):
        cells = ['Example.esp:000101', 'Example.esp:000102']
        records = {key: {'id': key, 'type': 'CELL', 'data': '0100', 'winner': 'Example.esp'} for key in cells}
        records['Skyrim.esm:000D74'] = {'id': 'Skyrim.esm:000D74', 'type': 'CELL', 'world': 'Skyrim.esm:00003C'}
        refs = {
            'Example.esp:000201': {'id': 'Example.esp:000201', 'cell': cells[0], 'target': 'Example.esp:000202'},
            'Example.esp:000202': {'id': 'Example.esp:000202', 'cell': cells[1], 'target': 'Example.esp:000201'},
            'Example.esp:000203': {'id': 'Example.esp:000203', 'cell': cells[1], 'target': 'Example.esp:000204'},
            'Example.esp:000204': {'id': 'Example.esp:000204', 'cell': 'Skyrim.esm:000D74'}}
        group = {'key': 'quest-scene', 'name': 'Quest scene', 'classification': 'Conditional',
                 'confidence': 'Fixture', 'entry': 'Fixture', 'return': 'Fixture', 'quest_lock': 'Fixture',
                 'evidence': [], 'cells': [cells[0]]}
        payloads = {'scan-cache.json': {'records': records, 'plugins': [], 'errors': []}, 'references.json': refs,
                    'transitions.json': [], 'policy.json': {'groups': [group]}, 'script-evidence.json': [],
                    'script-errors.json': [], 'supplement-errors.json': [], 'script-provider-inventory.json': {}}
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder)
            (output / 'report-notes.md').write_text('# Fixture', encoding='utf-8')
            with patch.object(realm_report, 'OUT', output), patch.object(realm_report, 'load', side_effect=lambda name: payloads[name]), patch('sys.stdout', io.StringIO()):
                realm_report.run()
            rows = json.loads((output / 'realms.json').read_text())['interiors']
        self.assertEqual([row['id'] for row in rows], [cells[0]])


if __name__ == '__main__':
    unittest.main()
