"""List death-system integration decisions missing from the selected release load order.

The scan never writes to the instance or launches MO2 or Skyrim. Static call sites
are candidates, not proof that a player can reach a branch or return safely.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from contextlib import closing, redirect_stdout
import hashlib
import json
from pathlib import Path
import re
import sys

from scan import run
from scan.config import ROOT, OUT, MO2, PROFILE, source_path
from scan.papyrus import code_sha256
from scan.player import player_reference
from scan.review import GENERATED_PLUGINS, source_projection
from wjlib import BsaReader

HERE = Path(__file__).resolve().parent
DEATH = re.compile(r'essential|deferredkill|resurrect|nobleedout|nodeath|onenterbleedout|ondeath', re.I)
DEATH_PLUGIN = 'elder souls - death.esp'


def death_owned(key):
    """The death system's own records: its transport and recovery are runtime-tested, not integration decisions."""
    return key.split(':')[0].casefold() == DEATH_PLUGIN


def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def identities(value):
    if isinstance(value, str):
        if re.fullmatch(r'.+\.(?:esm|esp|esl):[0-9A-Fa-f]{6}', value, re.I):
            yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from identities(item)
    elif isinstance(value, list):
        for item in value:
            yield from identities(item)


def code_identity(value, identity):
    """Canonicalize verified PEX code and the default VMAD script status for review fingerprints."""
    if isinstance(value, dict):
        script = 'name' in value and 'properties' in value
        return {key: code_identity(item, identity) for key, item in value.items()
                if not (script and key == 'status' and item == 0)}
    if isinstance(value, list):
        return [code_identity(item, identity) for item in value]
    return identity.get(value, value) if isinstance(value, str) else value


def verified_compiled_overrides(manifest_path, overrides, summaries, providers=None):
    """Return verified builds and whether each required override wins by code hash."""
    manifest_path = Path(manifest_path)
    if not overrides.get('scripts'):
        return {}
    compiled = load(manifest_path)
    override_path = ROOT / '.scratch/death-entry/script-overrides.json'
    override_bytes = override_path.read_bytes()
    if (compiled.get('override_manifest') != override_path.relative_to(ROOT).as_posix()
            or hashlib.sha256(override_bytes).hexdigest() != compiled.get('override_manifest_sha256')
            or json.loads(override_bytes) != overrides):
        raise ValueError('Compiled Death override manifest does not match the reviewed override inputs')
    rows = {row['source']: row for row in compiled['scripts']}
    selected = {script['name'].casefold(): script for script in summaries}
    verified = {}
    for override in overrides['scripts']:
        row = rows.get(override['source'])
        original = override.get('winning_pex_sha256')
        if not original:
            continue
        if not row or row['source_sha256'] != override.get('source_sha256'):
            raise ValueError(f"Missing or stale compiled Death override: {override['source']}")
        source = ROOT / row['source']
        pex = manifest_path.parent / (source.stem + '.pex')
        if override['output'].casefold() != ('Scripts/' + pex.name).casefold():
            raise ValueError(f"Compiled Death override has a different output: {override['source']}")
        if (not source.is_file() or not pex.is_file()
                or hashlib.sha256(source.read_bytes()).hexdigest() != row['source_sha256']):
            raise ValueError(f"Missing or changed Death override source: {override['source']}")
        built = pex.read_bytes()
        if hashlib.sha256(built).hexdigest() != row['pex_sha256']:
            raise ValueError(f"Missing or changed compiled Death override: {pex}")
        code = code_sha256(built)
        script = selected.get(source.stem.casefold())
        provider = (providers or {}).get('scripts/' + source.stem.casefold() + '.pex')
        installed = None
        selected_source = (provider['path'] + ('::' + provider['member'] if provider['member'] else '')
                           if provider else script['source'] if script else None)
        if selected_source:
            path, separator, member = selected_source.partition('::')
            if separator:
                with closing(BsaReader(ROOT / path)) as archive:
                    installed = archive.read(member)
            else:
                installed = (ROOT / path).read_bytes()
        selected_hash = hashlib.sha256(installed).hexdigest() if installed is not None else None
        matches = bool(installed is not None
                       and (not script or selected_hash == script['sha256'])
                       and code_sha256(installed) == code)
        parts = selected_source.replace('\\', '/').split('/') if selected_source else []
        winner = parts[parts.index('mods') + 1] if 'mods' in parts else selected_source
        verified[source.stem.casefold()] = {
            'original': original, 'compiled': selected_hash if matches else None, 'code': code,
            'selected_source': selected_source, 'selected_winner': winner,
            'selected_sha256': selected_hash}
    return verified


def audit(policy, guard, corrections, plan, guard_plan, decisions, entry_evidence=None, compiled_overrides=None,
          *, review_records=None, review_migrations=None, candidates=None):
    """Return grouped findings and coverage, keyed by stable origin form identities."""
    data = load(OUT / 'scan-cache.json')
    records = data['records']
    refs = load(OUT / 'references.json')
    realms = load(OUT / 'realms.json')
    if review_records is None:
        overlay = OUT / 'review-records.json'
        if overlay.exists():
            review_records = load(overlay)
        elif any(row.get('winner', '').casefold() in GENERATED_PLUGINS
                 for rows in (records, refs, data['attachments']) for row in rows.values()):
            raise ValueError('The audit cache lacks source records. Run without --cached.')
        else:
            review_records = {}
    if review_migrations is None:
        review_migrations = load(HERE / 'audit_review_migrations.json')['migrations']
    accepted = dict(decisions)
    for legacy_key, migration in review_migrations.items():
        decision = decisions.get(legacy_key)
        digest = migration['fingerprint']
        key = f"{migration['kind']}:{migration['id']}:{digest}"
        if (decision and decision.get('fingerprint') == migration['legacy_fingerprint']
                and legacy_key == f"{migration['kind']}:{migration['id']}:{migration['legacy_fingerprint']}"
                and migration['review_key'] == key):
            accepted[key] = {**decision, 'fingerprint': digest}
    calls = load(OUT / 'transitions.json')
    script_summaries = load(OUT / 'script-summary.json')
    script_hashes = {script['name'].casefold(): script.get('sha256') for script in script_summaries}
    reviewed_data = load(HERE / 'scan/reviewed_realms.json')
    reviewed = reviewed_data['realms']
    baseline_reviews = reviewed_data.get('baseline_reviews', {})
    compiled_overrides = compiled_overrides or {}
    identity = {row['compiled']: 'pex-code-sha256:' + row['code'] for row in compiled_overrides.values() if row['compiled']}
    identity.update({row['selected_source']: 'pex-script:' + name for name, row in compiled_overrides.items()
                     if row['compiled'] and row.get('selected_source')})
    domains = {domain['key']: domain for domain in policy['domains']}
    permanent_domains = {key for key, domain in domains.items()
                         if domain['classification'] == 'Locked' and not domain.get('windows')}
    by_form = defaultdict(set)
    for domain in domains.values():
        for field in ('worlds', 'cells', 'locations'):
            for key in domain.get(field, []):
                by_form[key].add(domain['key'])
    guarded = set(identities(guard))
    corrected = set(identities(corrections))
    bound = {row['id'] for row in plan['forms']}
    keyword_plan = {row['id']: row for row in guard_plan['keywords']}
    blocked_keywords = {key for key, row in keyword_plan.items() if row['blocked']}
    findings = defaultdict(list)
    seen = set()
    coverage = Counter()
    inventory = {'beds': [], 'dungeon_keywords': [], 'death_owners': []}

    def ancestors(key):
        seen = set()
        while key and key not in seen:
            seen.add(key)
            yield key
            key = records.get(key, {}).get('PNAM')

    def domain_for(key):
        record = records.get(key) or refs.get(key) or {}
        cell = records.get(record.get('cell'), {})
        keys = [key, record.get('world'), record.get('cell'), cell.get('world')]
        keys.extend(ancestors(record.get('XLCN') or cell.get('XLCN')))
        return set().union(*(by_form.get(item, set()) for item in keys))

    def add(kind, key, evidence, suggestion, reason, reviewable=True):
        record = records.get(key) or refs.get(key) or data['attachments'].get(key) or {}
        review = baseline_reviews.get(key)
        related = {item: records.get(item) or refs.get(item) or data['attachments'].get(item)
                   for item in sorted(set(identities([evidence, review])))}
        content = {'record': record, 'evidence': evidence, 'related_records': related, 'review': review,
                   'review_scripts': {name: script_hashes.get(name.casefold()) for name in (review or {}).get('scripts', [])}}
        digest = hashlib.sha256(json.dumps(code_identity(source_projection(content, review_records), identity), sort_keys=True).encode()).hexdigest()
        review_key = f'{kind}:{key}:{digest}'
        if candidates is not None:
            candidates.append({'kind': kind, 'id': key, 'review_key': review_key, 'fingerprint': digest,
                               'content': content})
        if review_key in seen:
            return
        seen.add(review_key)
        decision = accepted.get(review_key)
        if (reviewable and kind not in ('bindings', 'missing_forms', 'corrections', 'scan_errors')
                and decision and decision.get('classification') and decision.get('evidence')
                and decision.get('reason_code') and decision.get('reviewer')
                and re.fullmatch(r'\d{4}-\d{2}-\d{2}', decision.get('date', ''))
                and decision.get('fingerprint') == digest):
            coverage['explicit_decisions'] += 1
            return True
        plugin, _, form = key.partition(':')
        if not re.fullmatch(r'.+\.(esm|esp|esl)', plugin, re.I) or not re.fullmatch(r'[0-9A-Fa-f]{6}', form):
            plugin, form = None, None
        findings[kind].append({'plugin': plugin, 'form_id': form, 'id': key, 'edid': record.get('edid'),
                               'winner': record.get('winner'), 'reason': reason, 'evidence': evidence,
                               'suggested_classification': suggestion, 'review_key': review_key,
                               'fingerprint': digest})

    for name, override in compiled_overrides.items():
        if not override['compiled']:
            winner = override['selected_winner'] or 'no selected provider'
            add('required_script_overrides', 'script:' + name, override,
                'Restore the compiled Death override as the selected winner',
                f'Required Death override is not selected; winning mod: {winner}.', reviewable=False)

    returnable_destinations = {'Skyrim.esm:00003C'}
    realm_rows = {row['id']: row for row in realms['worldspaces'] + realms['interiors']}

    def returnable_space(key):
        record = records.get(key) or refs.get(key) or {}
        return key in returnable_destinations or record.get('world') in returnable_destinations

    for key, previous in reviewed.items():
        if previous['classification'] == 'Returnable' and not previous.get('required_domain'):
            row = realm_rows.get(key, {})
            if row.get('classification') == 'Returnable':
                returnable_destinations.add(key)
    for kind, rows in (('worlds', realms['worldspaces']), ('cells', realms['interiors'])):
        for row in rows:
            key = row['id']
            if records.get(key, {}).get('flags', 0) & 0x20:
                continue
            previous = reviewed.get(key)
            required = previous.get('required_domain') if previous else None
            evidence = {field: row.get(field) for field in ('classification', 'entry', 'return', 'route', 'gate_calls', 'player_teleports', 'confidence')}
            evidence['flags'] = row.get('world_data_flags', row.get('cell_data_flags_hex'))
            if required and required not in domains:
                add(kind, key, evidence, row['classification'], f'Reviewed domain {required} is missing from realm_policy.json.', reviewable=False)
            elif domain_for(key) or key in guarded:
                coverage[kind + '_policy'] += 1
            elif previous and previous['classification'] == 'Returnable' and row['classification'] == 'Returnable':
                coverage[kind + '_reviewed_returnable'] += 1
                returnable_destinations.add(key)
            elif previous and previous.get('nonplayable_or_test'):
                coverage[kind + '_reviewed_nonplayable'] += 1
            elif kind == 'cells' and returnable_space(key) and not row.get('gate_calls') and not row.get('group'):
                coverage['cells_returnable_world_rule'] += 1
            elif row['classification'] == 'Returnable' and row.get('route') and not row.get('gate_calls') and not row.get('group'):
                coverage[kind + '_ordinary_route_rule'] += 1
                returnable_destinations.add(key)
            elif death_owned(key) and all(death_owned(move.get('record') or '')
                                          for move in row.get('player_teleports', []) + row.get('scripted_player_entries', [])):
                coverage[kind + '_death_system'] += 1
            else:
                if add(kind, key, evidence, row['classification'], 'No applicable realm policy or reviewed return route.'):
                    if baseline_reviews.get(key, {}).get('classification') == 'Returnable':
                        returnable_destinations.add(key)

    gates = defaultdict(list)
    for event in realms['quest_gate_events']:
        gates[event['door']].append(event)
    known_doors = defaultdict(list)
    for domain in domains.values():
        for window in domain.get('windows', []):
            if window.get('door'):
                known_doors[window['door']].append(window)
    for key, events in gates.items():
        unmatched = [event for event in events if not any(
            (not window.get('quest') or window['quest'] == event['start_call']['record'])
            and (not window.get('start_stages') or event['start_stage'] in window['start_stages'])
            for window in known_doors[key])]
        if not unmatched:
            coverage['gates_policy'] += 1
        elif all(domain_for(event['source_cell']) & domain_for(event['destination_cell']) & permanent_domains for event in unmatched):
            coverage['gates_resident_domain_rule'] += 1
        elif all(
            returnable_space(event[side])
            and realm_rows.get(event[side], {}).get('route')
            and not any(key in pair for pair in realm_rows[event[side]]['route']['doors'])
            for event in unmatched for side in ('source_cell', 'destination_cell')
        ):
            coverage['gates_alternate_return_rule'] += 1
        else:
            add('gates', key, unmatched, 'Conditional', 'A scripted gate event has no explicit reviewed quest and door decision.')

    resolved_moves = set()
    def move_key(call):
        return tuple(call.get(field) for field in ('script', 'record', 'state', 'function', 'instruction'))

    for row in realms['interiors'] + realms['worldspaces']:
        for move in row.get('player_teleports', []) + row.get('scripted_player_entries', []):
            resolved_moves.add(move_key(move))
            key = move.get('record') or move['target']
            if domain_for(move['target_cell']) or move['target_cell'] in guarded:
                coverage['teleports_policy'] += 1
            elif returnable_space(move['target_cell']) or returnable_space(move.get('target_world')):
                coverage['teleports_reviewed_returnable'] += 1
            elif death_owned(move.get('record') or ''):
                coverage['teleports_death_system'] += 1
            else:
                add('teleports', key, move, 'Review player entry and return branches', 'Player teleport destination has no resident-domain decision.')


    for call in calls:
        if not re.fullmatch('MoveTo|Game.FastTravel', call['method'], re.I):
            continue
        if call['method'].casefold() != 'game.fasttravel' and not player_reference(call['object'], records, activation_arguments=True):
            continue
        if move_key(call) in resolved_moves:
            continue
        if death_owned(call.get('record') or ''):
            coverage['teleports_death_system'] += 1
        else:
            add('teleports', call.get('record') or 'unbound:' + call['script'], call,
                'Resolve the destination and player-triggered precursor', 'Possible player teleport has no resolved playable destination in the realm inventory.')

    reviewed_entries = {row['reference'] for row in entry_evidence['review']['entries']} if entry_evidence else set()
    for key, door in refs.items():
        if not door.get('target') or door.get('flags', 0) & 0x20:
            continue
        target = refs.get(door['target'], {})
        destination_domains = domain_for(target.get('cell')) - domain_for(door.get('cell'))
        if not destination_domains or key in reviewed_entries:
            continue
        if any(re.search(r'debug|test|holding|resource|actorroom', records.get(cell, {}).get('edid') or '', re.I)
               for cell in (door.get('cell'), target.get('cell'))):
            continue
        add('entries', key, {'door': door, 'destination': target, 'domains': sorted(destination_domains)},
            'Review the pre-entry warning and fog shader', 'Possible external door entry has no generated entry decision.')

    owner_quests = {domain.get('owner_quest') for domain in domains.values() if domain.get('quest_owned')}
    recovery_owners = policy.get('recovery_owners', [])
    covered_aliases = {(owner['quest'], owner['alias']) for owner in recovery_owners}
    owner_calls = defaultdict(list)
    for call in calls:
        if DEATH.search(call['method']) and player_reference(call['object'], records):
            owner_calls[call.get('record') or 'unbound:' + call['script']].append(call)
    for script in script_summaries:
        events = [function for function in script['functions'] if function['name'].casefold() == 'onenterbleedout'
                  or function['name'].casefold() == 'ondeath' and any(DEATH.search(call['target']) for function in script['functions'] for call in function['calls'])]
        for binding in script['bindings']:
            alias = binding['binding'].get('alias_attachment', {})
            if events and player_reference(alias, records):
                owner_calls[binding['record']].append({'script': script['name'], 'source': script['source'],
                    'sha256': script.get('sha256'), 'events': events, 'binding': binding})
    for key, evidence in owner_calls.items():
        inventory['death_owners'].append({'id': key, 'calls': evidence})
        aliases = [item['binding']['binding']['alias_attachment'] for item in evidence if item.get('binding')]
        alias_covered = bool(aliases) and all((alias['form'], alias['alias']) in covered_aliases for alias in aliases)
        review = baseline_reviews.get(key, {})
        precursor_covered = (
            any(key in owner.get('precursors', []) for owner in recovery_owners)
            and bool(review.get('precursor_record_sha256'))
            and review['precursor_record_sha256'] == records.get(key, {}).get('record_sha256')
            and all(item.get('sha256') and (
                review.get('precursor_script_sha256', {}).get(item['script']) == item['sha256']
                or (compiled_overrides.get(item['script'].casefold(), {}).get('original')
                    == review.get('precursor_script_sha256', {}).get(item['script'])
                    and compiled_overrides.get(item['script'].casefold(), {}).get('compiled') == item['sha256']))
                for item in evidence))
        if key in owner_quests or death_owned(key):
            coverage['quest_owned_policy'] += 1
        elif alias_covered or precursor_covered:
            coverage['recovery_owners_policy'] += 1
        else:
            add('death_owners', key, evidence, 'Quest-owned recovery or non-player-only exception', 'Review whether these operations own player death or bleedout.')

    for record in records.values():
        edid = record.get('edid') or ''
        if record['type'] == 'KYWD' and edid.casefold().startswith('loctype'):
            inventory['dungeon_keywords'].append(record)
            if record['id'] in keyword_plan and keyword_plan[record['id']]['edid'] == edid:
                coverage['location_keywords_rule'] += 1
            else:
                add('dungeon_keywords', record['id'], record, 'Regenerate and review dungeon checkpoint exclusions', 'Location keyword is absent or changed in the generated guard binding plan.')

    for key, bed in data['refs'].items():
        if bed['base'] not in data['bed_bases'] or bed.get('flags', 0) & 0x20:
            continue
        cell = records.get(bed.get('cell'), {})
        location = records.get(bed.get('location') or cell.get('XLCN'), {})
        keywords = [records.get(item, {}).get('edid') or '' for item in location.get('KWDA', [])]
        owner = bed.get('owner') or cell.get('XOWN')
        evidence = {'bed': bed, 'effective_owner': owner, 'ownership_source': 'reference' if bed.get('owner') else 'cell',
                    'required_rank': bed.get('rank') if bed.get('owner') else cell.get('XRNK'),
                    'location': location.get('id'), 'keywords': keywords,
                    'rule': 'Runtime ownership and required faction rank at sleep start; uninterrupted sleep. Rentals require the rented bed ownership grant.'}
        category = 'player-home' if 'LocTypePlayerHouse' in keywords else 'rentable-inn' if 'LocTypeInn' in keywords else 'ordinary'
        inventory['beds'].append({**bed, 'cell_location': cell.get('XLCN'), 'cell_edid': cell.get('edid'),
                                  'cell_full': cell.get('full'), 'category': category, 'readme_candidate': False, 'evidence': evidence})
        blocked = bool(set(location.get('KWDA', [])) & blocked_keywords) and 'LocTypePlayerHouse' not in keywords
        if blocked:
            coverage['beds_dungeon_excluded'] += 1
        elif owner and owner not in records:
            add('beds', key, evidence, 'Resolve bed owner before permitting checkpoints', 'Effective owner is missing from the winning record inventory.')
        else:
            coverage['beds_runtime_ownership_rule'] += 1

    for key in sorted(set(identities(policy)) | set(identities(guard)) | corrected):
        if key not in records and key not in refs:
            add('missing_forms', key, {'policy_reference': key}, 'Repair stale policy identity', 'Policy refers to a form absent from the selected load order.')
    for row in guard.get('cells', []):
        world = records.get(row['id'], {}).get('world')
        if world:
            add('guard_cells', row['id'], {'cell': row['id'], 'world': world}, 'Remove the cell from guard_policy.json; guard open-world places with a realm domain',
                'UnsafeCells tests the parent cell, which outdoors is a whole grid cell of open world.', reviewable=False)
    expected = set(policy['flag_allowlist'])
    expected.update(owner['quest'] for owner in recovery_owners)
    for domain in domains.values():
        expected.update(identities([domain['worlds'], domain['cells'], domain['locations']]))
        if domain['quest_owned']:
            expected.add(domain['owner_quest'])
        if domain['classification'] == 'Conditional' and not any(window['residence_release'] for window in domain['windows']):
            expected.update(identities(domain['windows']))
        if domain.get('checkpoint') and domain['checkpoint']['enabled']:
            expected.update([domain['checkpoint']['cell'], domain['checkpoint']['reference']])
    for key in sorted(expected - bound):
        add('bindings', key, {'policy_reference': key}, 'Regenerate realm bindings', 'Runtime policy form is absent from the generated realm binding plan.')
    if plan['domains'] != len(domains):
        add('bindings', 'plan:domains', {'policy_domains': len(domains), 'generated_domains': plan['domains']},
            'Regenerate realm bindings', 'Generated domain count differs from the policy.')
    for domain_key, worlds in corrections.get('memory_worlds', {}).items():
        for world in worlds:
            if world not in domains.get(domain_key, {}).get('worlds', []):
                add('corrections', world, {'domain': domain_key, 'corrected_world': world}, 'Apply reviewed memory-world correction',
                    'Corrected memory world is absent from its runtime domain.')
    for world, locations in corrections.get('segment_locations', {}).items():
        domain_key = 'vigilant-segment-' + world.split(':')[1].lower()
        if not set(locations).issubset(domains.get(domain_key, {}).get('locations', [])):
            add('corrections', world, {'domain': domain_key, 'corrected_locations': locations}, 'Apply reviewed segment-location correction',
                'Corrected segment locations are absent from the runtime domain.')
    inventory['ownership_transitions'] = [call for call in calls if re.search(r'owner|rentroom|clearroom|purchasehouse|factionrank|addtofaction', call['method'], re.I)]
    if entry_evidence:
        overrides = []
        for override in entry_evidence['overrides']['scripts']:
            name = Path(override['source']).stem.casefold()
            current = script_hashes.get(name)
            overrides.append({**override, 'selected_pex_sha256': current,
                              'matches_reviewed_pex': bool(current and current == override.get('winning_pex_sha256')),
                              'matches_compiled_override': bool(compiled_overrides.get(name, {}).get('compiled'))})
        inventory['entry_precursors'] = {'reviewed_entries': entry_evidence['review']['entries'], 'script_overrides': overrides,
            'qualification': 'Hand-reviewed precursor implementations supplement local caller chains. Cross-script inference is not exhaustive. Compare the selected PEX hashes before reusing a review.'}
    errors = data['errors'] + load(OUT / 'script-errors.json') + load(OUT / 'supplement-errors.json')
    for index, error in enumerate(errors):
        add('scan_errors', error.get('record') or f'scan:{index}', error, 'Repair scanner or inspect unsupported input', 'A parser error prevents complete classification.')
    (OUT / 'inventory.json').write_text(json.dumps(inventory, ensure_ascii=False, indent=2), encoding='utf-8')
    return {'schema_version': 1, 'instance': source_path(MO2), 'profile': PROFILE,
            'scope': 'Winning active records and PEX providers; static evidence is not runtime reachability proof.',
            'classified': dict(sorted(coverage.items())), 'unclassified_count': sum(map(len, findings.values())),
            'unclassified': dict(sorted(findings.items())), 'outputs': source_path(OUT)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--json', action='store_true', help='Print only the machine-readable audit result to stdout. Scan progress goes to stderr.')
    parser.add_argument('--cached', action='store_true', help='Reclassify the last scan after verifying the selected instance inputs have not changed.')
    parser.add_argument('--policy', type=Path, default=HERE / 'realm_policy.json', help='Realm policy to compare; its existing schema is unchanged.')
    parser.add_argument('--guard-policy', type=Path, default=HERE / 'guard_policy.json')
    parser.add_argument('--corrections', type=Path, default=HERE / 'realm_corrections.json')
    parser.add_argument('--stage', type=Path, required=True,
                        help='Installed Death build stage whose generated realm and guard binding plans and compile manifest to audit against.')
    parser.add_argument('--decisions', type=Path, default=HERE / 'audit_decisions.json', help='Reviewed non-runtime exceptions, keyed by the reported review_key.')
    args = parser.parse_args(argv)
    try:
        with redirect_stdout(sys.stderr):
            run(args.cached)
        entry_evidence = {'review': load(ROOT / 'plugins/elder-souls-death/entry-review.json'),
                          'overrides': load(ROOT / '.scratch/death-entry/script-overrides.json')}
        compiled_overrides = verified_compiled_overrides(args.stage / 'compiled/compile.json', entry_evidence['overrides'],
                                                         load(OUT / 'script-summary.json'), load(OUT / 'script-provider-inventory.json'))
        result = audit(load(args.policy), load(args.guard_policy), load(args.corrections),
                       load(args.stage / 'generated-source/realm-records.json'), load(args.stage / 'plugin/guard-records.json'),
                       load(args.decisions), entry_evidence, compiled_overrides)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(2, f'Audit failed: {error}\n')
    (OUT / 'audit.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"Death integration audit: {result['unclassified_count']} unclassified items in {result['instance']} / {PROFILE}.")
        for kind, rows in result['unclassified'].items():
            print(f'\n{kind} ({len(rows)})')
            for row in rows:
                print(f"  {row['id']} {row['edid'] or ''}: {row['reason']} Suggested: {row['suggested_classification']}")
                print('    Evidence: ' + json.dumps(row['evidence'], ensure_ascii=False))
        print(f'\nFull evidence and inventories: {source_path(OUT)}')
    return 1 if result['unclassified_count'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
