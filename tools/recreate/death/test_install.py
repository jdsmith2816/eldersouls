"""Artifact replacement must not change a separately deployed hardlink."""
import hashlib
import json
import os
from pathlib import Path
import struct
import tempfile
import zipfile

import pytest
import install as installer

from install import replace_file
from build_plugin import new_record, ztext


def write_model_plugin(path, models):
    header = new_record("TES4", 0, [(b"HEDR", struct.pack("<fII", 1.7, len(models), 0x1000))])
    records = [new_record("STAT", 0x800 + index, [(b"MODL", ztext(model))])
               for index, model in enumerate(models)]
    path.write_bytes(header.to_bytes() + b"".join(record.to_bytes() for record in records))


def retained_archive(tmp_path, monkeypatch):
    archive = tmp_path / "original.wabbajack"
    pins = {}
    with zipfile.ZipFile(archive, "w") as output:
        for index, relative in enumerate(installer.RETAINED_MESHES):
            data = ("retained mesh " + str(index)).encode()
            source_id = "source-" + str(index)
            output.writestr(source_id, data)
            pins[relative] = (source_id, hashlib.sha256(data).hexdigest())
    monkeypatch.setattr(installer, "WABBAJACK", archive)
    monkeypatch.setattr(installer, "RETAINED_MESHES", pins)
    return archive


def test_retained_meshes_match_original_and_staged_hash_pins(tmp_path, monkeypatch):
    retained_archive(tmp_path, monkeypatch)
    planned = installer.retained_plan(tmp_path)
    assert len(planned) == 2
    for source, relative in planned:
        key = relative.removeprefix(installer.CORE_MOD + "/")
        assert hashlib.sha256(source.read_bytes()).hexdigest() == installer.RETAINED_MESHES[key][1]
    planned[0][0].write_bytes(b"changed")
    with pytest.raises(ValueError, match="Staged retained mesh differs"):
        installer.retained_plan(tmp_path)


def test_retained_meshes_reject_changed_original_archive(tmp_path, monkeypatch):
    archive = retained_archive(tmp_path, monkeypatch)
    source_id = next(iter(installer.RETAINED_MESHES.values()))[0]
    with zipfile.ZipFile(archive, "w") as output:
        output.writestr(source_id, b"changed")
    with pytest.raises(ValueError, match="Original retained mesh differs"):
        installer.retained_plan(tmp_path)


def test_record_referenced_mesh_must_be_in_installer_plan(tmp_path):
    plugin = tmp_path / "Death.esp"
    model = "ElderSoulsDeath\\NorRmSmMid01.nif"
    write_model_plugin(plugin, [model, "Architecture\\Stock.nif"])
    relative = installer.CORE_MOD + "/meshes/" + model.replace("\\", "/")
    installer.verify_model_plan(plugin, [(tmp_path / "room.nif", relative)])
    with pytest.raises(ValueError, match="Record-referenced mesh is missing"):
        installer.verify_model_plan(plugin, [])


def test_replacement_keeps_deployed_hardlink_unchanged():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        source, installed, deployed = (root / name for name in ('source', 'installed', 'deployed'))
        source.write_bytes(b'candidate')
        installed.write_bytes(b'release')
        os.link(installed, deployed)
        replace_file(source, installed)
        assert installed.read_bytes() == b'candidate'
        assert deployed.read_bytes() == b'release'
        assert source.read_bytes() == b'candidate'
        replace_file(deployed, installed)
        assert installed.read_bytes() == b'release'
        assert deployed.read_bytes() == b'release'
        assert sorted(path.name for path in root.iterdir()) == ['deployed', 'installed', 'source']


def test_unchanged_artifact_keeps_its_identity_with_an_open_reader(tmp_path):
    source, installed = tmp_path / 'source', tmp_path / 'installed'
    source.write_bytes(b'release')
    installed.write_bytes(b'release')
    identity = installed.stat().st_ino
    with installed.open('rb') as reader:
        replace_file(source, installed)
        assert reader.read() == b'release'
    assert installed.stat().st_ino == identity
    assert sorted(path.name for path in tmp_path.iterdir()) == ['installed', 'source']


@pytest.mark.skipif(os.name != 'nt', reason='Windows readers deny deletion without FILE_SHARE_DELETE')
def test_changed_artifact_with_an_open_reader_fails_without_overwriting(tmp_path):
    source, installed = tmp_path / 'source', tmp_path / 'installed'
    source.write_bytes(b'candidate')
    installed.write_bytes(b'release')
    with installed.open('rb'):
        with pytest.raises(PermissionError):
            replace_file(source, installed)
    assert installed.read_bytes() == b'release'
    assert sorted(path.name for path in tmp_path.iterdir()) == ['installed', 'source']


def test_failed_replacement_preserves_existing_artifact():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        installed = root / 'installed'
        installed.write_bytes(b'release')
        with pytest.raises(FileNotFoundError):
            replace_file(root / 'missing', installed)
        assert installed.read_bytes() == b'release'
        assert sorted(path.name for path in root.iterdir()) == ['installed']


def test_frozen_flat_session_does_not_block_main_verification(monkeypatch, tmp_path):
    seen = []

    def processes(instance=None):
        seen.append(instance)
        return [] if instance == installer.MO2 else ['flat Skyrim']

    class VerificationReached(Exception):
        pass

    def verify(stage):
        raise VerificationReached

    monkeypatch.setattr(installer, 'instance_processes', processes)
    monkeypatch.setattr(installer, 'verify', verify)
    with pytest.raises(VerificationReached):
        installer.install(tmp_path)
    assert seen == [installer.MO2]


def test_running_main_session_blocks_before_verification(monkeypatch, tmp_path):
    seen = []

    def processes(instance=None):
        seen.append(instance)
        return ['main Skyrim']

    def verify(stage):
        pytest.fail('Verification ran while the destination instance was active')

    monkeypatch.setattr(installer, 'instance_processes', processes)
    monkeypatch.setattr(installer, 'verify', verify)
    with pytest.raises(ValueError, match='this MO2 instance'):
        installer.install(tmp_path)
    assert seen == [installer.MO2]


def test_pack_plan_ships_current_json_and_names_stale_files(tmp_path):
    planned = installer.pack_plan()
    names = [Path(relative).name for _, relative in planned]
    assert "core.json" in names
    assert all("/SKSE/Plugins/ElderSoulsDeath/" in relative for _, relative in planned)
    installed = tmp_path / "SKSE/Plugins/ElderSoulsDeath"
    installed.mkdir(parents=True)
    (installed / "core.json").write_text("{}", encoding="utf-8")
    (installed / "gone.json").write_text("{}", encoding="utf-8")
    (installed / "ElderSoulsDeath.dll").write_bytes(b"dll")
    core = installer.CORE_MOD + "/"
    stale = installer.stale_packs(tmp_path, [relative.removeprefix(core) for _, relative in planned if relative.startswith(core)])
    assert stale == ["SKSE/Plugins/ElderSoulsDeath/gone.json"]


def test_script_and_record_packs_leave_no_third_party_artifacts_in_core(tmp_path, monkeypatch):
    retained_archive(tmp_path, monkeypatch)
    compiled = tmp_path / "compiled"
    plugin = tmp_path / "plugin"
    compiled.mkdir()
    plugin.mkdir()
    overrides = tmp_path / "script-overrides.json"
    overrides.write_text(json.dumps({"scripts": [{"source": "scripts/Memory.psc", "pack": "vigilant"}]}))
    (compiled / "compile.json").write_text(json.dumps({"override_manifest": str(overrides), "scripts": [
        {"source": "scripts/Core.psc", "ship_source": True},
        {"source": "scripts/Memory.psc", "ship_source": False},
    ]}))
    voice = "sound/voice/" + installer.STATUES[0].lower() + "/voice/test.fuz"
    (plugin / "plugin.json").write_text(json.dumps({"statue": {
        "plugins": list(installer.STATUES), "voice": [{"path": voice}],
    }}))
    models = ["ElderSoulsDeath\\DeathMarkerFire.nif",
              *["ElderSoulsDeath\\" + Path(relative).name for relative in installer.RETAINED_MESHES]]
    write_model_plugin(plugin / "Elder Souls - Death.esp", models)
    artifacts, retired = installer.plan(tmp_path)
    destinations = {relative for _, relative in artifacts}
    marker = installer.CORE_MOD + "/meshes/ElderSoulsDeath/DeathMarkerFire.nif"
    assert (tmp_path / "marker/meshes/ElderSoulsDeath/DeathMarkerFire.nif", marker) in artifacts
    assert marker not in retired
    assert installer.CORE_MOD + "/meshes/ElderSoulsDeath/DeathMarker.new.nif" in retired
    assert installer.CORE_MOD + "/meshes/ElderSoulsDeath/DeathMarker.nif" in retired
    assert {installer.CORE_MOD + "/" + relative for relative in installer.RETAINED_MESHES} <= destinations
    assert installer.CORE_MOD + "/Scripts/Core.pex" in destinations
    assert installer.pack_mod("vigilant") + "/Scripts/Memory.pex" in destinations
    assert installer.CORE_MOD + "/Scripts/Memory.pex" not in destinations
    assert installer.CORE_MOD + "/Scripts/Memory.pex" in retired
    assert installer.pack_mod("vigilant") + "/Scripts/Source/Memory.psc" in retired
    assert installer.pack_mod("vigilant") + "/" + installer.VIGILANT in destinations
    assert installer.pack_mod("lal") + "/" + voice in destinations
    assert installer.CORE_MOD + "/" + voice in retired
    assert not any("OpenAnimationReplacer" in relative or "Recovery Animations/" in relative for relative in destinations)
    write_model_plugin(plugin / "Elder Souls - Death.esp", [*models, "ElderSoulsDeath\\Missing.nif"])
    with pytest.raises(ValueError, match="Record-referenced mesh is missing"):
        installer.plan(tmp_path)


def test_install_replaces_a_stale_release_ini(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(installer.ROOT / 'tools/upgrade'))
    monkeypatch.setattr(installer, 'ROOT', tmp_path)
    instance = tmp_path / 'MO2'
    monkeypatch.setattr(installer, 'MO2', instance)
    monkeypatch.setattr(installer, 'instance_processes', lambda _: [])
    monkeypatch.setattr(installer, 'verify', lambda _: None)
    source = tmp_path / 'canonical.ini'
    source.write_text('[EntryShaders]\nDoor=0\n[Saving]\nbRestrictSaving=1\n[Death]\nbQuestReloadDeaths=1\n')
    relative = installer.CORE_MOD + '/SKSE/Plugins/ElderSoulsDeath.ini'
    destination = instance / 'mods' / relative
    destination.parent.mkdir(parents=True)
    stale = b'[EntryShaders]\nDoor=1\n'
    destination.write_bytes(stale)
    (instance / 'profiles').mkdir()
    manifest = tmp_path / 'tools/upgrade/manifest.toml'
    manifest.parent.mkdir(parents=True)
    manifest.write_text('mod = []\n')
    monkeypatch.setattr(installer, 'plan', lambda _: ([(source, relative)], []))
    stage = tmp_path / 'stage'
    installer.install(stage)
    assert destination.read_bytes() == source.read_bytes()
    assert (stage / 'original/SKSE/Plugins/ElderSoulsDeath.ini').read_bytes() == stale
    installed = json.loads((stage / 'installed.json').read_text())['files']
    assert installed == [{'path': destination.relative_to(tmp_path).as_posix(),
                          'sha256': hashlib.sha256(source.read_bytes()).hexdigest()}]
