"""Verify generated Death records, compiled bindings, and repeatable output."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys
import tomllib

from build_plugin import HERE, NAME, OLD_STATUE, ROOT, STATUES, VIGILANT, WORDS_PER_SECOND, build, original_source
sys.path.insert(0, str(ROOT / "tools/fix"))
from groupb import audit, providers
sys.path.insert(0, str(ROOT / "tools/fix/serana"))
from pex import read_pex
from esp_edit import Plugin
from paths import MO2
from build_screen import TEXTURE_SHA256, verify_movie
import build_marker


def scripts(data, main):
    pos = 0
    def take(fmt):
        nonlocal pos
        values = struct.unpack_from("<" + fmt, data, pos)
        pos += struct.calcsize("<" + fmt)
        return values[0] if len(values) == 1 else values
    def text():
        nonlocal pos
        size = take("H")
        value = data[pos:pos + size].decode("cp1252")
        pos += size
        return value
    def entries(count):
        result = []
        for _ in range(count):
            name = text()
            take("B")
            properties = {}
            for _ in range(take("H")):
                prop = text()
                kind, _ = take("BB")
                if kind == 1:
                    _, alias, form = take("HhI")
                    properties[prop.casefold()] = (form, alias)
                elif kind == 2:
                    text()
                elif kind == 4:
                    properties[prop.casefold()] = take("f")
                elif kind in (3, 5):
                    take({3: "i", 5: "B"}[kind])
                else:
                    raise ValueError(f"Unsupported VMAD property {name}.{prop}: {kind}")
            result.append((name, properties))
        return result
    version, fmt, count = take("HHH")
    assert (version, fmt) == (5, 2)
    result = entries(count)
    if pos < len(data):
        extra, fragments = take("BH")
        assert (extra, fragments, text()) == (2, 0, "")
        for _ in range(take("H")):
            _, alias, form, version, fmt, count = take("HhIHHH")
            assert (form, alias, version, fmt) == (main, 2, 5, 2)
            result.extend(entries(count))
    assert pos == len(data)
    return result

def form_ref(plugin, fid):
    index = fid >> 24
    local = fid & 0xFFFFFF
    name = plugin.masters[index] if index < len(plugin.masters) else "SELF"
    return f"{name}:{local:06X}"


def ignored_source_ids(path):
    plugin = Plugin(path)
    record = next(item for item in plugin.records() if item.raw[:4] == b"FLST" and (item.fid & 0xFFFFFF) == 0xEA4A0)
    return {form_ref(plugin, struct.unpack_from("<I", data)[0]) for tag, data in record.subs if tag == b"LNAM"}


def ignored_pack_ids():
    found = set()
    for path in (ROOT / "plugins/elder-souls-death/packs").glob("*.json"):
        found.update(json.loads(path.read_text(encoding="utf-8")).get("ignored_targets", []))
    expected = {row["id"] for row in json.loads((HERE / "ignored_targets.json").read_text(encoding="utf-8"))["forms"]}
    assert found == expected, sorted(found ^ expected)
    return found



def verify(stage: Path):
    path = stage / "plugin" / NAME
    repeat = stage / "repeat" / NAME
    marker = json.loads((stage / "plugin/plugin.json").read_text())["marker"]
    marker_data = (stage / "marker" / marker["model"]).read_bytes()
    assert hashlib.sha256(marker_data).hexdigest() == marker["output_sha256"]
    assert marker_data == build_marker.repair(Path(marker["source"]).read_bytes(), marker["variant"])
    build(original_source(stage), repeat, marker_source=Path(marker["source"]), marker_variant=marker["variant"])
    assert path.read_bytes() == repeat.read_bytes(), "Generator is not idempotent"
    plugin = Plugin(path)
    records = {record.fid: record for record in plugin.records()}
    prefix = len(plugin.masters) << 24
    main = prefix | 0xDC56B
    light = prefix | 0xEA4AF
    light_ref = prefix | 0xEA4B0
    safe_ref = prefix | 0xEA4A3
    assert struct.unpack("<H", records[main].get(b"QOBJ"))[0] == 10
    assert struct.unpack("<iB3x", records[main].get(b"QSTA")) == (1, 1)
    aliases = [struct.unpack("<I", value)[0] for tag, value in records[main].subs if tag == b"ALST"]
    assert aliases == [0, 1, 2]
    assert records[light_ref].flags & 0xC00 == 0xC00
    assert struct.unpack("<I", records[light_ref].get(b"NAME"))[0] == light
    assert prefix | 0xEA4A1 not in records and prefix | 0xEA4A2 not in records
    assert records[safe_ref].flags & 0x400
    light_data = records[light].get(b"DATA")
    assert struct.unpack_from("<I", light_data, 4)[0] == marker["light"]["radius"]
    assert list(light_data[8:11]) == marker["light"]["rgb"]
    assert struct.unpack_from("<I", light_data, 12)[0] == 0x9
    assert struct.unpack_from("<3f", light_data, 28) == tuple(
        struct.unpack("<f", struct.pack("<f", value))[0] for value in (1.2, 0.08, 0.0))
    assert records[light].get(b"FNAM") == struct.pack("<f", marker["light"]["fade"])
    controller_binding = next(properties for name, properties in scripts(records[main].get(b"VMAD"), main)
                              if name.casefold() == "eldersouls_deathscript")
    for prop, offset in zip(("gravelightx", "gravelighty", "gravelightz"), marker["light"]["offset"]):
        assert isinstance(controller_binding[prop], float) and controller_binding[prop] == offset
    assert records[prefix | 0xC8167].text(b"MODL") == r"ElderSoulsDeath\DeathMarkerFire.nif"
    realm = json.loads((stage / "generated-source/realm-records.json").read_text())
    assert prefix | 0xEA4A6 not in records and prefix | 0xEA4AA not in records and prefix | 0xEA4AB not in records
    assert prefix | 0xEA4A0 not in records
    monitor = records[prefix | 0xEA49F]
    conditions = [data for tag, data in monitor.subs if tag == b"CTDA"]
    assert len(conditions) == 1 and struct.unpack_from("<H", conditions[0], 8)[0] == 72
    assert ignored_pack_ids() == ignored_source_ids(original_source(stage))
    assert plugin.masters == ["Skyrim.esm"]
    assert prefix | 0xEA4A4 not in records and prefix | 0xEA4A7 not in records
    assert [data.rstrip(b"\0").decode("cp1252") for tag, data in records[prefix | 0xEA4AE].subs if tag == b"ITXT"] == ["Enter", "Turn back"]
    topic_infos = []
    def collect_topic_infos(nodes):
        for node in nodes:
            if hasattr(node, "children"):
                label, kind = struct.unpack_from("<Ii", node.header, 8)
                if kind == 7 and label >> 24 < len(plugin.masters):
                    topic_infos.extend(child.fid for child in node.children)
                collect_topic_infos(node.children)
    collect_topic_infos(plugin.nodes)
    assert topic_infos == [], "Core plugin must not override another plugin's topic infos"
    assert prefix | 0xEA500 not in records and prefix | 0xEA600 not in records
    assert VIGILANT not in plugin.masters
    dialogue, placements = verify_vigilant(stage, realm)
    _, _, next_id = struct.unpack("<fII", plugin.header.get(b"HEDR"))
    assert next_id > max(record.fid & 0xFFFFFF for record in records.values() if record.fid >> 24 == len(plugin.masters))
    compiled = json.loads((stage / "compiled/compile.json").read_text())
    assert hashlib.sha256((ROOT / compiled["override_manifest"]).read_bytes()).hexdigest() == compiled["override_manifest_sha256"]
    menu = json.loads((stage / "menu/menu.json").read_text())
    assert hashlib.sha256((ROOT / "tools/recreate/death/src/TrainingPanel.as").read_bytes()).hexdigest() == menu["source_sha256"]
    assert hashlib.sha256((stage / "menu/eldersouls_training.swf").read_bytes()).hexdigest() == menu["output_sha256"]
    screen_root = stage / "screen"
    screen = json.loads((screen_root / "Interface/ElderSouls/screen-build.json").read_text())
    movie = verify_movie(screen_root / "Interface/ElderSouls/DeathScreen.swf")
    assert movie["sha256"] == screen["sha256"], "Death presentation movie differs from its build"
    assert hashlib.sha256((HERE / "src/DeathScreen.as").read_bytes()).hexdigest() == screen["sourceSha256"]
    assert hashlib.sha256((screen_root / "textures/ElderSoulsDeath/youdied.dds").read_bytes()).hexdigest() == TEXTURE_SHA256
    for row in compiled["scripts"]:
        source = ROOT / row["source"]
        assert hashlib.sha256(source.read_bytes()).hexdigest() == row["source_sha256"], source
        assert hashlib.sha256((stage / "compiled" / source.with_suffix(".pex").name).read_bytes()).hexdigest() == row["pex_sha256"]
    bindings = []
    for record in records.values():
        if not record.get(b"VMAD") or record.fid >> 24 != len(plugin.masters):
            continue
        for name, properties in scripts(record.get(b"VMAD"), main):
            if not name.casefold().startswith("eldersouls_death"):
                continue
            pex = read_pex((stage / "compiled" / (name + ".pex")).read_bytes())[name.casefold()]
            missing = set(properties) - set(pex["properties"])
            assert not missing, (name, missing)
            for prop, value in properties.items():
                if isinstance(value, float):
                    assert pex["properties"][prop].casefold() == "float", (name, prop)
                    continue
                fid, alias = value
                if pex["properties"][prop] == "referencealias":
                    assert fid == main and alias in aliases, (name, prop, fid, alias)
                else:
                    assert alias == -1, (name, prop, alias)
            bindings.append({"script": name, "record": f"{record.fid:08X}", "properties": len(properties)})
    # 1.6.1170 opens the Sleep menu from a bed without seating the player (TESFurniture::Activate), so the bed comes from
    # the native activation record, never from sit events or the player's furniture reference.
    controller = read_pex((stage / "compiled/ElderSouls_DeathScript.pex").read_bytes())["eldersouls_deathscript"]
    player_alias = read_pex((stage / "compiled/ElderSouls_Death_PlayerAliasScript.pex").read_bytes())["eldersouls_death_playeraliasscript"]
    assert "beamref" not in controller["properties"]
    assert controller["properties"]["gravelightref"] == "objectreference"
    assert ("esdeathnative", "lastactivatedbed") in controller["calls"]
    assert "getfurniturereference" not in controller["methods"], "The controller must not read the bed from the furniture reference"
    assert not {"onsit", "ongetup"} & player_alias["functions"], "The player alias must not track seating"
    assert "onenterbleedout" not in player_alias["functions"], "Other owners' bleedout must not start a respawn"
    assert ("esdeathnative", "isdeathpending") in controller["calls"]
    native = read_pex((stage / "compiled/ESDeathNative.pex").read_bytes())["esdeathnative"]
    assert not {"wasdeathfirstperson", "restoredeathcamerazoom"} & native["functions"]
    assert ("esdeathnative", "isstartblocked") in controller["calls"]
    statue = verify_statue(stage, plugin)
    skip = {name.casefold() for name in (*STATUES, OLD_STATUE, VIGILANT)}
    paths = [item for provider in providers(MO2) if provider.name.casefold() not in skip
             for item in ([path, stage / "plugin" / VIGILANT, *(stage / "plugin" / name for name in STATUES)]
                          if provider.name == NAME else [provider])]
    result = audit(paths, stage, "references")
    problems = [row for row in result["problems"] if row["Plugin"] in (NAME, VIGILANT, *STATUES)]
    assert not problems, problems
    summary = {"idempotent": True, "aliases": aliases, "objective": 10, "bindings": bindings,
               "typed_reference_problems": problems, "checkpoints": placements,
               "dialogue_overrides": dialogue, "statue_warning": statue, "runtime_verified": False}
    (stage / "verification.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


def xwma_seconds(data):
    """Decoded length of an xWMA stream: its last cumulative decoded-PCM byte count over the PCM byte rate."""
    assert data[:4] == b"RIFF" and data[8:12] == b"XWMA", "not an xWMA file"
    chunks, pos = {}, 12
    while pos + 8 <= len(data):
        tag, size = data[pos:pos + 4], struct.unpack_from("<I", data, pos + 4)[0]
        chunks[tag] = data[pos + 8:pos + 8 + size]
        pos += 8 + size + (size & 1)
    channels, rate = struct.unpack_from("<HI", chunks[b"fmt "], 2)
    return struct.unpack_from("<I", chunks[b"dpds"], len(chunks[b"dpds"]) - 4)[0] / (rate * 2 * channels)


def verify_vigilant(stage, realm):
    """The Say Once clears and the Coldharbour placement live in the light plugin, not the core."""
    path, repeat = stage / "plugin" / VIGILANT, stage / "repeat" / VIGILANT
    assert path.read_bytes() == repeat.read_bytes(), "VIGILANT plugin is not idempotent"
    plugin = Plugin(path)
    assert plugin.header.flags & 0x200, f"{VIGILANT} must be ESL-flagged"
    assert list(plugin.masters) == ["Skyrim.esm", "Vigilant.esm", NAME], list(plugin.masters)
    records = {record.fid: record for record in plugin.records()}
    own = len(plugin.masters)
    assert all(record.fid & 0xFFFFFF < 0x1000 for record in records.values() if record.fid >> 24 == own)
    def fid(identity):
        name, local = identity.split(":")
        index = own if name == VIGILANT else plugin.masters.index(name)
        return (index << 24) | int(local, 16)
    overrides = {fid(row["info"]): row for row in json.loads((HERE / "dialogue_overrides.json").read_text())["overrides"]}
    topic_infos = []
    def collect_topic_infos(nodes):
        for node in nodes:
            if hasattr(node, "children"):
                label, kind = struct.unpack_from("<Ii", node.header, 8)
                if kind == 7 and label >> 24 < own:
                    topic_infos.extend(child.fid for child in node.children)
                collect_topic_infos(node.children)
    collect_topic_infos(plugin.nodes)
    assert sorted(topic_infos) == sorted(overrides), "Topic overrides must hold only the reviewed infos"
    dialogue = []
    for info, row in overrides.items():
        flags = struct.unpack_from("<H", records[info].get(b"ENAM"))[0]
        conditions = sum(tag == b"CTDA" for tag, _ in records[info].subs)
        assert flags == row["flags"] & ~row["clear_flags"], row["info"]
        assert conditions == len(row["conditions"]) + len(row["add_conditions"]), row["info"]
        dialogue.append({"info": row["info"], "flags": f"0x{flags:04X}", "conditions": conditions})
    placements = []
    for checkpoint in realm["checkpoints"]:
        reference = records[fid(checkpoint["id"])]
        flame = records[fid(checkpoint["flame_id"])]
        assert reference.flags & 0x400 and bool(reference.flags & 0x800) == (not checkpoint["verified"])
        assert flame.flags & 0xC00 == 0xC00
        assert struct.unpack_from("<I", reference.get(b"NAME"))[0] == (plugin.masters.index(NAME) << 24) | 0xEA4AD
        assert struct.unpack_from("<I", flame.get(b"NAME"))[0] == 0x033DA9
        expected = [a + b for a, b in zip(checkpoint["position_xyz_radians"][:3], checkpoint["offset_xyz"])]
        assert reference.get(b"DATA")[:12] == struct.pack("<3f", *expected)
        parent = fid(checkpoint["cell"])
        def has_placement(nodes):
            for node in nodes:
                if hasattr(node, "children"):
                    label, kind = struct.unpack_from("<Ii", node.header, 8)
                    if kind == 8 and label == parent and any(getattr(child, "fid", None) == reference.fid for child in node.children):
                        return True
                    if has_placement(node.children):
                        return True
            return False
        assert has_placement(plugin.nodes), checkpoint
        placements.append({"id": checkpoint["id"], "cell": checkpoint["cell"], "verified": checkpoint["verified"],
                           "disabled": bool(reference.flags & 0x800)})
    return dialogue, placements

def verify_statue(stage, death):
    """Each statue plugin is a repeatable light plugin. Live Another Life's part does not master New Beginnings.
    The core plugin masters neither. Every warned info continues into its warning, and each warning has a silent
    voice file as long as its text needs."""
    folder, repeat = stage / "plugin", stage / "repeat"
    built = json.loads((folder / "plugin.json").read_text(encoding="utf-8"))["statue"]
    assert built["plugins"] == list(STATUES), built["plugins"]
    lal = "Alternate Start - Live Another Life.esp"
    new_beginnings = "Alternate Start - Live Another Life - New Beginnings.esp"
    assert lal not in death.masters, "Elder Souls - Death.esp must not master Live Another Life"
    assert new_beginnings not in death.masters, "Elder Souls - Death.esp must not master New Beginnings"
    texts = json.loads((HERE / "guard_policy.json").read_text(encoding="utf-8"))["statue_warnings"]
    voice = []
    overridden = {}
    masters = {}
    seen = {}
    by_plugin = {part["plugin"]: part for part in built["parts"]}
    for name in STATUES:
        assert (folder / name).read_bytes() == (repeat / name).read_bytes(), f"{name} is not idempotent"
        statue = Plugin(folder / name)
        assert statue.header.flags & 0x200, f"{name} must be ESL-flagged"
        own = len(statue.masters)
        assert all(record.fid & 0xFFFFFF < 0x1000 for record in statue.records() if record.fid >> 24 == own)
        report = json.loads((folder / f"statue-records-{Path(name).stem}.json").read_text(encoding="utf-8"))
        assert report["masters"] == list(statue.masters), name
        masters[name] = report["masters"]
        for row in report["topics"]:
            assert row["text"] == texts[row["kind"]], row
            seen[row["kind"]] = row["text"]
        for row in report["overrides"]:
            assert row["flags_after"] == f"0x{(int(row['flags_before'], 16) & ~1) | 0x40:04X}", row
            plugin, local = row["info"].split(":")
            overridden.setdefault(plugin, set()).add(f"{local}:{plugin}")
        for row in by_plugin[name]["voice"]:
            data = (folder / row["path"]).read_bytes()
            assert data == (repeat / row["path"]).read_bytes(), row["path"]
            magic, version, lip = struct.unpack_from("<4sII", data)
            assert (magic, version, lip) == (b"FUZE", 1, 0), row["path"]
            text = next(item["text"] for item in report["voice_files"] if item["path"] == row["path"])
            expected = min(10.0, len(text.split()) / WORDS_PER_SECOND + 1)
            seconds = xwma_seconds(data[12:])
            assert abs(seconds - expected) < 0.1, (row["path"], seconds, expected)
            voice.append({"path": row["path"], "seconds": round(seconds, 3)})
    assert seen == texts, seen
    assert new_beginnings not in masters[STATUES[0]], masters[STATUES[0]]
    assert lal in masters[STATUES[0]] and new_beginnings in masters[STATUES[1]], masters
    ledger = {row["mod"] + ".esp": set(row["affected"]) for row in tomllib.loads((ROOT / "tools/upgrade/fixes.toml").read_text(encoding="utf-8"))["fix"]
              if row["id"].startswith("death-statue-warning-")}
    assert ledger == overridden, f"tools/upgrade/fixes.toml death-statue-warning-* affected lists differ from the build: {overridden}"
    return {"masters": masters, "warned_infos": built["warned_infos"], "voice": voice}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", type=Path, default=ROOT / ".scratch/death-fix")
    verify(parser.parse_args().stage.resolve())
