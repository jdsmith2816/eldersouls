"""Verify the death camera candidate in one existing Dev - Classic session, fail-fast."""
from datetime import datetime, timezone
import json
from pathlib import Path
import time

from runtime_tests import Row, RUNTIME, PLAYER

SMOOTH = ('ModEnabled', 'InterpolationEnabled', 'SeparateZInterpEnabled', 'SeparateLocalInterpolation',
          'OffsetTransitionEnabled', 'ZoomTransitionEnabled', 'FOVTransitionEnabled')


def smoothcam(row):
    return {key: row.papyrus('SmoothCamMCM', 'SmoothCam_GetBoolConfig',
                            ['_^@' + key + '_SmoothCamSetting']) for key in SMOOTH}


def camera(row):
    return row.invoke('camera', {'action': 'get'}, 'camera-sample')


def sample(row, started):
    value = {'t': time.monotonic() - started, 'phase': row.query('GetRespawnPhase'),
             'knock': row.papyrus('PO3_SKSEFunctions', 'GetActorKnockState', [PLAYER]),
             'camera': camera(row), 'engine': row.invoke('inspect', {'kind': 'state'}, 'engine-frame')}
    with (row.out / 'samples.jsonl').open('a', encoding='utf-8') as stream:
        stream.write(json.dumps(value) + '\n')
    return value


def death(row, mode, switch=False):
    row.death_index += 1
    before = camera(row)
    smooth = smoothcam(row)
    if switch:
        # One server-side sequence requests the POV and applies the hit without a client round trip.
        target = 'third' if mode == 'first' else 'first'
        response = row.invoke('scenario', {'steps': [
            {'tool': 'input', 'args': {'action': 'tap', 'device': 'keyboard', 'key': 'f', 'durationMs': 1}},
            {'tool': 'camera', 'args': {'action': 'get'}},
            {'tool': 'papyrus', 'args': {'action': 'call', 'script': 'Actor', 'function': 'DamageActorValue',
                                        'self': PLAYER, 'args': ['Health', 10000.0]}}]}, 'mid-switch-death')
        (row.out / 'switch.json').write_text(json.dumps(response, indent=2), encoding='utf-8')
        expected = target
    else:
        expected = mode
    began = time.monotonic()
    if not switch:
        row.actions('stimulus')
    seen = set()
    samples = []
    deadline = began + 90
    next_frame = 0
    while time.monotonic() < deadline:
        current = sample(row, began)
        samples.append(current)
        seen.add(current['phase'])
        if current['phase'] >= 2 or current['phase'] == 0 and 2 in seen:
            if current['t'] >= next_frame:
                row.capture(f'death-{row.death_index}-fade-{current["t"]:.3f}-knock-{current["knock"]}')
                next_frame = current['t'] + 0.1
        if 2 in seen and current['phase'] == 0:
            break
        time.sleep(0.05)
    else:
        raise AssertionError('Death did not finish within 90 seconds')
    # Collect the fade-in, not only the phase-0 endpoint.
    end = time.monotonic() + 2
    while time.monotonic() < end:
        current = sample(row, began)
        samples.append(current)
        row.capture(f'death-{row.death_index}-reveal-{current["t"]:.3f}-knock-{current["knock"]}')
    row.check('standing at reveal', samples[-1]['knock'], 0)
    row.check('normal camera after standing', samples[-1]['camera']['stateId'] in (0, 9), True)
    row.check('restored camera', samples[-1]['camera']['pov'], expected)
    row.check('no actual death', row.papyrus('Actor', 'IsDead', target=PLAYER), False)
    row.check('SmoothCam configuration unchanged', smoothcam(row), smooth)
    if expected == 'third' and not switch:
        for key in ('currentZoomOffset', 'targetZoomOffset'):
            row.check('restored ' + key, samples[-1]['camera']['thirdPersonState'][key],
                      before['thirdPersonState'][key])
    black = [s['t'] for s in samples if s['phase'] in (3, 4, 5)]
    result = {'death': row.death_index, 'before': before, 'expected_pov': expected, 'smoothcam': smooth,
              'seconds_to_idle': next(s['t'] for s in samples if s['phase'] == 0),
              'sampled_black_hold_seconds': max(black) - min(black) if black else None,
              'max_sample_gap_seconds': max(b['t'] - a['t'] for a, b in zip(samples, samples[1:])),
              'final': samples[-1]}
    with (row.out / 'deaths.jsonl').open('a', encoding='utf-8') as stream:
        stream.write(json.dumps(result) + '\n')
    return result


def main():
    definitions = json.loads((RUNTIME / 'fixtures.json').read_text(encoding='utf-8'))
    out = RUNTIME / 'camera-matrix' / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    results = []
    plan = [(name, mode, False, False) for mode in ('first', 'third') for name in ('standing', 'knockback', 'grave')]
    plan += [('standing', mode, True, False) for mode in ('first', 'third')]
    plan += [('standing', mode, False, True) for mode in ('first', 'third')]
    out.mkdir(parents=True)
    (out / 'plan.json').write_text(json.dumps(plan), encoding='utf-8')
    for index, (name, mode, repeated, switch) in enumerate(plan):
        label = f'{index:02d}-{name}-{mode}' + ('-repeat' if repeated else '-switch' if switch else '')
        row = Row(name, definitions[name], out / label, 8921, True)
        result = {'row': label, 'deaths': [], 'status': 'fail'}
        try:
            row.load(row.fixture['save'])
            row.invoke('camera', {'action': 'orbit', 'on': False}, 'no-orbit')
            row.papyrus('Game', 'EnablePlayerControls', [True] * 8 + [0])
            row.papyrus('Game', 'ForceFirstPerson' if mode == 'first' else 'ForceThirdPerson')
            row.until('requested camera did not settle', lambda: camera(row)['pov'] == mode, 5)
            row.capture('before-death')
            result['deaths'].append(death(row, mode, switch))
            if repeated:
                # Do not load, move, heal, push or touch the camera between these deaths.
                result['deaths'].append(death(row, mode))
            result['status'] = 'mechanical-pass-pending-frame-review'
        except Exception as error:
            result['error'] = repr(error)
            row.capture('failure')
        finally:
            row.poll_logs()
            result['assertions'] = row.assertions
            results.append(result)
            (out / 'result.json').write_text(json.dumps(results, indent=2), encoding='utf-8')
            print(json.dumps(result), flush=True)
        if result['status'] == 'fail':
            raise SystemExit('Camera candidate failed; stop without a second fix: ' + str(out))
    print('Camera matrix evidence: ' + str(out), flush=True)


if __name__ == '__main__':
    main()
