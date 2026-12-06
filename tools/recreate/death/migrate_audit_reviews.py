"""Replay exact frozen reviews before migrating their source-record fingerprints."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import tempfile
from unittest.mock import patch

import audit_mods
from scan.review import GENERATED_PLUGINS, source_projection
from scan import inventory

HERE = Path(__file__).resolve().parent
ROOT = audit_mods.ROOT


def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def file_sha256(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def non_generated_plugins(cache):
    return [{'name': row['name'], 'sha256': row['sha256']} for row in cache['plugins']
            if row['name'].casefold() not in GENERATED_PLUGINS]


def source_overlay(cache, references, source_cache, source_references, *, allow_loaders=False):
    expected = non_generated_plugins(source_cache)
    expected_names = {row['name'] for row in expected}
    actual_plugins = non_generated_plugins(cache)
    extra = [row for row in cache['plugins']
             if row['name'] not in expected_names and row['name'].casefold() not in GENERATED_PLUGINS]
    for plugin in extra:
        if not allow_loaders or not audit_mods.re.fullmatch(r'Elder Souls - LOD00[1-7]\.esp', plugin['name']):
            raise ValueError(f"Unexpected source plugin: {plugin['name']}")
        raw = (ROOT / plugin['path']).read_bytes()
        if (hashlib.sha256(raw).hexdigest() != plugin['sha256']
                or any(tag != b'TES4' for tag, *_ in inventory.walk(raw))):
            raise ValueError(f"LOD loader has changed or contains records: {plugin['name']}")
    if [row for row in actual_plugins if row['name'] in expected_names] != expected:
        raise ValueError('Non-generated plugin bytes or relative order differ from the source-only capture')
    actual = cache['attachments'] | references | cache['records']
    sources = source_cache['attachments'] | source_references | source_cache['records']
    return {key: sources.get(key) for key, row in actual.items()
            if row.get('winner', '').casefold() in GENERATED_PLUGINS}


def replay(frozen, stage, *, review_records, review_migrations, candidates=None, decisions=None):
    overrides = load(ROOT / '.scratch/death-entry/script-overrides.json')
    summaries = load(frozen / 'script-summary.json')
    compiled = audit_mods.verified_compiled_overrides(stage / 'compiled/compile.json', overrides, summaries,
                                                     load(frozen / 'script-provider-inventory.json'))
    with tempfile.TemporaryDirectory() as directory:
        output = Path(directory)
        def frozen_load(path):
            path = Path(path)
            return load(frozen / path.name if path.parent == output else path)
        with patch.object(audit_mods, 'OUT', output), patch.object(audit_mods, 'load', side_effect=frozen_load):
            result = audit_mods.audit(load(HERE / 'realm_policy.json'), load(HERE / 'guard_policy.json'),
                load(HERE / 'realm_corrections.json'), load(stage / 'generated-source/realm-records.json'),
                load(stage / 'plugin/guard-records.json'), load(HERE / 'audit_decisions.json') if decisions is None else decisions,
                {'review': load(ROOT / 'plugins/elder-souls-death/entry-review.json'), 'overrides': overrides}, compiled,
                review_records=review_records, review_migrations=review_migrations, candidates=candidates)
    result['outputs'] = audit_mods.source_path(frozen)
    return result, compiled


def migrate(decisions, candidates, sources, compiled, *, proof_capture=None):
    identity = {row['compiled']: 'pex-code-sha256:' + row['code'] for row in compiled.values() if row['compiled']}
    identity.update({row['selected_source']: 'pex-script:' + name for name, row in compiled.items()
                     if row['compiled'] and row.get('selected_source')})
    exact = {row['review_key']: row for row in candidates}
    migrations = {}
    unmigrated = {}
    for legacy_key, decision in sorted(decisions.items()):
        candidate = exact.get(legacy_key)
        if not candidate or decision.get('fingerprint') != candidate['fingerprint']:
            unmigrated[legacy_key] = 'No frozen candidate reproduces this exact reviewed fingerprint.'
            continue
        if (not all(decision.get(field) for field in ('classification', 'evidence', 'reason_code', 'reviewer'))
                or not audit_mods.re.fullmatch(r'\d{4}-\d{2}-\d{2}', decision.get('date', ''))):
            unmigrated[legacy_key] = 'The original decision has incomplete review metadata.'
            continue
        content = source_projection(candidate['content'], sources)
        digest = hashlib.sha256(json.dumps(audit_mods.code_identity(content, identity), sort_keys=True).encode()).hexdigest()
        kind, key = candidate['kind'], candidate['id']
        migrations[legacy_key] = {'legacy_fingerprint': candidate['fingerprint'], 'fingerprint': digest,
                                  'review_key': f'{kind}:{key}:{digest}', 'kind': kind, 'id': key}
        if proof_capture is not None:
            migrations[legacy_key]['proof_capture'] = proof_capture
    return migrations, unmigrated


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--frozen', type=Path, required=True)
    parser.add_argument('--source-only', type=Path, required=True)
    parser.add_argument('--current', type=Path, required=True)
    parser.add_argument('--stage', type=Path, required=True)
    parser.add_argument('--out', type=Path, default=HERE / 'audit_review_migrations.json')
    parser.add_argument('--proof', type=Path, required=True, help='Output directory for complete replay reports.')
    args = parser.parse_args(argv)
    decisions = load(HERE / 'audit_decisions.json')
    if any(decisions != load(folder / 'audit_decisions.json') for folder in (args.frozen, args.current)):
        raise ValueError('Frozen decisions differ from the checked-in original reviews')
    source_cache = load(args.source_only / 'scan-cache.json')
    if any(row['name'].casefold() in GENERATED_PLUGINS for row in source_cache['plugins']):
        raise ValueError('The source-only capture still contains generated plugins')
    source_refs = load(args.source_only / 'references.json')
    frozen_cache = load(args.frozen / 'scan-cache.json')
    sources = source_overlay(frozen_cache, load(args.frozen / 'references.json'), source_cache, source_refs)
    candidates = []
    legacy, compiled = replay(args.frozen, args.stage, review_records={}, review_migrations={}, candidates=candidates)
    migrations, unmigrated = migrate(decisions, candidates, sources, compiled,
                                    proof_capture=audit_mods.source_path(args.frozen))
    current_cache = load(args.current / 'scan-cache.json')
    current_sources = source_overlay(current_cache, load(args.current / 'references.json'), source_cache, source_refs,
                                     allow_loaders=True)
    current_candidates = []
    legacy_current, current_compiled = replay(args.current, args.stage, review_records={}, review_migrations={},
                                              candidates=current_candidates)
    current_migrations, _ = migrate(decisions, current_candidates, current_sources, current_compiled,
                                   proof_capture=audit_mods.source_path(args.current))
    for key in list(unmigrated):
        if key in current_migrations:
            migrations[key] = current_migrations[key]
            del unmigrated[key]
    paths = [HERE / 'audit_decisions.json', HERE / 'scan/reviewed_realms.json',
             args.stage / 'compiled/compile.json', ROOT / '.scratch/death-entry/script-overrides.json']
    names = ('scan-cache.json', 'references.json', 'realms.json', 'transitions.json', 'script-summary.json',
             'script-provider-inventory.json', 'script-errors.json', 'supplement-errors.json')
    paths.extend(folder / name for folder in (args.frozen, args.source_only, args.current) for name in names)
    result = {'schema_version': 1, 'fingerprint_version': 'source-records-1',
              'inputs': {audit_mods.source_path(path): file_sha256(path) for path in paths},
              'non_generated_plugins': non_generated_plugins(frozen_cache),
              'migrations': migrations, 'unmigrated': unmigrated}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    args.proof.mkdir(parents=True, exist_ok=True)
    reports = {'legacy-original': legacy, 'legacy-current': legacy_current}
    reports['source-only'], _ = replay(args.source_only, args.stage, review_records={}, review_migrations=migrations)
    reports['current'], _ = replay(args.current, args.stage, review_records=current_sources, review_migrations=migrations)
    reports['current-unapproved'], _ = replay(args.current, args.stage, review_records=current_sources,
                                             review_migrations={}, decisions={})
    for name, report in reports.items():
        (args.proof / (name + '-audit.json')).write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'decisions': len(decisions), 'migrated': len(migrations), 'unmigrated': unmigrated,
                      'reports': {name: {'unclassified_count': report['unclassified_count'],
                                          'explicit_decisions': report['classified'].get('explicit_decisions', 0),
                                          'open': {kind: [{'id': row['id'], 'reason': row['reason'], 'review_key': row['review_key']}
                                                          for row in rows]
                                                   for kind, rows in report['unclassified'].items()}}
                                  for name, report in reports.items() if name in ('source-only', 'current')}}, indent=2))


if __name__ == '__main__':
    main()
