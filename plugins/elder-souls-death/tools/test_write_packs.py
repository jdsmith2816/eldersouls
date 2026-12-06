"""Generated packs retain reviewed stage routes and their pinned script inputs."""

import pytest

import write_packs


def test_stage_routes_and_scripts_are_in_the_owning_mod_pack():
    packs = write_packs.build()
    assert len(packs["vigilant"]["stage_confirms"]) == 4
    assert packs["arnima"]["stage_confirms"] == [{
        "trigger": "arnima.esm:6BD4E2", "quest": "arnima.esm:3B67E6", "stage": 70,
        "destination": "arnima.esm:1DD65A",
    }]
    assert packs["core"]["stage_confirms"] == [{
        "quest": "Skyrim.esm:02AC68", "stage": 55, "destination": "Skyrim.esm:085C53",
    }]
    assert not packs["artifactsofboethiah"].get("stage_confirms")
    boethiah_portal = next(row for row in packs["artifactsofboethiah"]["gates"]
                          if row["trigger"] == "ArtifactsOfBoethiah.esp:0387F9")
    assert boethiah_portal["intercept"]
    owners = {row["pex"]: name for name, pack in packs.items() for row in pack.get("scripts", [])}
    assert len(owners) == 68
    assert owners["Scripts/defaultsetStageTrigSCRIPT.pex"] == "core"
    assert owners["Scripts/CHMorihausMemoryTriggerScript.pex"] == "vigilant"
    assert owners["Scripts/OCW_Training_Player.pex"] == "college"
    assert "Scripts/DA01PortalofSoulsScript.pex" not in owners
    for pack in packs.values():
        for row in pack.get("scripts", []):
            assert len(row["upstream_pex_sha256"]) == len(row["patch_sha256"]) == 64


def test_stage_only_pack_derives_its_required_plugin(monkeypatch):
    monkeypatch.setattr(write_packs, "STAGE_CONFIRMS", [{
        "quest": "Skyrim.esm:000001", "destination": "NewRealm.esp:000123",
    }])
    pack = write_packs.build()["newrealm"]
    assert pack["requires"] == ["NewRealm.esp"]


def test_stage_route_cannot_mix_unrelated_mod_families(monkeypatch):
    monkeypatch.setattr(write_packs, "STAGE_CONFIRMS", [{
        "quest": "One.esp:000001", "destination": "Two.esp:000123",
    }])
    with pytest.raises(ValueError):
        write_packs.build()
