import pytest

import navcut_approved as approved


def test_triangle_area_and_edge_intersections_are_normalized():
    triangle = [[-2, 0, 0], [2, 0, 0], [0, 2, 0]]
    assert approved.clipped_fraction(triangle, [0, 0, 0], [0, 0, 0], [1, 1, 128]) == pytest.approx(.5)
    assert approved.edge_interval(triangle[0], triangle[1], [0, 0, 0], [0, 0, 0], [1, 1, 128]) == pytest.approx([.25, .75])
    assert approved.clipped_fraction(triangle, [0, 0, 200], [0, 0, 0], [1, 1, 128]) == 0


def test_route_can_cross_inside_a_single_large_triangle(monkeypatch):
    state = {'nav': {'mesh': {'world': 'world', 'grid': [0, 0],
                            'vertices': [[-1024, -1024, 0], [1024, -1024, 0], [0, 1024, 0]],
                            'triangles': [[0, 1, 2, 65535, 65535, 65535, 0, 0]]}}}
    finding = {'tree': 'tree', 'footprint_center': [0, 0, 0], 'trunk_radius_units': 16,
               'navmesh_hits': [{'navmesh': 'mesh'}]}
    monkeypatch.setattr(approved.clipping, 'terrain_at', lambda *args: (0, None, None))
    route = approved.choose_route(state, {}, finding)
    assert route['triangle_route'] == [0]
    assert route['start'][0] < 0 < route['finish'][0]
    assert route['start'][2] == route['finish'][2] == 4
    for candidate in route['candidates']:
        first, last = candidate['start'][:], candidate['finish'][:]
        first[2] = last[2] = 0
        assert approved.edge_interval(first, last, [0, 0, 0], [0, 0, 0], [32, 32, 128]) is not None


def test_trial_uses_explicit_flat_rpc_and_storage(tmp_path, monkeypatch):
    import navcut_scale_run as runner
    calls = []
    monkeypatch.setattr(runner, 'call', lambda *args: calls.append(args) or {'ok': True})
    trial = runner.Trial('A', 1, output=tmp_path / 'trial', port=8923,
                         save_directory=tmp_path / 'saves', log_directory=tmp_path / 'logs')
    assert trial.save_directory == tmp_path / 'saves'
    assert trial.log_directory == tmp_path / 'logs'
    assert trial.invoke('inspect', {'kind': 'state'}) == {'ok': True}
    assert calls[0][4] == 8923


def test_reload_fence_uses_the_actual_instance(tmp_path, monkeypatch):
    from types import SimpleNamespace
    import navcut_scale_run as runner
    instances = []
    monkeypatch.setattr(runner, 'SaveRow', lambda *args: SimpleNamespace(
        load_save=lambda name, instance: instances.append(instance) or .1))
    trial = runner.Trial('A', 1, output=tmp_path / 'trial',
                         save_directory=tmp_path / 'saves', instance=tmp_path / 'flat')
    monkeypatch.setattr(trial, 'invoke', lambda *args: {})
    trial.load_save('seed', 'reload')
    assert instances == [tmp_path / 'flat']


def test_complete_path_phase_survives_an_ancillary_fence_failure():
    metric = {'status': 'failed', 'pathing': [
        {'tree': 'tree', 'path_units': 100, 'crossing_units': 20, 'completed': False}
        for _ in range(3)]}
    assert approved.path_phase_complete(metric, [{'tree': 'tree'}], 3)
    assert not approved.path_phase_complete(metric, [{'tree': 'other'}], 3)


def test_cut_vm_form_uses_the_devbench_reference_wrapper():
    value = {'editorId': '', 'formId': '0xFE0F0001', 'formType': '61', 'scriptType': 'Form'}
    assert approved.form_reference(value) == {'form': '0xFE0F0001'}


def test_full_route_envelope_catches_an_off_centre_detour():
    case = {'box': {'radius': 10, 'yaw': 0}, 'trunk_center': [0, 0, 0],
            'start': [-100, 0, 0], 'finish': [100, 0, 0]}
    envelope = approved.local_envelope(case, [])
    local = {'actual_start': [-100, 0, 0], 'samples': [
        {'position': [0, 42, 0]}, {'position': [100, 0, 0]}]}
    wide = {'actual_start': [-100, 0, 0], 'samples': [
        {'position': [0, 0, 0]}, {'position': [40, 80, 0]}, {'position': [100, 0, 0]}]}
    assert approved.envelope_excess(local, envelope) == pytest.approx(0, abs=1e-6)
    assert approved.envelope_excess(wide, envelope) > 16
