"""Artifact replacement must not change a separately deployed hardlink."""
import json
import os
from pathlib import Path
import tempfile

import pytest
import install as installer

from install import replace_file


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


def test_script_and_record_packs_leave_no_third_party_artifacts_in_core(tmp_path):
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
    artifacts, retired = installer.plan(tmp_path)
    destinations = {relative for _, relative in artifacts}
    assert installer.CORE_MOD + "/Scripts/Core.pex" in destinations
    assert installer.pack_mod("vigilant") + "/Scripts/Memory.pex" in destinations
    assert installer.CORE_MOD + "/Scripts/Memory.pex" not in destinations
    assert installer.CORE_MOD + "/Scripts/Memory.pex" in retired
    assert installer.pack_mod("vigilant") + "/Scripts/Source/Memory.psc" in retired
    assert installer.pack_mod("vigilant") + "/" + installer.VIGILANT in destinations
    assert installer.pack_mod("lal") + "/" + voice in destinations
    assert installer.CORE_MOD + "/" + voice in retired
