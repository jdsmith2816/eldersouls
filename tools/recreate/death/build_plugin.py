"""Generate issue #228's Death records without editing the source plugin in place, and the Statue of Mara's warning
plugin for starts whose first respawn point is deferred."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import wave

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "tools/reconstruct"))
from esp_edit import Group, Plugin, Record
from paths import GAME, MO2
from build_realm_policy import generate, POLICY_SCRIPT
from domain_slots import VIGILANT_PLUGIN as VIGILANT, load as load_slots
import start_claims
import build_marker

NAME = "Elder Souls - Death.esp"
OWN = 0x0E000000
MAIN = OWN | 0xDC56B
GRAVE_LIGHT = OWN | 0xEA4AF
GRAVE_LIGHT_REF = OWN | 0xEA4B0
SAFE_REF = OWN | 0xEA4A3
WAREHOUSE = OWN | 0x18C2F
CAPTURE_REF = OWN | 0xEA4A8
# The statue warnings are two light plugins so a list can ship LAL without New Beginnings.
# Elder Souls - Death.esp masters neither.
OLD_STATUE = "Elder Souls - Statue Warning.esp"
STATUE_LAL = "Elder Souls - Statue Warning - LAL.esp"
STATUE_NB = "Elder Souls - Statue Warning - New Beginnings.esp"
STATUES = (STATUE_LAL, STATUE_NB)
STATUE_TOPICS = {start_claims.WARN_CELL: ("ESDeathWarnCell", 0x800), start_claims.WARN_HERE: ("ESDeathWarnHere", 0x802),
                 start_claims.WARN_HELGEN: ("ESDeathHelgen", 0x804)}
# The list's Fuz Ro D'oh setting (WordsPerSecondSilence in its INI from the MCM Configuration mod).
WORDS_PER_SECOND = 2
XWMA_ENCODE = GAME / "Tools/LipGen/LipGenerator/xWMAEncode.exe"


def original_source(stage: Path) -> Path:
    preserved = stage / "original" / NAME
    return preserved if preserved.exists() else MO2 / "mods/Elder Souls - Death" / NAME


def u32(value):
    return struct.pack("<I", value)


def ztext(value):
    return value.encode("cp1252") + b"\0"


def wtext(value):
    data = value.encode("cp1252")
    return struct.pack("<H", len(data)) + data


def obj(fid, alias=-1):
    return struct.pack("<HhI", 0, alias, fid)


def script(name, properties):
    data = wtext(name) + struct.pack("<BH", 0, len(properties))
    for prop, value in properties.items():
        if isinstance(value, float):
            data += wtext(prop) + b"\x04\x01" + struct.pack("<f", value)
        else:
            target = obj(*value) if isinstance(value, tuple) else obj(value)
            data += wtext(prop) + b"\x01\x01" + target
    return data


def vmad(name, properties, player_alias=False):
    data = struct.pack("<HHH", 5, 2, 1) + script(name, properties)
    if player_alias:
        data += struct.pack("<BHHH", 2, 0, 0, 1)
        data += obj(MAIN, 2) + struct.pack("<HHH", 5, 2, 1)
        data += script("ElderSouls_Death_PlayerAliasScript", {"Controller": MAIN})
    return data


def new_record(kind, fid, subs, flags=0):
    record = Record(kind.encode() + struct.pack("<III", 0, flags, fid) + struct.pack("<IHH", 0, 44, 0))
    record.subs = subs
    record.dirty = True
    return record

def drop_ignored_condition(records):
    """The kill monitor's IsInList condition is the only reader of FormList 0EA4A0. The pack check replaces it."""
    monitor = records[OWN | 0xEA49F]
    subs = []
    dropped = False
    for tag, data in monitor.subs:
        if tag == b"CTDA" and not dropped and len(data) >= 10 and struct.unpack_from("<H", data, 8)[0] == 372:
            dropped = True
            continue
        subs.append((tag, data))
    if not dropped:
        raise ValueError("Kill monitor IsInList condition is already gone")
    fixed = []
    for tag, data in subs:
        if tag == b"CITC":
            data = struct.pack("<I", struct.unpack_from("<I", data)[0] - 1)
        fixed.append((tag, data))
    monitor.subs = fixed
    monitor.dirty = True





def build(source: Path, output: Path, scan_cache: Path = start_claims.RECORDS,
          marker_source: Path = build_marker.SOURCE, marker_variant: str = build_marker.DEFAULT_VARIANT):
    plugin = Plugin(source)
    marker = build_marker.build(marker_source, output.parent.parent / "marker" / build_marker.MODEL, marker_variant)
    realm = generate(output.parent.parent / "generated-source")
    if len(plugin.masters) != 14 or plugin.masters[1] != "Dawnguard.esm":
        raise ValueError("Unexpected Death master layout")
    records = {record.fid: record for record in plugin.records()}
    original = {fid: record.to_bytes() for fid, record in records.items()}
    main = records[MAIN]
    main.set(b"VMAD", vmad("ElderSouls_DeathScript", {
        "MQ101": 0x3372B,
        "ElderSouls_Death_DeathMarkerActivator": OWN | 0xC8167,
        "ElderSouls_Death_ElderScroll": OWN | 0x83F4,
        "ElderSouls_Death_ElderScrollAlias": (MAIN, 0),
        "ElderSouls_Death_PlayerGold": OWN | 0xD746A,
        "Gold001": 0xF, "PlayerRef": 0x14,
        "XMarkerElderSoulsDeathRespawn": OWN | 0xB8E5E,
        "GraveAlias": (MAIN, 1), "GraveLightRef": GRAVE_LIGHT_REF, "SafeGroundRef": SAFE_REF,
        **dict(zip(("GraveLightX", "GraveLightY", "GraveLightZ"), marker["light"]["offset"])),
        "TeleportMarker": OWN | 0xFB45,
        "CalmSpell": OWN | 0xFB4A, "CureSpell": OWN | 0x14C51,
        "DeathScreen": OWN | 0xD62,
        "BlackHold": 0xF756E,
        "FadeOut": 0xF756D, "FadeIn": 0xF756F, "CaptureRef": CAPTURE_REF,
        "WarnedLocations": OWN | 0xEA4A5,
        "LocTypeJail": 0x1CD59,
        "NoRespawnWarning": OWN | 0xEA4A9,
        "RealmPolicy": MAIN, "InitialCheckpointRef": OWN | 0xEA4AC,
        "EntryWarning": OWN | 0xEA4AE, "LocTypePlayerHouse": 0xFC1A3,
    }, player_alias=True))
    data = main.get(b"VMAD")
    main.set(b"VMAD", data[:4] + struct.pack("<H", 2) +
             script(POLICY_SCRIPT, {}) + data[6:])
    main.set(b"FULL", ztext("Lost gold"))
    # Replace this quest's objective/alias section, keeping all preceding quest data.
    next_alias = next(i for i, (tag, _) in enumerate(main.subs) if tag in (b"QOBJ", b"ANAM"))
    main.subs = main.subs[:next_alias] + [
        (b"QOBJ", struct.pack("<H", 10)), (b"FNAM", u32(0)),
        (b"NNAM", ztext("Recover your lost gold")), (b"QSTA", struct.pack("<iB3x", 1, 1)),
        (b"ANAM", u32(3)),
        (b"ALST", u32(0)), (b"ALID", ztext("ElderSouls_Death_ElderScroll")),
        (b"FNAM", u32(4)), (b"ALFR", u32(OWN | 0x1B419)), (b"VTCK", u32(0)), (b"ALED", b""),
        (b"ALST", u32(1)), (b"ALID", ztext("Grave")), (b"FNAM", u32(0x82)), (b"VTCK", u32(0)), (b"ALED", b""),
        (b"ALST", u32(2)), (b"ALID", ztext("Player")), (b"FNAM", u32(0)),
        (b"ALFR", u32(0x14)), (b"VTCK", u32(0)), (b"ALED", b""),
    ]
    main.dirty = True
    records[OWN | 0xC8167].set(b"VMAD", vmad("ElderSouls_Death_DeathMarkerScript", {"ElderSouls_Death": MAIN}))
    records[OWN | 0xC8167].set(b"MODL", ztext(marker["model"].removeprefix("meshes/").replace("/", "\\")))
    records[OWN | 0xEA49E].set(b"VMAD", vmad("ElderSouls_Death_KillTrackerScript", {
        "PlayerRef": 0x14, "Gold001": 0xF, "SkeeverFaction": 0x330B1,
        "ChickenFaction": 0xB2849, "HunterPreyFaction": 0xF1ABC,
    }))
    records[OWN | 0x83F4].set(b"VMAD", vmad("ElderSouls_Death_ElderScrollSaveScript", {
        "IdleReadElderScroll": 0xEC9D0, "OBJElderScrollBlindIn2D": 0x10A95A,
        "PlayerRef": 0x14, "FXReadElderScrollEffect": 0x44F20,
        "FXReadScrollsBlindImod": 0x44F3F, "ElderScrollHandAttachArmor": 0xF71DF,
        "ElderSouls_Death_ElderScroll": OWN | 0x1B419, "OBJElderScrollBlindOut2D": 0x10A95B,
        "ElderSouls_Death_SaveMarker": OWN | 0x1B416, "IdleStop": 0xE4242, "Controller": MAIN,
    }))
    # The 1.5.3 phoenix hook, its training messages, and records nothing reads: the spoof_Mode globals,
    # the unused HealAll effect, and the GoldRequired global the training panel replaced.
    retired = {OWN | local for local in (0x9063C, 0xAA0A, 0xAA0E, 0xA4A5A, 0xAA0B, 0x9A841, 0xCD266, 0x1827, 0x1D8A, 0x1D8B,
                                         0xE166C, 0xE166D, 0xE166E, 0xE1670, 0x3E8B, 0xDC56C, 0xEA4A0, 0xEA4A1, 0xEA4A2, 0xEA4A6, 0xEA4AA, 0xEA4AB)}
    retired |= {0x44C, 0x44D, 0x44E, 0x44F, 0x451, 0x452, 0x453, 0x454, 0x455, 0x457, 0x458, 0x459, 0x45A, 0x45B, 0x45C,
                0xFEAD5, 0xFEAD6, 0xFEAD7, 0xFEAD8, 0xFEAD9, 0xFEADA}
    def remove_retired(nodes):
        nodes[:] = [node for node in nodes if not isinstance(node, Record) or node.fid not in retired]
        for node in nodes:
            if isinstance(node, Group):
                remove_retired(node.children)
    remove_retired(plugin.nodes)
    drop_ignored_condition(records)

    kept = []
    skip_data = False
    for tag, data in plugin.header.subs:
        if skip_data:
            skip_data = False
            continue
        if tag == b"MAST" and data.rstrip(b"\0") == b"Adamant.esp":
            skip_data = True
            continue
        kept.append((tag, data))
    plugin.header.subs = kept
    plugin.header.dirty = True
    records[OWN | 0xD746A].set(b"FNAM", b"l")
    light = new_record("LIGH", GRAVE_LIGHT, [(b"EDID", ztext("ElderSouls_Death_GraveLight")),
        (b"OBND", struct.pack("<6h", 0, 0, 0, 0, 0, 0)),
        (b"DATA", struct.pack("<iI4BI6fIf", -1, marker["light"]["radius"], *marker["light"]["rgb"], 0,
                             0x9, 1.0, 90.0, 1.0, 1.2, 0.08, 0.0, 0, 0.0)),
        (b"FNAM", struct.pack("<f", marker["light"]["fade"]))])
    light_ref = new_record("REFR", GRAVE_LIGHT_REF, [(b"EDID", ztext("ElderSouls_Death_GraveLightRef")),
        (b"NAME", u32(GRAVE_LIGHT)), (b"DATA", struct.pack("<6f", 900, 1100, 6600, 0, 0, 0))], 0xC00)
    group_header = next(node.header for node in plugin.nodes if isinstance(node, Group))
    light_group_index = next(index for index, node in enumerate(plugin.nodes)
                             if isinstance(node, Group) and node.header[8:12] == b"STAT")
    plugin.nodes.insert(light_group_index, Group(group_header[:8] + b"LIGH" + group_header[12:], [light]))
    safe_ref = new_record("REFR", SAFE_REF, [(b"EDID", ztext("ElderSouls_Death_SafeGroundRef")),
                         (b"NAME", u32(0x3B)), (b"DATA", struct.pack("<6f", 900, 1100, 6600, 0, 0, 0))], 0x400)
    capture_ref = new_record("REFR", CAPTURE_REF, [(b"EDID", ztext("ElderSouls_Death_CaptureRef")),
                            (b"NAME", u32(0x3B)), (b"DATA", struct.pack("<6f", 900, 1100, 6600, 0, 0, 0))], 0x400)
    initial_ref = new_record("REFR", OWN | 0xEA4AC, [(b"EDID", ztext("ElderSouls_Death_InitialCheckpointRef")),
                            (b"NAME", u32(0x3B)), (b"DATA", struct.pack("<6f", 900, 1100, 6600, 0, 0, 0))], 0x400)
    brazier = new_record("ACTI", OWN | 0xEA4AD, [(b"EDID", ztext("ElderSouls_Death_CheckpointBrazier")),
        (b"FULL", ztext("Light bonfire")), (b"MODL", ztext(r"Architecture\WhiteRun\WRClutter\WRBrazier01.nif")),
        (b"VMAD", vmad("ElderSouls_Death_CheckpointScript", {"Controller": MAIN}))])
    lists = [new_record("FLST", OWN | local, [(b"EDID", ztext(name))]) for local, name in (
        (0xEA4A5, "ElderSouls_Death_WarnedLocations"),
    )]
    policy = json.loads((HERE / "guard_policy.json").read_text())
    warning = new_record("MESG", OWN | 0xEA4A9, [(b"EDID", ztext("ElderSouls_Death_NoRespawnWarning")),
                         (b"DESC", ztext(policy["warning"])), (b"INAM", u32(0)),
                         (b"DNAM", u32(1)), (b"ITXT", ztext("Continue"))])
    entry_warning = new_record("MESG", OWN | 0xEA4AE, [(b"EDID", ztext("ElderSouls_Death_EntryWarning")),
        (b"DESC", ztext(policy["warning"])), (b"INAM", u32(0)), (b"DNAM", u32(1)),
        (b"ITXT", ztext("Enter")), (b"ITXT", ztext("Turn back"))])
    def install(nodes):
        for node in nodes:
            if not isinstance(node, Group):
                continue
            label, kind = struct.unpack_from("<Ii", node.header, 8)
            if kind == 0 and node.header[8:12] == b"ACTI":
                node.children.append(brazier)
            if kind == 8 and label == WAREHOUSE:
                node.children += [light_ref, safe_ref, capture_ref, initial_ref]
            if kind == 0 and node.header[8:12] == b"FLST":
                node.children += lists
            if kind == 0 and node.header[8:12] == b"MESG":
                node.children.append(warning)
                node.children.append(entry_warning)
            install(node.children)
    install(plugin.nodes)
    def node_count(nodes):
        return sum(1 + (node_count(node.children) if isinstance(node, Group) else 0) for node in nodes)
    version, _, next_id = struct.unpack("<fII", plugin.header.get(b"HEDR"))
    plugin.header.set(b"HEDR", struct.pack("<fII", version, node_count(plugin.nodes) - 1,
        max(next_id, 0xEA600 + len(load_slots()["checkpoints"]), 0xEB000 + len(load_slots()["domains"]))))
    output.parent.mkdir(parents=True, exist_ok=True)
    intermediate = output.parent / "base" / NAME
    intermediate.parent.mkdir(exist_ok=True)
    plugin.save(intermediate)
    sys.path.insert(0, str(ROOT / "tools/fix"))
    from groupb import providers
    active = list(map(str, providers(MO2)))
    plan = output.parent / "guard-plan.json"
    plan.write_text(json.dumps({"Input": str(intermediate), "Output": str(output),
        "Policy": str(HERE / "guard_policy.json"), "Realm": str(Path(realm["source"]).parent / "realm-records.json"),
        "Providers": active,
        "Report": str(output.parent / "guard-records.json"), "Dialogue": str(HERE / "dialogue_overrides.json"),
        "PatchRoot": str(ROOT / "plugins/elder-souls-death"), "PatchedSources": str(ROOT / ".scratch/death-entry/source"),
        "Audit": str(output.parent.parent / "say-once-audit.md"),
        "Vigilant": str(output.parent / VIGILANT)}), encoding="utf-8")
    with (output.parent / "guard-build.log").open("w", encoding="utf-8") as log:
        subprocess.run(["dotnet", "run", "--project", str(HERE / "GuardRecords"), "--", str(plan)],
                       stdout=log, stderr=subprocess.STDOUT, check=True)
    changed = [f"{r.fid:08X}" for r in plugin.records() if original.get(r.fid) != r.to_bytes()]
    result = {"output_sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
              "records": len(list(Plugin(output).records())), "changed_records": changed, "retired_records": [f"{fid:08X}" for fid in sorted(retired)],
              "marker": marker, "runtime_verified": False,
              "statue": build_statue(output.parent, active, scan_cache, policy["statue_warnings"])}
    (output.parent / "plugin.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))
    return result


def silent_fuz(text: str, path: Path) -> float:
    """A silent voice file as long as Fuz Ro D'oh would show the unvoiced line, so the subtitle stays readable without it."""
    seconds = min(10.0, len(text.split()) / WORDS_PER_SECOND + 1)
    with tempfile.TemporaryDirectory() as folder:
        wav, xwm = Path(folder) / "silence.wav", Path(folder) / "silence.xwm"
        with wave.open(str(wav), "wb") as stream:
            stream.setnchannels(1)
            stream.setsampwidth(2)
            stream.setframerate(44100)
            stream.writeframes(b"\0\0" * round(44100 * seconds))
        subprocess.run([str(XWMA_ENCODE), "-b", "48000", str(wav), str(xwm)], check=True, capture_output=True)
        path.parent.mkdir(parents=True, exist_ok=True)
        # FUZ: magic, version 1, lip size 0 (the line carries the No LIP File flag, as LAL's statue lines do), then xWMA.
        path.write_bytes(struct.pack("<4sII", b"FUZE", 1, 0) + xwm.read_bytes())
    return seconds


def build_statue(folder: Path, active: list[str], records: Path, texts: dict) -> dict:
    """One light plugin per start mod, each with the warnings for that mod's deferred starts."""
    warnings = start_claims.statue_warnings(start_claims.stage_rows(records, folder / "guard-records.json"))
    skip = {name.casefold() for name in (*STATUES, OLD_STATUE)}
    providers = [path for path in active if Path(path).name.casefold() not in skip]
    parts = []
    voice = []
    for name, owner in ((STATUE_LAL, start_claims.LAL), (STATUE_NB, start_claims.NB)):
        owned = [row for row in warnings if row["info"].startswith(owner + ":")]
        if not owned:
            raise ValueError(f"{name} has no deferred-start warnings")
        kinds = {row["kind"] for row in owned}
        stem = Path(name).stem
        plan = folder / f"statue-plan-{stem}.json"
        report_path = folder / f"statue-records-{stem}.json"
        plan.write_text(json.dumps({
            "Providers": providers, "Output": str(folder / name), "Report": str(report_path), "After": NAME,
            "Quest": f"{start_claims.LAL}:000DAF", "Speaker": f"{start_claims.LAL}:00C179",
            "Branch": f"{start_claims.LAL}:00C70B",
            "Topics": [{"Kind": kind, "Edid": edid, "Topic": f"{topic:06X}", "Info": f"{topic + 1:06X}", "Text": texts[kind]}
                       for kind, (edid, topic) in STATUE_TOPICS.items() if kind in kinds],
            "Warnings": owned,
        }, indent=1), encoding="utf-8")
        with (folder / f"statue-build-{stem}.log").open("w", encoding="utf-8") as log:
            subprocess.run(["dotnet", "run", "--project", str(HERE / "GuardRecords"), "--", "statue", str(plan)],
                           stdout=log, stderr=subprocess.STDOUT, check=True)
        report = json.loads(report_path.read_text(encoding="utf-8"))
        part_voice = []
        for row in report["voice_files"]:
            path = folder / row["path"]
            seconds = silent_fuz(row["text"], path)
            part_voice.append({"path": row["path"], "seconds": seconds,
                               "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
        voice.extend(part_voice)
        parts.append({"plugin": name, "sha256": hashlib.sha256((folder / name).read_bytes()).hexdigest(),
                      "warned_infos": len(owned), "masters": report["masters"], "voice": part_voice})
    leftover = [row["info"] for row in warnings
                if not row["info"].startswith((start_claims.LAL + ":", start_claims.NB + ":"))]
    if leftover:
        raise ValueError("Statue warnings belong to an unexpected plugin: " + ", ".join(leftover))
    return {"plugins": [part["plugin"] for part in parts], "parts": parts, "voice": voice,
            "warned_infos": sum(part["warned_infos"] for part in parts)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=original_source(ROOT / ".scratch/death-fix"))
    parser.add_argument("--out", type=Path, default=ROOT / ".scratch/death-fix/plugin" / NAME)
    parser.add_argument("--records", type=Path, default=start_claims.RECORDS,
                        help="the death audit's scan cache, which start_claims classifies the starts from")
    parser.add_argument("--marker-source", type=Path, default=build_marker.SOURCE)
    parser.add_argument("--marker-variant", choices=build_marker.STYLES, default=build_marker.DEFAULT_VARIANT)
    args = parser.parse_args()
    if args.source.resolve() == args.out.resolve():
        raise ValueError("Generate to a separate file")
    build(args.source, args.out, args.records, args.marker_source, args.marker_variant)



if __name__ == "__main__":
    main()
