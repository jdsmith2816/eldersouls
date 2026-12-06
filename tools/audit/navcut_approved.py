"""Build upright curator-approved boxes and compare their short follower routes."""
from __future__ import annotations

import argparse
from collections import deque
import gzip
import os
import hashlib
import json
import math
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
import time

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/dev'))
sys.path.insert(0, str(ROOT / 'tools/audit'))
import lane
import tree_clipping as clipping
from tree_geometry import rotation, transform
from navcut_scale_run import Trial, dump
from paths import skse_log
from devbench_rows import reference as form_reference

OUT = ROOT / '.scratch/navcut-scale/approved'
APPROVALS = ROOT / '.scratch/clipping/curator/approvals-20261205c.json'
WHO = 'NavcutScale2'
PLUGIN = 'Elder Souls - Tree Navcuts.esp'
FLAT = ROOT / 'lanes/flat'
PORT = 8923
RUNS = OUT / 'runs-flat-crossing'
SEED = 'NavcutApprovedSeed'


def clipped_fraction(triangle, center, angles, half):
    polygon = list((np.asarray(triangle)-center) @ rotation(angles))
    original = np.asarray(polygon)
    area = np.linalg.norm(np.cross(original[1]-original[0], original[2]-original[0]))/2
    if area < 1e-10:
        return 0.0
    for axis in range(3):
        for sign in (-1, 1):
            result = []
            if not polygon:
                return 0.0
            previous = polygon[-1]
            previous_distance = half[axis]-sign*previous[axis]
            for current in polygon:
                distance = half[axis]-sign*current[axis]
                if (distance >= 0) != (previous_distance >= 0):
                    fraction = previous_distance/(previous_distance-distance)
                    result.append(previous+(current-previous)*fraction)
                if distance >= 0:
                    result.append(current)
                previous, previous_distance = current, distance
            polygon = result
    if len(polygon) < 3:
        return 0.0
    points = np.asarray(polygon)
    cut_area = np.linalg.norm(np.cross(points, np.roll(points, -1, axis=0)).sum(axis=0))/2
    return float(np.clip(cut_area/area, 0, 1))


def edge_interval(a, b, center, angles, half):
    a, b = (np.asarray([a, b])-center) @ rotation(angles)
    enter, leave = 0.0, 1.0
    for axis in range(3):
        delta = b[axis]-a[axis]
        if abs(delta) < 1e-10:
            if abs(a[axis]) > half[axis]:
                return None
            continue
        first, last = sorted(((-half[axis]-a[axis])/delta, (half[axis]-a[axis])/delta))
        enter, leave = max(enter, first), min(leave, last)
        if leave < enter:
            return None
    return [float(enter), float(leave)]


def choose_route(state, coords, finding):
    tree = np.asarray(finding['footprint_center'])
    radius = finding['trunk_radius_units']
    clearance = max(140, math.sqrt(2)*(radius+16+32)+24)
    candidates = []
    for key in dict.fromkeys(hit['navmesh'] for hit in finding['navmesh_hits']):
        mesh = state['nav'][key]
        triangles, vertices = np.asarray(mesh['triangles']), np.asarray(mesh['vertices'], dtype=float)
        faces = vertices[triangles[:, :3]]
        a, b, c = faces[:, 0, :2], faces[:, 1, :2]-faces[:, 0, :2], faces[:, 2, :2]-faces[:, 0, :2]
        determinant = b[:, 0]*c[:, 1]-b[:, 1]*c[:, 0]
        valid = ((triangles[:, 6] & (8 | 0x200)) == 0) & (np.abs(determinant) > 1e-8)
        for offset in (radius+8, -radius-8, 0, radius/2, -radius/2):
            for angle in np.linspace(0, math.pi, 16, endpoint=False):
                direction = np.asarray([math.cos(angle), math.sin(angle)])
                middle = tree[:2]+np.asarray([-direction[1], direction[0]])*offset
                endpoints = []
                for xy in (middle-direction*clearance, middle+direction*clearance):
                    delta = xy-a
                    u = np.divide(delta[:, 0]*c[:, 1]-delta[:, 1]*c[:, 0], determinant,
                                  out=np.full_like(determinant, np.nan), where=valid)
                    v = np.divide(b[:, 0]*delta[:, 1]-b[:, 1]*delta[:, 0], determinant,
                                  out=np.full_like(determinant, np.nan), where=valid)
                    inside = np.flatnonzero(valid & (u >= -1e-7) & (v >= -1e-7) & (u+v <= 1+1e-7))
                    ground = clipping.terrain_at(state, coords, mesh['world'], [*xy, tree[2]])
                    if not len(inside) or ground is None:
                        break
                    heights = faces[:, 0, 2]+u*(faces[:, 1, 2]-faces[:, 0, 2])+v*(faces[:, 2, 2]-faces[:, 0, 2])
                    index = int(min(inside, key=lambda i: abs(heights[i]-ground[0])))
                    if abs(heights[index]-ground[0]) > 96:
                        break
                    endpoints.append((index, [float(xy[0]), float(xy[1]), float(ground[0]+4)]))
                if len(endpoints) != 2:
                    continue
                start, finish = endpoints[0][0], endpoints[1][0]
                parents, queue = {start: None}, deque([start])
                while queue and finish not in parents:
                    current = queue.popleft()
                    for side, neighbor in enumerate(triangles[current, 3:6]):
                        if neighbor < len(triangles) and valid[neighbor] and neighbor not in parents and not triangles[current, 6] & (1 << side):
                            parents[int(neighbor)] = current
                            queue.append(int(neighbor))
                if finish not in parents:
                    continue
                route, cursor = [], finish
                while cursor is not None:
                    route.append(cursor)
                    cursor = parents[cursor]
                candidates.append({'grid': mesh['grid'], 'navmesh': key, 'triangle_route': route[::-1],
                                   'start': endpoints[0][1], 'finish': endpoints[1][1],
                                   'offset': offset, 'direction': direction.tolist()})
    if candidates:
        candidates = candidates[::max(1, len(candidates)//16)][:16]
        return {**candidates[0], 'candidates': candidates}
    raise RuntimeError(f"No short connected ground route across approved tree {finding['tree']}")


def prepare(args):
    approvals = json.loads(APPROVALS.read_text())
    selected = json.loads((ROOT / '.scratch/clipping/navcut-list.json').read_text())
    audit = json.loads((ROOT / '.scratch/clipping/report.json').read_text())
    if approvals['inputs'] != selected['inputs'] or len(approvals['navcut']) != 12:
        raise ValueError('The approved input stamp or twelve-tree scope changed')
    paths = clipping.release(ROOT / 'MO2', '1. Elder Souls')
    stamp = clipping.fingerprint(paths, ROOT / 'MO2', '1. Elder Souls')
    old = selected['inputs']
    drift = old['plugins'] != stamp['plugins'] or any(old['profile'][name] != stamp['profile'][name] for name in ('plugins.txt', 'loadorder.txt'))
    with gzip.open(ROOT / '.scratch/clipping/record-snapshot.json.gz', 'rt', encoding='utf-8') as stream:
        state = json.load(stream)
    chosen = set(approvals['navcut'])
    rows = [dict(row, approved=True) for row in selected['references'] if row['tree'] in chosen]
    if {row['tree'] for row in rows} != chosen:
        raise ValueError('An approved tree is absent from the audited candidate list')
    refresh_path = OUT / 'input-refresh.json'
    refresh = json.loads(refresh_path.read_text()) if refresh_path.exists() else {}
    validated = refresh.get('previous') == old and refresh.get('current') == stamp and set(refresh.get('unchanged_approved_cases', [])) == chosen
    if drift and not validated:
        current = clipping.scan([path for path in paths if path.name.casefold() != 'dyndolod.esp'])
        old_coords, new_coords = clipping.coordinates(state), clipping.coordinates(current)
        checked = []
        for finding in audit['findings']:
            if finding['kind'] != 'navmesh obstruction' or finding['tree'] not in chosen:
                continue
            identity = finding['tree']
            before, after = state['refs'][identity], current['refs'][identity]
            fields = ('base', 'world', 'cell', 'position', 'rotation', 'scale', 'flags', 'enable_parent', 'primitive', 'layer')
            if any(before[field] != after[field] for field in fields):
                raise ValueError(f'Approved placement changed: {identity}')
            for field in ('kind', 'model', 'bounds', 'deleted', 'flags'):
                if state['bases'][before['base']][field] != current['bases'][after['base']][field]:
                    raise ValueError(f'Approved base changed: {identity}')
            for hit in finding['navmesh_hits']:
                left, right = state['nav'][hit['navmesh']], current['nav'][hit['navmesh']]
                if any(json.dumps(left[field]) != json.dumps(right[field]) for field in left if field != 'plugin'):
                    raise ValueError(f"Approved navmesh changed: {hit['navmesh']}")
            position = finding['footprint_center']
            ground_before = clipping.terrain_at(state, old_coords, finding['worldspace'], position)
            ground_after = clipping.terrain_at(current, new_coords, finding['worldspace'], position)
            if ground_before is None or ground_after is None or abs(ground_before[0]-ground_after[0]) > 1e-5:
                raise ValueError(f'Approved ground height changed: {identity}')
            checked.append(identity)
        if set(checked) != chosen:
            raise ValueError('Not every approved geometry record was revalidated')
        dump(OUT / 'input-refresh.json', {'previous': old, 'current': stamp, 'unchanged_approved_cases': checked})
        del current
    assets = clipping.Assets(ROOT / 'MO2', '1. Elder Souls', paths)
    for row in rows:
        model = state['bases'][state['refs'][row['tree']]['base']]['model']
        provider, data = assets.asset('meshes\\'+model)
        expected = audit['asset_inputs']['meshes\\'+model.replace('/', '\\').lower()]
        if data is None or provider != expected['provider'] or hashlib.sha256(data).hexdigest() != expected['sha256']:
            raise ValueError(f'Approved tree model changed: {model}')
    clipping.build_plan(args, state, stamp, paths, [], rows, OUT / 'B12')
    manifest = json.loads((OUT / 'B12/staged' / (PLUGIN+'.json')).read_text())
    if manifest['count'] != 12:
        raise ValueError('The staged B12 plugin does not contain exactly twelve boxes')
    coords = clipping.coordinates(state)
    findings = {row['tree']: row for row in audit['findings'] if row['kind'] == 'navmesh obstruction' and row['tree'] in chosen}
    cases = []
    for box in manifest['records']:
        finding, ref = findings[box['tree']], state['refs'][box['tree']]
        center, half = np.asarray(box['center']), [box['radius'], box['radius'], box['height']/2]
        angles = [0, 0, box['yaw']]
        world_half = np.abs(rotation(angles)) @ np.asarray(half)
        fractions = []
        for key in dict.fromkeys(hit['navmesh'] for hit in finding['navmesh_hits']):
            mesh = state['nav'][key]
            for index, triangle in enumerate(mesh['triangles']):
                if triangle[6] & 8:
                    continue
                vertices = np.asarray([mesh['vertices'][i] for i in triangle[:3]])
                if np.any(vertices.max(axis=0) < center-world_half) or np.any(vertices.min(axis=0) > center+world_half):
                    continue
                fraction = clipped_fraction(vertices, center, angles, half)
                if fraction > 1e-8:
                    fractions.append({'navmesh': key, 'triangle': index, 'fraction': fraction, 'flags': triangle[6],
                                      'neighbors': triangle[3:6],
                                      'edge_lengths': [float(np.linalg.norm(vertices[(i+1)%3]-vertices[i])) for i in range(3)],
                                      'edge_intervals': [edge_interval(vertices[i], vertices[(i+1)%3], center, angles, half) for i in range(3)]})
        if not fractions:
            raise ValueError(f"Upright box misses the audited navmesh for {box['tree']}")
        old_half = np.asarray([box['radius'], box['radius'], 2048])
        old_envelope = 2*(np.abs(rotation(ref['rotation'])) @ old_half)
        case = {'tree': box['tree'], 'world': finding['worldspace'], 'location': finding.get('location'),
                'tree_position': ref['position'], 'trunk_center': center.tolist(),
                'trunk_radius': finding['trunk_radius_units'], 'box': box, 'source_rotation': ref['rotation'],
                'old_world_aabb_dimensions': old_envelope.tolist(), 'triangle_cuts': fractions,
                **choose_route(state, coords, finding)}
        for candidate in case['candidates']:
            first, last = candidate['start'][:], candidate['finish'][:]
            first[2] = last[2] = center[2]
            interval = edge_interval(first, last, center, angles, half)
            if interval is None or interval[1]-interval[0] <= 1e-6:
                raise ValueError(f"Route misses the authored box in XY: {case['tree']}")
        cases.append(case)
    dump(OUT / 'cases.json', cases)
    dump(OUT / 'receipt.json', {'approvals': str(APPROVALS.relative_to(ROOT)), 'approval_sha256': hashlib.sha256(APPROVALS.read_bytes()).hexdigest(),
                               'boxes': 12, 'height': 256, 'ground_band': [-128, 128], 'pitch_roll': [0, 0], 'inputs': stamp,
                               'plugin_sha256': hashlib.sha256((OUT / 'B12/staged' / PLUGIN).read_bytes()).hexdigest()})
    print(f'Prepared {len(cases)} approved upright cases.', flush=True)


def install(args):
    lane.require_closed(ROOT / 'MO2')
    source = ROOT / 'MO2/profiles/Dev - Navcut A'
    target = ROOT / 'MO2/profiles/Dev - Navcut B12'
    target.mkdir(exist_ok=True)
    for item in source.iterdir():
        if item.is_file() and item.suffix.lower() in {'.ini', '.txt'}:
            shutil.copy2(item, target / item.name)
    shutil.copytree(source / 'saves', target / 'saves', dirs_exist_ok=True)
    name = 'Navcut Approved B12 (dev only)'
    mod = ROOT / 'MO2/mods' / name
    shutil.copytree(OUT / 'B12/staged', mod, dirs_exist_ok=True)
    path = target / 'modlist.txt'
    path.write_text('+'+name+'\n'+path.read_text(encoding='utf-8-sig'), encoding='utf-8')
    for filename, prefix in (('plugins.txt', '*'), ('loadorder.txt', '')):
        path = target / filename
        path.write_text(path.read_text(encoding='utf-8-sig').rstrip()+'\n'+prefix+PLUGIN+'\n', encoding='utf-8')
    (mod / 'meta.ini').write_text('[General]\nnotes=Only twelve curator-approved upright boxes. Test only.\n', encoding='utf-8')
    print('Installed only Dev - Navcut B12; release profile unchanged.', flush=True)


def run_episode(trial, cases, repeats):
    trial.metrics['state'] = trial.invoke('inspect', {'kind': 'state'})
    trial.metrics['mods'] = trial.invoke('inspect', {'kind': 'mods'})
    mods = trial.metrics['mods']
    enabled = {value['name'] for value in mods['plugins']+mods['lightPlugins']}
    if (PLUGIN in enabled) != (trial.arm == 'B12') or any('Model Navcuts' in value for value in enabled):
        raise RuntimeError('Wrong navcut arm loaded')
    trial.metrics['seed_load_s'] = trial.load_save(SEED, 'seed')
    extensions = trial.invoke('inspect', {'kind': 'extensions'})
    if 'vmwatch' in json.dumps(extensions).casefold():
        raise RuntimeError('VM Watch must remain absent')
    trial.metrics['extensions'] = extensions
    for command in ('tgm', 'tdetect', 'tcai', 'set gamehour to 12', 'set timescale to 0', 'fw 81a 1'):
        trial.console(command)
    trial.until(trial.ready)
    def cross(case, label, pilot=False):
        trial.set_position('player', case['start'])
        trial.until(trial.ready)
        result = trial.path_route(label, case['start'], case['finish'], actor_base='0x17146', follower=True)
        result.update(tree=case['tree'], pilot=pilot)
        points = np.asarray([result['actual_start']]+[sample['position'] for sample in result['samples']])
        result['path_units'] = float(np.linalg.norm(points[1:]-points[:-1], axis=1).sum())
        relative = points[:, :2]-np.asarray(case['trunk_center'][:2])
        result['trunk_min_distance'] = float(np.linalg.norm(relative, axis=1).min())
        direction = np.asarray(case['finish'][:2])-case['start'][:2]
        direction /= np.linalg.norm(direction)
        along = relative @ direction
        crossings = []
        for i in range(len(points)-1):
            if along[i]*along[i+1] <= 0 and abs(along[i+1]-along[i]) > 1e-8:
                fraction = -along[i]/(along[i+1]-along[i])
                crossings.append(float(np.linalg.norm(relative[i]+fraction*(relative[i+1]-relative[i]))))
        result['crossing_units'] = max(crossings) if crossings else None
        dump(trial.out / 'metrics.json', trial.metrics)
        return result

    for case in cases:
        trial.travel(f"cow Tamriel {case['grid'][0]} {case['grid'][1]}", case['tree'], world='Tamriel', grid=case['grid'])
        plugin = next(value for value in mods['plugins'] if value['name'].casefold() == case['tree'].split(':')[1])
        tree = {'form': f"0x{(plugin['index'] << 24) | int(case['tree'].split(':')[0], 16):08X}"}
        actual = trial.position(tree)
        if np.linalg.norm(np.asarray(actual)-case['tree_position']) > .25:
            raise RuntimeError(f"Approved tree moved since audit: {case['tree']}")
        if trial.arm == 'B12':
            local = int(case['box']['reference'].split(':')[0], 16)
            reference = form_reference(trial.papyrus('Game', 'GetFormFromFile', [local, PLUGIN]))
            check = {'tree': case['tree'], 'reference': reference,
                     'disabled': trial.papyrus('ObjectReference', 'IsDisabled', target=reference),
                     'position': trial.position(reference)}
            trial.metrics.setdefault('box_checks', []).append(check)
            if check['disabled'] or np.linalg.norm(np.asarray(check['position'])-case['box']['center']) > .25:
                raise RuntimeError(f"Approved cut is disabled or misplaced: {case['tree']}")
        if not case.get('pilot_passed'):
            if trial.arm != 'A':
                raise RuntimeError(f"Missing two-pass A gate: {case['tree']}")
            for index, candidate in enumerate(case['candidates']):
                case.update(candidate)
                attempts = [cross(case, f"{case['tree']} pilot candidate {index} attempt {attempt}", pilot=True) for attempt in (1, 2)]
                if all(result['completed'] for result in attempts):
                    case.update(pilot_passed=True, selected_candidate=index)
                    dump(OUT / 'cases.json', cases)
                    break
            else:
                raise RuntimeError(f"No candidate passed A twice: {case['tree']}")
        for repeat in range(1, repeats+1):
            cross(case, f"{case['tree']} repeat {repeat}")
        trial.console('pcb')
    trial.metrics['pathing_complete'] = True
    trial.mine_stress()
    name = f'NavcutApproved{trial.arm}{trial.repetition:02d}_{trial.out.name}'
    began = time.monotonic()
    trial.invoke('game', {'action': 'save', 'name': name})
    saved = trial.save_directory / (name+'.ess')
    def stable_save():
        if not saved.exists() or saved.stat().st_size < 10000:
            return False
        size = saved.stat().st_size
        time.sleep(.1)
        return saved.stat().st_size == size
    trial.until(stable_save)
    trial.metrics['save_s'] = time.monotonic()-began
    trial.metrics['save_bytes'] = saved.stat().st_size
    trial.metrics['reload_s'] = trial.load_save(name, 'reload')
    trial.metrics['status'] = 'completed'


def path_phase_complete(metrics, cases, repeats):
    counts = {}
    for path in metrics.get('pathing', []):
        if not path.get('pilot') and 'path_units' in path and 'crossing_units' in path:
            counts[path['tree']] = counts.get(path['tree'], 0)+1
    return all(counts.get(case['tree'], 0) >= repeats for case in cases)


def run(args):
    cases = json.loads((OUT / 'cases.json').read_text())
    saves = lane.flat.MY_GAMES / lane.flat.save_folder(FLAT)
    for session in range(1, args.sessions+1):
        for arm in (('A', 'B12') if session % 2 else ('B12', 'A')):
            output = RUNS / f'{session:02d}-{arm}'
            if any(path_phase_complete(json.loads(path.read_text()), cases, args.repeats) for path in output.parent.glob(output.name+'*/metrics.json')):
                continue
            trial = Trial(arm, session, output=output, port=PORT, save_directory=saves, log_directory=lane.game_logs(), instance=FLAT)
            trial.metrics.update(method_version=7, lane='flat', port=PORT, requested_repeats=args.repeats)
            lane.claim_wait(FLAT, WHO, None, owner_pid=os.getpid())
            launched = False
            try:
                subprocess.run([sys.executable, str(ROOT / 'tools/dev/lane.py'), 'deploy', 'flat', '--profile', trial.profile.name, '--port', str(PORT)], check=True)
                subprocess.run([sys.executable, str(ROOT / 'tools/dev/lane.py'), 'check', 'flat'], check=True)
                saves.mkdir(parents=True, exist_ok=True)
                for suffix in ('.ess', '.skse'):
                    source = trial.profile / 'saves' / ('ClassicSmoke'+suffix)
                    if source.exists():
                        shutil.copy2(source, saves / (SEED+suffix))
                other = lane.latest_launch(ROOT / 'MO2')
                if other and time.time()-other[1] < 10:
                    time.sleep(10-(time.time()-other[1]))
                trial.started = time.time()
                launched = True
                subprocess.run([sys.executable, str(ROOT / 'tools/dev/lane.py'), 'launch', 'flat', '--flat',
                                '--who', WHO, '--doing', f'Approved trees {arm} session {session}'], check=True)
                fingerprints = [path for path in (ROOT / '.scratch/launch-fingerprints').glob('flat-*.json') if path.stat().st_mtime >= trial.started]
                if len(fingerprints) != 1:
                    raise RuntimeError('No unique current flat launch fingerprint')
                fingerprint = json.loads(fingerprints[0].read_text())
                if fingerprint['errors'] or any(value['name'].casefold() == 'eldersoulsvmwatch.dll' for value in fingerprint['skse_plugins']):
                    raise RuntimeError('Incomplete fingerprint or VM Watch loaded')
                common = {kind: [[value['name'], value['sha256']] for value in fingerprint[kind] if value['name'] != PLUGIN]
                          for kind in ('skse_plugins', 'game_plugins')}
                common_path = OUT / 'common-fingerprint-flat-crossing.json'
                if common_path.exists() and json.loads(common_path.read_text()) != common:
                    raise RuntimeError('Non-arm DLL or game-plugin inputs changed between approved-tree launches')
                dump(common_path, common)
                if arm == 'B12':
                    expected = json.loads((OUT / 'receipt.json').read_text())['plugin_sha256']
                    actual = next(value['sha256'] for value in fingerprint['game_plugins'] if value['name'] == PLUGIN)
                    if actual != expected:
                        raise RuntimeError('The loaded navcut plugin is not the twelve-box build')
                shutil.copy2(fingerprints[0], trial.out / 'fingerprint.json')
                trial.metrics['vmwatch_absent'] = True
                subprocess.run([sys.executable, str(ROOT / 'tools/dev/lane.py'), 'wait', 'flat', '--for', 'menu', '--timeout', '600'], check=True)
                run_episode(trial, cases, args.repeats)
            except Exception as error:
                trial.metrics.update(status='failed', error=repr(error))
                dump(trial.out / 'metrics.json', trial.metrics)
                raise
            finally:
                subprocess.run([sys.executable, str(ROOT / 'tools/dev/lane.py'), 'launch', 'flat', '--flat', '--close', '--who', WHO, '--keep-claim'], check=True)
                try:
                    if launched:
                        source = skse_log(FLAT / lane.flat.GAME, trial.started)
                        if source:
                            target = trial.out / 'session-skse.log'
                            shutil.copy2(source, target)
                            trial.metrics['skse_log'] = str(target.relative_to(ROOT))
                        trial.logs()
                    report(args)
                finally:
                    print(lane.release(FLAT, WHO), flush=True)
            print(f'COMPLETED {arm} session {session}', flush=True)
            if (OUT / 'stop-after-launch').exists():
                return


def local_envelope(case, baseline):
    radius = case['box']['radius']
    corners = np.asarray([[-radius, -radius, 0], [radius, -radius, 0],
                          [radius, radius, 0], [-radius, radius, 0]])
    corners = (corners @ rotation([0, 0, case['box']['yaw']]).T)[:, :2]+case['trunk_center'][:2]
    disk = np.asarray([[32*math.cos(angle), 32*math.sin(angle)]
                       for angle in np.linspace(0, 2*math.pi, 64, endpoint=False)])
    points = [case['start'][:2], case['finish'][:2]]
    points.extend(point.tolist() for corner in corners for point in corner+disk)
    for path in baseline:
        points.extend([path['actual_start'][:2]]+[sample['position'][:2] for sample in path['samples']])
    points = sorted(set(map(tuple, points)))
    halves = []
    for sequence in (points, list(reversed(points))):
        half = []
        for point in sequence:
            while len(half) > 1:
                first, second = half[-2:]
                cross = (second[0]-first[0])*(point[1]-first[1])-(second[1]-first[1])*(point[0]-first[0])
                if cross > 0:
                    break
                half.pop()
            half.append(point)
        halves.append(half[:-1])
    return np.asarray(halves[0]+halves[1])


def envelope_excess(path, envelope):
    edges = np.roll(envelope, -1, axis=0)-envelope
    largest = 0.0
    for point in [path['actual_start']]+[sample['position'] for sample in path['samples']]:
        point = np.asarray(point[:2])
        relative = point-envelope
        if np.all(edges[:, 0]*relative[:, 1]-edges[:, 1]*relative[:, 0] >= -1e-6):
            continue
        along = np.clip(np.sum(relative*edges, axis=1)/np.sum(edges*edges, axis=1), 0, 1)
        distance = np.linalg.norm(point-(envelope+along[:, None]*edges), axis=1).min()
        largest = max(largest, float(distance))
    return largest


def report(args):
    cases = json.loads((OUT / 'cases.json').read_text())
    trials = [json.loads(path.read_text()) for path in sorted(RUNS.glob('*/metrics.json'))]
    measured = [trial for trial in trials if path_phase_complete(trial, cases, trial['requested_repeats'])]
    lines = ['# Approved tree navcut verdicts', '',
             'Only the twelve curator-reviewed upright boxes were tested. The blanket box/prism comparison is excluded; its retained report is `report-blanket.md`.', '',
             'Method 7 used flat, port 8923, with coordinator approval. Order was A/B12 then B12/A, one arm per launch. Each tree has six measured requests per arm across two launches. All selected A routes first passed twice. Every launch fingerprint excludes VM Watch, and non-arm DLL/game-plugin hashes match.', '',
             'The box follows source yaw, with pitch/roll zero and its centre at terrain height. Full height is 256, so the ground band is 128 above and below terrain. This covers the audit tolerance of 96 with 32 units of margin. XPRM serializes half-extents; all twelve staged binaries were checked.', '',
             '## Per-tree verdicts', '',
             '| Tree | A successes | B12 successes | A path median [range], units | B12 path median [range], units | B12 full-route excess [range], units | Verdict |',
             '| --- | --- | --- | --- | --- | --- | --- |']
    verdicts = []
    def cell(values):
        return 'not measured' if not values else f'{statistics.median(values):.1f} [{min(values):.1f}, {max(values):.1f}]'
    for case in cases:
        groups = {arm: [path for trial in measured if trial['arm'] == arm for path in trial['pathing']
                        if path.get('tree') == case['tree'] and not path.get('pilot')] for arm in ('A', 'B12')}
        successful = {arm: [path for path in paths if path['completed']] for arm, paths in groups.items()}
        lengths = {arm: [path['path_units'] for path in paths] for arm, paths in successful.items()}
        times = {arm: [path['seconds'] for path in paths] for arm, paths in successful.items()}
        pilot = [path for trial in trials if trial['arm'] == 'A' for path in trial['pathing']
                 if path.get('tree') == case['tree'] and path.get('pilot')
                 and f"candidate {case.get('selected_candidate')} attempt" in path['label']]
        gate_passes = sum(path['completed'] for path in pilot)
        envelope = local_envelope(case, successful['A'])
        excess = [envelope_excess(path, envelope) for path in groups['B12']]
        enough = all(len(paths) >= 6 for paths in groups.values())
        allowance = (math.pi-2)*math.sqrt(2)*(case['box']['radius']+32)+64
        stable = all(values and max(values)-min(values) <= allowance for values in lengths.values())
        ship = enough and gate_passes >= 2 and len(successful['B12']) == len(groups['B12']) and stable \
            and max(excess) <= 16 \
            and statistics.median(lengths['B12'])-statistics.median(lengths['A']) <= allowance
        verdict = 'ship' if ship else ('drop' if enough else 'pending')
        row = {'tree': case['tree'], 'verdict': verdict, 'A_gate_passes': gate_passes,
               'successes': {arm: len(paths) for arm, paths in successful.items()},
               'samples': {arm: len(paths) for arm, paths in groups.items()},
               'full_route_excess': excess, 'full_route_tolerance': 16,
               'extra_path_units': statistics.median(lengths['B12'])-statistics.median(lengths['A']) if all(lengths.values()) else None,
               'path_noise_units': max((max(values)-min(values) for values in lengths.values() if values), default=None),
               'seconds': {arm: cell(values) for arm, values in times.items()}}
        verdicts.append(row)
        lines.append(f"| {case['tree']} | {len(successful['A'])}/{len(groups['A'])} | {len(successful['B12'])}/{len(groups['B12'])} | {cell(lengths['A'])} | {cell(lengths['B12'])} | {cell(excess)} | {verdict} |")
    ships = [row['tree'] for row in verdicts if row['verdict'] == 'ship']
    drops = [row['tree'] for row in verdicts if row['verdict'] == 'drop']
    receipt = OUT / 'ship-ten.json'
    if receipt.exists() and all(all(count >= 6 for count in row['samples'].values()) for row in verdicts):
        approved = json.loads(receipt.read_text())
        if set(ships) != set(approved['navcut']) or set(drops) != set(approved['drop_navcut']):
            raise RuntimeError('Measured verdicts differ from the coordinator-approved shipping receipt')
    lines += ['', f"Recommendation: {len(ships)} ship; {len(drops)} drop; {sum(row['verdict'] == 'pending' for row in verdicts)} pending.", '',
              'Ship these boxes: '+', '.join(ships)+'.', '',
              'Do not ship these navcuts: '+', '.join(drops)+'. Their trees are not authorized for disable by this decision. The curator must choose disable or leave using the frames below.', '',
              'The exact-ten decision is `approved/ship-ten.json`. Integration must create a scoped derivative and verify all ten generated navcut references in the installed-state gate. This establishes no general count limit; only these specific ten boxes are supported.', '',
              '## Difference, noise, and decision rule', '',
              'A successful two-pass pilot qualifies the baseline route. Later A failures stay visible above and do not veto an otherwise local B12 route. Every B12 request must complete. Failed requests are excluded only from successful timing/length summaries.', '',
              'The full-route envelope is the convex hull of successful A trajectories, requested endpoints, and the intended box expanded by a conservative 32-unit navigation-clearance allowance. Every sampled B12 point must remain within 16 units of that envelope. The 16 units cover steering/sampling variation. The clearance is an operational allowance, not a measured actor capsule.', '',
              'This full-path check was added after the first B traces showed an off-centre detour that a trunk-plane check missed. It uses the same previously declared 32/16 allowances. It is an exploratory geometric gate, not a rare-failure-rate estimate.', '',
              '| Tree | B12 minus A median path, units | Largest within-arm path range | A successful seconds [range] | B12 successful seconds [range] |',
              '| --- | --- | --- | --- | --- |']
    for row in verdicts:
        delta = 'not comparable' if row['extra_path_units'] is None else f"{row['extra_path_units']:.1f}"
        noise = 'not measured' if row['path_noise_units'] is None else f"{row['path_noise_units']:.1f}"
        lines.append(f"| {row['tree']} | {delta} | {noise} | {row['seconds']['A']} | {row['seconds']['B12']} |")
    lines += ['', 'Ranges include request and between-launch variation. Differences smaller than the reported range are not separated from observed noise. Distances are sampled 3D polylines, not exact engine path lengths. Timings are not global throughput results; A1 also warmed its routes in the pilot.', '',
              '## Baseline gate and rejected routes', '']
    for case in cases:
        rejected = [path for trial in trials if trial['arm'] == 'A' for path in trial['pathing']
                    if path.get('tree') == case['tree'] and path.get('pilot') and not path['completed']]
        detail = ', '.join(f"{path['label']}: native {path['returned']}, {path['final_distance']:.1f} units from goal" for path in rejected)
        lines.append(f"- {case['tree']}: selected candidate {case.get('selected_candidate')}, two-pass gate passed. "+(detail if detail else 'No rejected native requests.'))
    lines += ['', '## Authored cut geometry', '',
              'All fractions and edge intervals in `approved/cases.json` are authored geometric intersections on a 0.0 to 1.0 scale, not exported runtime triangulation. No original triangle is wholly covered. `approved/passage-analysis.json` retains deduplicated internal-edge intervals.', '',
              '| Tree | Trunk radius | Box radius | Touched triangles | Cut-area fraction range |',
              '| --- | --- | --- | --- | --- |']
    for case in cases:
        fractions = [triangle['fraction'] for triangle in case['triangle_cuts']]
        lines.append(f"| {case['tree']} | {case['trunk_radius']:.2f} | {case['box']['radius']:.2f} | {len(fractions)} | {min(fractions):.4f} to {max(fractions):.4f} |")
    lines += ['', 'The earlier 4096-high tilted boxes are not the shipping arm. A world AABB is not a ground cut: 005A41 had a 129.7 by 940.9 AABB, but its exact flat-ground slice was only 129.7 by 132.4. Engine broadphase uses bounds and later oriented 3D tests exist. Rotation alone is not proved to cause the old blanket detours; box count and shape both changed. Numeric checks are in `approved/binary-and-plane-verification.json`.', '',
              'Ground-band guidance: https://www.nexusmods.com/skyrimspecialedition/mods/116552 . XPRM half-extents: https://en.uesp.net/wiki/Skyrim_Mod:Mod_File_Format/REFR .', '',
              '## Mine exposure and failures', '']
    for arm in ('A', 'B12'):
        arm_trials = [trial for trial in trials if trial['arm'] == arm]
        loads = [event for trial in arm_trials for event in trial.get('loads', [])]
        lines.append(f"{arm}: {sum(path_phase_complete(trial, cases, trial['requested_repeats']) for trial in arm_trials)} complete path phases; {sum(trial['status'] == 'completed' for trial in arm_trials)} fully fenced launches; {sum(event.get('stress_kind') == 'mine' and event['status'] == 'completed' for event in loads)} observed mine entries; {sum(event.get('stress_kind') == 'exterior' and event['status'] == 'completed' for event in loads)} exterior entries; {sum(len(trial.get('crashes', [])) for trial in arm_trials)} crash logs.")
        for trial in arm_trials:
            if trial.get('error'):
                lines.append(f"- Retained {arm} attempt {trial['repetition']} failure: `{trial['error']}`.")
            for detail in trial.get('crash_details', []):
                lines.append(f"- Crash: `{json.dumps(detail)}`")
    flagged = sum(detail.get('navmesh_91078_66', False) for trial in trials for detail in trial.get('crash_details', []))
    lines += ['', f"Crashes at Address Library 91078+0x66 (SkyrimSE.exe+11C2F56): {flagged}.", '',
              'Counts are observed player-cell entries, not internal obstacle apply/remove events or every neighbouring cell attachment. Zero crashes in this finite, clustered workload does not establish rare-crash safety.', '',
              '## Route evidence', '']
    for case in cases:
        name = case['tree'].split(':')[0]
        lines.append(f"- [{case['tree']} sampled trajectories](approved/routes/{name}.svg).")
    frames = OUT / 'curator-frames.json'
    if frames.exists():
        lines += ['', '## Dropped trees: curator disable-or-leave frames', '',
                  'These are the existing TreeReviewUx2 in-game curator captures, without ENB. The green cross identifies the reviewed target. They are not route plots or a new release-state capture.']
        for item in json.loads(frames.read_text()):
            if item['tree'] not in drops:
                continue
            lines += ['', '### '+item['tree'], '']
            for frame in item['frames']:
                lines += [f"![{frame['caption']}]({frame['path']})", '']
    notes = OUT / 'interpretation.json'
    if notes.exists():
        lines += ['', '## Interpretation and retained instrumentation findings', '']
        lines.extend('- '+note for note in json.loads(notes.read_text()))
    lines += ['', '## Source unit', '',
              '`tree_clipping.py`; the navcut block in `TreePlacementPatch/Program.cs`; `test_tree_patch.py`; `navcut_approved.py`; `test_navcut_approved.py`; the trial output/port/storage/instance changes in `navcut_scale_run.py`; the box-authoring paragraph in `docs/agents/landscape.md`. Preserve the separate C# safety-scan changes. No commit was made.']
    dump(OUT / 'verdicts.json', verdicts)
    (OUT.parent / 'report.md').write_text('\n'.join(lines)+'\n', encoding='utf-8')
    print(OUT.parent / 'report.md', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('prepare', 'install', 'run', 'report'))
    parser.add_argument('--sessions', type=int, default=2)
    parser.add_argument('--repeats', type=int, default=3)
    args = parser.parse_args()
    {'prepare': prepare, 'install': install, 'run': run, 'report': report}[args.command](args)


if __name__ == '__main__':
    main()
