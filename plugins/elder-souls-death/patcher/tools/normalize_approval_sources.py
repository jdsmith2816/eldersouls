"""Normalize generated-provider approval pins using a hash-verified historical capture."""
from __future__ import annotations

import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path


def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def normalize(catalog, historical, current):
    if current['errors'] or current['incomplete']:
        raise ValueError('Cannot normalize approval pins from incomplete input')
    generated = {name.casefold() for name in current['inventory']['review_generated_plugins']}
    original = {row['name'].casefold(): row['sha256'] for row in historical['plugins']}
    selected = {row['name'].casefold(): row['sha256'] for row in current['plugins']}
    sources = {name: digest for name, digest in original.items() if name not in generated}
    if any(selected.get(name) != digest for name, digest in sources.items()):
        raise ValueError('Historical source plugin bytes changed; normalization cannot refresh approvals')
    old_order = [row['name'].casefold() for row in historical['plugins'] if row['name'].casefold() in sources]
    new_order = [row['name'].casefold() for row in current['plugins'] if row['name'].casefold() in sources]
    if old_order != new_order:
        raise ValueError('Historical source plugin order changed')
    old_records = historical['inventory']['record_hashes']
    records = current['inventory']['record_hashes']
    result = deepcopy(catalog)
    changed = 0
    for approval in result['approvals']:
        for identity, pin in approval['records'].items():
            if (pin['winner'] or '').casefold() not in generated:
                continue
            old = old_records.get(identity)
            if not old or old['winner'].casefold() != pin['winner'].casefold() or old['raw_sha256'] != pin['sha256']:
                raise ValueError(f'Historical pin cannot be reproduced: {identity}')
            source = records.get(identity)
            if not source or not source['source_winner'] or source['source_winner'].casefold() not in sources:
                raise ValueError(f'No historically verified source beneath generated pin: {identity}')
            pin.update(winner=source['source_winner'], sha256=source['source_sha256'])
            changed += 1
    return result, changed


def bind_verified_findings(catalog, report, candidates, migration):
    verified = migration['migrations']
    providers = {path.casefold(): stack for path, stack in report['inventory']['script_providers'].items()}
    by_origin = {}
    for kind, findings in candidates['unclassified'].items():
        for finding in findings:
            by_origin.setdefault((kind, finding['id']), []).append(finding)
    restored = 0
    for approval in catalog['approvals']:
        proof = verified.get(approval['legacy_review_key'])
        if not proof:
            continue
        if proof['legacy_fingerprint'] != approval['legacy_fingerprint']:
            raise ValueError('Legacy approval fingerprint changed during normalization')
        matched = [finding for finding in by_origin.get((approval['kind'], approval['id']), [])
                   if finding['fingerprint'] == proof['fingerprint']]
        if not matched:
            continue
        for identity, pin in approval['records'].items():
            source = report['inventory']['record_hashes'].get(identity, {})
            if (source.get('source_winner'), source.get('source_sha256')) != (pin['winner'], pin['sha256']):
                raise ValueError(f'Verified finding has a changed source pin: {identity}')
        for path, pin in approval['scripts'].items():
            selected = providers.get(path.casefold(), [])
            if not selected or (selected[-1]['sha256'] != pin['sha256']
                                and (not pin['code_sha256'] or selected[-1]['code_sha256'] != pin['code_sha256'])):
                raise ValueError(f'Verified finding has a changed script pin: {path}')
        fingerprints = set(approval['portable_fingerprints'])
        for finding in report['findings']:
            if (finding['kind'], finding['id']) != (approval['kind'], approval['id']):
                continue
            route = approval.get('route')
            call = finding['evidence'].get('call')
            if route and (not call or [str(value).casefold() for value in route]
                          != [str(call[field]).casefold() for field in ('Script', 'State', 'Function', 'Instruction')]):
                continue
            fingerprints.add(finding['fingerprint'])
        approval['portable_fingerprints'] = sorted(fingerprints)
        if approval.pop('reopened_fingerprint', None):
            restored += 1
    return restored


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--catalog', type=Path, required=True)
    parser.add_argument('--historical-report', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True, help='Source-normalized unapproved portable capture.')
    parser.add_argument('--python-candidates', type=Path, required=True)
    parser.add_argument('--python-migration', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    report = load(args.report)
    catalog, changed = normalize(load(args.catalog), load(args.historical_report), report)
    restored = bind_verified_findings(catalog, report, load(args.python_candidates), load(args.python_migration))
    catalog['source_normalization'] = {
        'historical_report_sha256': hashlib.sha256(args.historical_report.read_bytes()).hexdigest(),
        'python_migration_sha256': hashlib.sha256(args.python_migration.read_bytes()).hexdigest(),
        'generated_plugins': report['inventory']['review_generated_plugins'],
        'rule': 'Pins and portable fingerprints use the winning source beneath generated LOD. Runtime behavior uses actual winners.'}
    args.out.write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f'Normalized {changed} generated record pins; restored {restored} verified historical findings.')


if __name__ == '__main__':
    main()
