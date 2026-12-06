"""Migrate verified Python reviews to portable evidence pins, without approving new evidence."""
from __future__ import annotations

import argparse
from collections import defaultdict
from contextlib import redirect_stdout
import hashlib
import json
from pathlib import Path
import re
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / 'tools/recreate/death'))
import audit_mods
from scan import inventory


def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--python', type=Path, required=True, help='Frozen complete-profile Python evidence with its original approvals.')
    parser.add_argument('--report', type=Path, required=True, help='Unapproved portable report with matching record and script bytes.')
    parser.add_argument('--baseline-report', type=Path, required=True, help='Complete-profile portable report for origins omitted from the Python inventory.')
    parser.add_argument('--stage', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--previous', type=Path, help='Preserve prior pins for reviews absent from this capture; never refresh a stale review.')
    parser.add_argument('--history-only', action='store_true', help='Export historical exact-fingerprint decisions before the initial scoped baseline migration.')
    args = parser.parse_args()
    frozen = args.python.resolve()
    report = load(args.report)
    if report['errors'] or report['incomplete']:
        raise ValueError('Cannot migrate from an incomplete portable capture')
    reviewed_path = ROOT / 'tools/recreate/death/scan/reviewed_realms.json'
    decisions = load(frozen / 'audit_decisions.json')
    if decisions != load(ROOT / 'tools/recreate/death/audit_decisions.json'):
        raise ValueError('Frozen approvals differ from the checked-in policy source')
    reviewed = load(reviewed_path)
    cache = load(frozen / 'scan-cache.json')
    records = cache['attachments'] | load(frozen / 'references.json') | cache['records']
    original_hashes = load(args.baseline_report)['inventory']['record_hashes']
    raw_plugins = {}
    canonical = {p['name'].casefold(): p['name'] for p in cache['plugins']}
    by_plugin = {p['name'].casefold(): p for p in cache['plugins']}

    def original_pin(identity):
        record = records.get(identity)
        original = original_hashes.get(identity)
        if original:
            return {'winner': original['source_winner'], 'sha256': original['source_sha256']}
        if identity.startswith('unbound:'):
            return {'winner': None, 'sha256': None}
        winner = (record or {}).get('winner') or identity.rsplit(':', 1)[0]
        if winner.casefold() in {name.casefold() for name in report['inventory']['review_generated_plugins']}:
            raise ValueError(f'Capture the source record beneath the generated winner: {identity}')
        if winner.casefold() not in raw_plugins:
            plugin = by_plugin[winner.casefold()]
            data = (ROOT / plugin['path']).read_bytes()
            if hashlib.sha256(data).hexdigest() != plugin['sha256']:
                raise ValueError(f'Original plugin bytes are unavailable: {winner}')
            resolve = inventory.resolver(plugin, canonical)
            raw_plugins[winner.casefold()] = {resolve(int.from_bytes(raw[12:16], 'little')): hashlib.sha256(raw).hexdigest()
                                            for _, raw, _, _ in inventory.walk(data)}
        digest = raw_plugins[winner.casefold()].get(identity)
        return {'winner': winner if digest else None, 'sha256': digest}
    summaries = load(frozen / 'script-summary.json')
    scripts = {s['name'].casefold(): s for s in summaries}
    overrides = load(ROOT / '.scratch/death-entry/script-overrides.json')
    compiled = audit_mods.verified_compiled_overrides(args.stage / 'compiled/compile.json', overrides, summaries,
                                                    load(frozen / 'script-provider-inventory.json'))
    with tempfile.TemporaryDirectory() as directory:
        output = Path(directory)
        audit_mods.OUT = output
        audit_mods.load = lambda path: load(frozen / Path(path).name if Path(path).parent == output else path)
        with redirect_stdout(sys.stderr):
            candidates = audit_mods.audit(load(ROOT / 'tools/recreate/death/realm_policy.json'),
                load(ROOT / 'tools/recreate/death/guard_policy.json'), load(ROOT / 'tools/recreate/death/realm_corrections.json'),
                load(args.stage / 'generated-source/realm-records.json'), load(args.stage / 'plugin/guard-records.json'), {},
                {'review': load(ROOT / 'plugins/elder-souls-death/entry-review.json'), 'overrides': overrides}, compiled,
                review_records={}, review_migrations={})

    portable = defaultdict(list)
    for finding in report['findings']:
        portable[(finding['kind'], finding['id'])].append(finding)
    providers = {Path(k.replace('\\', '/')).stem.casefold(): v[-1]
                 for k, v in report['inventory']['script_providers'].items()}

    def pins(key, evidence, review):
        identities = sorted(set(audit_mods.identities([evidence, review])) | {key})
        record_pins = {identity: original_pin(identity) for identity in identities
                       if identity.split(':', 1)[0].casefold() in by_plugin or identity.startswith('unbound:')}
        names = set((review or {}).get('scripts', []))
        def visit(value):
            if isinstance(value, dict):
                if value.get('script'):
                    names.add(value['script'])
                for child in value.values():
                    visit(child)
            elif isinstance(value, list):
                for child in value:
                    visit(child)
        visit(evidence)
        script_pins = {}
        for name in sorted(names, key=str.casefold):
            old = scripts.get(name.casefold(), {}).get('sha256')
            selected = providers.get(name.casefold())
            if not selected or selected['sha256'] != old:
                raise ValueError(f'Portable script differs from approved input: {name}')
            script_pins['Scripts/' + name + '.pex'] = {'sha256': old, 'code_sha256':
                compiled.get(name.casefold(), {}).get('code') if compiled.get(name.casefold(), {}).get('compiled') else None}
        return record_pins, script_pins

    rows = []
    matched_portable = set()
    for kind, findings in candidates['unclassified'].items():
        for finding in findings:
            decision = decisions.get(finding['review_key'])
            if not decision or any(not decision.get(field) for field in ('classification', 'evidence', 'reason_code', 'reviewer')):
                continue
            if decision.get('fingerprint') != finding['fingerprint'] or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', decision.get('date', '')):
                continue
            key = finding['id']
            record_pins, script_pins = pins(key, finding['evidence'], reviewed['baseline_reviews'].get(key))
            fingerprints = []
            for new in portable[(kind, key)]:
                call = new['evidence'].get('call')
                old = finding['evidence']
                if call and (not isinstance(old, dict) or any(str(call[field]).casefold() != str(old[field.lower()]).casefold()
                            for field in ('Script', 'State', 'Function', 'Instruction'))):
                    continue
                if any(report['inventory']['record_hashes'].get(identity, {}).get('source_sha256') != pin['sha256']
                       for identity, pin in record_pins.items() if identity == key):
                    raise ValueError(f'Portable origin differs from approved input: {key}')
                fingerprints.append(new['fingerprint'])
                matched_portable.add(new['fingerprint'])
            rows.append({'kind': kind, 'id': key, 'legacy_review_key': finding['review_key'],
                         'legacy_fingerprint': finding['fingerprint'], 'policy': decision,
                         'route': [finding['evidence'].get(field) for field in ('script', 'state', 'function', 'instruction')]
                                  if isinstance(finding['evidence'], dict) and 'script' in finding['evidence'] else None,
                         'records': record_pins, 'scripts': script_pins, 'portable_fingerprints': sorted(fingerprints)})

    for key, review in reviewed['realms'].items():
        if args.history_only:
            continue
        if review.get('required_domain') or not (review.get('classification') == 'Returnable' or review.get('nonplayable_or_test')) or key not in records:
            continue
        record_pins, script_pins = pins(key, {}, review)
        rows.append({'kind': 'realm', 'id': key, 'legacy_review_key': 'reviewed_realms:' + key,
                     'legacy_fingerprint': hashlib.sha256(json.dumps(review, sort_keys=True).encode()).hexdigest(),
                     'policy': review, 'records': record_pins, 'scripts': script_pins, 'portable_fingerprints': []})
    if args.previous:
        previous = load(args.previous)['approvals']
        def identity(row):
            return row['kind'], row['id'], json.dumps(row.get('route'), sort_keys=True)
        prior_by_key = {row['legacy_review_key']: row for row in previous}
        rows = [prior_by_key[row['legacy_review_key']] if row['legacy_review_key'] in prior_by_key
                and row['legacy_fingerprint'] == prior_by_key[row['legacy_review_key']]['legacy_fingerprint'] else row for row in rows]
        current_keys = {identity(row) for row in rows}
        rows.extend(row for row in previous if identity(row) not in current_keys)
        registered = {(row['kind'], row['id']) for row in rows}
        for kind, findings in candidates['unclassified'].items():
            for finding in findings:
                if (kind, finding['id']) in registered:
                    continue
                prior = [(key, policy) for key, policy in decisions.items() if key.startswith(kind + ':' + finding['id'] + ':')]
                if not prior:
                    continue
                record_pins, script_pins = pins(finding['id'], finding['evidence'], reviewed['baseline_reviews'].get(finding['id']))
                for key, policy in prior:
                    rows.append({'kind': kind, 'id': finding['id'], 'legacy_review_key': key,
                                 'legacy_fingerprint': policy['fingerprint'], 'policy': policy,
                                 'reopened_fingerprint': finding['fingerprint'], 'records': record_pins,
                                 'scripts': script_pins, 'portable_fingerprints': []})
    result = {'schema': 1, 'fingerprint_version': 'esd-approval-1',
              'migration': 'Explicit migration of existing Python policy. No discovered evidence is approved by this tool.',
              'sources': {str(path.relative_to(ROOT)).replace('\\', '/'): hashlib.sha256(path.read_bytes()).hexdigest()
                          for path in (ROOT / 'tools/recreate/death/audit_decisions.json', reviewed_path)},
              'approvals': sorted(rows, key=lambda row: (row['kind'], row['id'], row['legacy_review_key']))}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f"Migrated {len(rows)} reviews; matched {len(matched_portable)} portable findings.")


if __name__ == '__main__':
    main()
