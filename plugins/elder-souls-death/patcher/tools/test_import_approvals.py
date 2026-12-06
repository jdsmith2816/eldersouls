"""Check that rerunning the migration cannot refresh unchanged source approvals."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import import_approvals as importer


class ApprovalImportTests(unittest.TestCase):
    def test_same_legacy_review_preserves_original_pins_and_portable_fingerprints(self):
        old_hash, new_hash = 'a' * 64, 'b' * 64
        identity = 'Example.esp:000100'
        review_key = 'worlds:' + identity + ':' + old_hash
        policy = {'classification': 'Reviewed baseline', 'evidence': 'Reviewed route', 'reason_code': 'reviewed',
                  'reviewer': 'Fixture', 'date': '2026-12-04', 'fingerprint': old_hash}
        previous = {'kind': 'worlds', 'id': identity, 'legacy_review_key': review_key, 'legacy_fingerprint': old_hash,
                    'policy': policy, 'records': {identity: {'winner': 'Example.esp', 'sha256': old_hash}},
                    'scripts': {}, 'portable_fingerprints': [old_hash]}
        report = {'errors': [], 'incomplete': [], 'findings': [
            {'kind': 'worlds', 'id': identity, 'evidence': {}, 'fingerprint': new_hash}],
            'inventory': {'record_hashes': {identity: {'winner': 'Example.esp', 'raw_sha256': new_hash,
                'source_winner': 'Example.esp', 'source_sha256': new_hash}}, 'script_providers': {}}}
        documents = {
            'report.json': report, 'baseline.json': report, 'previous.json': {'approvals': [previous]},
            'audit_decisions.json': {review_key: policy}, 'reviewed_realms.json': {'baseline_reviews': {}, 'realms': {}},
            'scan-cache.json': {'records': {identity: {'winner': 'Example.esp', 'record_sha256': new_hash}}, 'attachments': {},
                                'plugins': [{'name': 'Example.esp'}]},
            'references.json': {}, 'script-summary.json': [], 'script-overrides.json': {'scripts': []},
            'script-provider-inventory.json': {}, 'realm_policy.json': {}, 'guard_policy.json': {},
            'realm_corrections.json': {}, 'realm-records.json': {}, 'guard-records.json': {}, 'entry-review.json': {}
        }
        candidates = {'unclassified': {'worlds': [{'id': identity, 'review_key': review_key, 'fingerprint': old_hash, 'evidence': {}}]}}
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'approvals.json'
            argv = ['import_approvals.py', '--python', directory, '--report', 'report.json', '--baseline-report', 'baseline.json',
                    '--previous', 'previous.json', '--stage', directory, '--out', str(output)]
            with patch.object(importer, 'load', side_effect=lambda path: documents[Path(path).name]), \
                 patch.object(importer.audit_mods, 'verified_compiled_overrides', return_value={}), \
                 patch.object(importer.audit_mods, 'audit', return_value=candidates), \
                 patch.object(importer.audit_mods, 'OUT'), patch.object(importer.audit_mods, 'load'), \
                 patch('sys.argv', argv), contextlib.redirect_stdout(io.StringIO()):
                importer.main()
            self.assertEqual([previous], json.loads(output.read_text(encoding='utf-8'))['approvals'])


if __name__ == '__main__':
    unittest.main()
