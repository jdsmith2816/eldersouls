"""Export compact parity evidence and explain every open decision on a copied profile."""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / 'tools/recreate/death'))
from audit_mods import identities


def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--comparison', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--python', type=Path, required=True)
    parser.add_argument('--baseline-python', type=Path, required=True)
    parser.add_argument('--snapshot', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    comparison, report = load(args.comparison), load(args.report)
    snapshot = load(args.snapshot)
    python = load(args.python / 'audit.json')
    old_cache = load(args.baseline_python / 'scan-cache.json')
    old_records = old_cache['attachments'] | old_cache['records']
    actual_records = report['inventory']['record_hashes']
    pending = {(kind, finding['id']): finding for kind, rows in python['unclassified'].items() for finding in rows}
    if not comparison['finding_parity'] or len(report['findings']) != len(pending):
        raise ValueError('Cannot publish finding parity without an exact open-decision comparison')
    decisions = []
    for finding in report['findings']:
        key = (finding['kind'], finding['id'])
        legacy = pending[key]
        changed = {}
        reviews = finding['evidence']['reviews']
        for review in reviews:
            for identity, change in review['changes']['records'].items():
                changed[identity] = {'expected': {'winner': change['expected']['Winner'], 'sha256': change['expected']['Sha256']},
                                     'actual': change['actual']}
        for identity in identities(legacy['evidence']):
            old, actual = old_records.get(identity), actual_records.get(identity)
            if old and actual and old.get('record_sha256') != actual.get('raw_sha256'):
                changed.setdefault(identity, {'expected': {'winner': old['winner'], 'sha256': old.get('record_sha256')},
                                              'actual': {'winner': actual['winner'], 'sha256': actual['raw_sha256']}})
        excluded = [identity for identity, change in changed.items()
                    if change['expected']['winner'] in snapshot['excluded_plugins']]
        if not excluded:
            raise ValueError(f'No excluded-provider evidence explains {key}')
        decisions.append({'kind': key[0], 'id': key[1], 'classification': 'scope_reopened_review',
                          'cause': 'Removing the regenerating LOD plugins changes related winning records. The existing approval does not approve these new fingerprints.',
                          'python_fingerprint': legacy['fingerprint'], 'portable_fingerprint': finding['fingerprint'],
                          'legacy_reviews': [{k: review[k] for k in ('legacy_review_key', 'legacy_fingerprint', 'classification')} for review in reviews],
                          'unverified_historical_fingerprint': any(review['changes'].get('reopened_fingerprint') for review in reviews),
                          'changed_records': dict(sorted(changed.items()))})
    differences = []
    for row in comparison['rows']:
        if row['matches']:
            continue
        if row['category'] != 'automatic_door_inventory':
            raise ValueError(f'Unresolved comparison difference: {row}')
        differences.append(row | {'classification': 'inventory_extension',
            'cause': 'The checker inventories all winning automatic XTEL doors; Python reads its supplied candidates. This extra row is not an uncovered-guard finding.'})
    summary = {'schema': 2, 'profile': snapshot['source_profile'], 'excluded_plugins': snapshot['excluded_plugins'],
               'exclusion_reason': snapshot['reason'], 'catalog_sha256': report['catalog_sha256'], 'input_sha256': report['input_sha256'],
               'approval_fingerprint_version': 'esd-approval-1', 'complete_unit_11_parity': False, 'finding_parity': True,
               'python_open_decisions': python['unclassified_count'], 'portable_open_decisions': len(report['findings']),
               'open_decisions_by_kind': dict(sorted(Counter(f['kind'] for f in decisions).items())),
               'unexplained_finding_differences': 0, 'comparison': comparison['summary'],
               'difference_rows': len(differences), 'explained_open_decisions': len(decisions)}
    args.out.mkdir(parents=True, exist_ok=True)
    for name, document in [('release-summary.json', summary), ('release-differences.json', {'schema': 2, 'rows': differences}),
                           ('release-decisions.json', {'schema': 1, 'rows': decisions})]:
        (args.out / name).write_text(json.dumps(document, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f"Finding parity: {len(decisions)} explained open decisions; {len(differences)} additional inventory rows.")


if __name__ == '__main__':
    main()
