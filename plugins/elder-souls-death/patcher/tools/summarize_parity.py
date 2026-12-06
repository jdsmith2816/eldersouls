"""Export exact paired decision parity without treating LOD bytes as source approval pins."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path


def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--comparison', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--python', type=Path, required=True)
    parser.add_argument('--snapshot', type=Path, required=True)
    parser.add_argument('--before-comparison', type=Path)
    parser.add_argument('--prefix', choices=('complete', 'release'), required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    comparison, report = load(args.comparison), load(args.report)
    snapshot = load(args.snapshot)
    python = load(args.python / 'audit.json')
    pending = {(kind, finding['id']): finding for kind, rows in python['unclassified'].items() for finding in rows}
    if (not comparison['finding_parity'] or len(report['findings']) != len(pending)
            or len(pending) != python['unclassified_count']):
        raise ValueError('Cannot publish finding parity without an exact open-decision comparison')
    decisions = []
    for finding in report['findings']:
        key = (finding['kind'], finding['id'])
        legacy = pending[key]
        reviews = finding['evidence'].get('reviews', [])
        changed = {}
        for review in reviews:
            for identity, change in review['changes']['records'].items():
                changed[identity] = {'expected': {'winner': change['expected']['Winner'], 'sha256': change['expected']['Sha256']},
                                     'actual': change['actual']}
        decisions.append({'kind': key[0], 'id': key[1],
            'classification': 'changed_source_review' if changed else 'uncovered_policy',
            'cause': finding['reason'], 'python_reason': legacy['reason'],
            'python_fingerprint': legacy['fingerprint'], 'portable_fingerprint': finding['fingerprint'],
            'legacy_reviews': [{k: review[k] for k in ('legacy_review_key', 'legacy_fingerprint', 'classification')} for review in reviews],
            'unverified_historical_fingerprint': any(review['changes'].get('reopened_fingerprint') for review in reviews),
            'changed_source_records': dict(sorted(changed.items()))})
    differences = []
    for row in comparison['rows']:
        if row['matches']:
            continue
        if row['category'] != 'automatic_door_inventory':
            raise ValueError(f'Unresolved comparison difference: {row}')
        differences.append(row | {'classification': 'inventory_extension',
            'cause': 'The checker inventories all winning automatic XTEL doors; Python reads its supplied candidates. This extra row is not an uncovered-guard finding.'})
    summary = {'schema': 4, 'profile': snapshot['source_profile'], 'excluded_plugins': snapshot['excluded_plugins'],
        'exclusion_reason': snapshot['reason'], 'catalog_sha256': report['catalog_sha256'], 'input_sha256': report['input_sha256'],
        'approval_fingerprint_version': 'esd-approval-1', 'complete_unit_11_parity': False, 'finding_parity': True,
        'source_pin_exclusions': report['inventory']['review_generated_plugins'],
        'python_open_decisions': python['unclassified_count'], 'portable_open_decisions': len(report['findings']),
        'open_decisions_by_kind': dict(sorted(Counter(f['kind'] for f in decisions).items())),
        'unexplained_finding_differences': 0, 'comparison': comparison['summary'],
        'difference_rows': len(differences), 'explained_open_decisions': len(decisions),
        'evidence_sha256': {name: hashlib.sha256(path.read_bytes()).hexdigest() for name, path in
            [('comparison', args.comparison), ('portable_report', args.report), ('python_audit', args.python / 'audit.json')]}}
    if args.before_comparison:
        before = load(args.before_comparison)
        summary['before_source_normalization'] = {name: before[name] for name in
            ('python_open_decisions', 'portable_open_decisions', 'finding_parity')}
    args.out.mkdir(parents=True, exist_ok=True)
    for suffix, document in [('summary', summary), ('differences', {'schema': 2, 'rows': differences}),
                             ('decisions', {'schema': 2, 'rows': decisions})]:
        (args.out / f'{args.prefix}-{suffix}.json').write_text(json.dumps(document, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f'Finding parity: {len(decisions)} open decisions; {len(differences)} additional inventory rows.')


if __name__ == '__main__':
    main()
