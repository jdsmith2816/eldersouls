"""Keep source normalization separate from approving changed evidence."""
from copy import deepcopy
import unittest

from normalize_approval_sources import normalize, bind_verified_findings


class SourceApprovalMigrationTests(unittest.TestCase):
    def setUp(self):
        self.identity = 'Example.esp:000100'
        self.approval = {'kind': 'worlds', 'id': self.identity, 'legacy_review_key': 'worlds:Example.esp:000100:' + 'a' * 64,
                         'legacy_fingerprint': 'a' * 64, 'policy': {'classification': 'Returnable'},
                         'records': {self.identity: {'winner': 'DynDOLOD.esp', 'sha256': 'b' * 64}},
                         'scripts': {}, 'portable_fingerprints': []}
        self.catalog = {'approvals': [self.approval]}
        self.historical = {'plugins': [{'name': 'Example.esp', 'sha256': 'c' * 64}, {'name': 'DynDOLOD.esp', 'sha256': 'd' * 64}],
                            'inventory': {'record_hashes': {self.identity: {'winner': 'DynDOLOD.esp', 'raw_sha256': 'b' * 64}}}}
        self.current = {'errors': [], 'incomplete': [], 'plugins': [{'name': 'Example.esp', 'sha256': 'c' * 64},
                           {'name': 'DynDOLOD.esp', 'sha256': 'e' * 64}], 'findings': [],
                        'inventory': {'review_generated_plugins': ['DynDOLOD.esm', 'DynDOLOD.esp', 'Occlusion.esp'],
                            'record_hashes': {self.identity: {'source_winner': 'Example.esp', 'source_sha256': 'f' * 64}},
                            'script_providers': {}}}

    def test_generated_pin_migrates_only_to_historically_identical_source(self):
        result, changed = normalize(self.catalog, self.historical, self.current)
        self.assertEqual(changed, 1)
        self.assertEqual({'winner': 'Example.esp', 'sha256': 'f' * 64}, result['approvals'][0]['records'][self.identity])
        self.assertEqual(self.approval['policy'], result['approvals'][0]['policy'])
        self.assertEqual('DynDOLOD.esp', self.approval['records'][self.identity]['winner'])

    def test_changed_source_plugin_cannot_refresh_pins(self):
        self.current['plugins'][0]['sha256'] = '0' * 64
        with self.assertRaises(ValueError):
            normalize(self.catalog, self.historical, self.current)

    def test_unreproduced_original_generated_pin_is_rejected(self):
        self.historical['inventory']['record_hashes'][self.identity]['raw_sha256'] = '0' * 64
        with self.assertRaises(ValueError):
            normalize(self.catalog, self.historical, self.current)

    def test_real_source_pins_are_never_replaced(self):
        self.approval['records'][self.identity] = {'winner': 'Example.esp', 'sha256': '0' * 64}
        result, changed = normalize(self.catalog, self.historical, self.current)
        self.assertEqual(changed, 0)
        self.assertEqual(self.approval, result['approvals'][0])

    def test_unverified_historical_finding_stays_reopened(self):
        self.approval['reopened_fingerprint'] = '0' * 64
        result, _ = normalize(self.catalog, self.historical, self.current)
        bind_verified_findings(result, self.current, {'unclassified': {}}, {'migrations': {}})
        self.assertEqual('0' * 64, result['approvals'][0]['reopened_fingerprint'])

    def test_verified_legacy_lineage_restores_only_exact_current_finding(self):
        self.approval['reopened_fingerprint'] = '0' * 64
        result, _ = normalize(self.catalog, self.historical, self.current)
        candidate = {'id': self.identity, 'fingerprint': '1' * 64}
        migration = {'migrations': {self.approval['legacy_review_key']: {
            'legacy_fingerprint': 'a' * 64, 'fingerprint': '1' * 64}}}
        self.current['findings'] = [{'kind': 'worlds', 'id': self.identity, 'fingerprint': '2' * 64, 'evidence': {}}]
        restored = bind_verified_findings(result, self.current, {'unclassified': {'worlds': [candidate]}}, migration)
        self.assertEqual(restored, 1)
        self.assertNotIn('reopened_fingerprint', result['approvals'][0])
        self.assertEqual(['2' * 64], result['approvals'][0]['portable_fingerprints'])
        wrong = deepcopy(candidate)
        wrong['fingerprint'] = '3' * 64
        unchanged, _ = normalize(self.catalog, self.historical, self.current)
        self.assertEqual(0, bind_verified_findings(unchanged, self.current, {'unclassified': {'worlds': [wrong]}}, migration))
        self.assertIn('reopened_fingerprint', unchanged['approvals'][0])


if __name__ == '__main__':
    unittest.main()
