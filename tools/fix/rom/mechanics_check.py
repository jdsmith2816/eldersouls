"""Assert the backport's mechanical fields against installed 3.8.0 records."""
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools/reconstruct"))
from esp_edit import Plugin

TAGS = {
    "GLOB": [b"FLTV"], "MGEF": [b"DATA", b"CTDA"],
    "ENCH": [b"ENIT", b"EFID", b"EFIT", b"CTDA"],
    "SPEL": [b"SPIT", b"EFID", b"EFIT", b"CTDA"],
    "PERK": [b"CTDA", b"EPFD", b"EPFT", b"DATA", b"PRKE", b"PRKC", b"PRKF"],
    "ARMO": [b"EITM", b"ETYP", b"BOD2", b"BODT", b"DNAM", b"DATA"],
    "ARMA": [b"MODL"],
    "WEAP": [b"EITM", b"EAMT", b"ETYP", b"DATA", b"DNAM", b"CRDT"],
    "NPC_": [b"ACBS", b"DNAM", b"AIDT", b"SNAM", b"SPLO"],
    "ALCH": [b"ENIT", b"EFID", b"EFIT"],
}
EXCEPTIONS = {
    0x000FF9F7: {b"DATA"}, 0x0421E638: {b"DATA"}, 0x04232A44: {b"DATA"},
    0x044D4269: set(TAGS["PERK"]), 0x040E4647: set(TAGS["PERK"]),
    0x042C07A1: set(TAGS["NPC_"]), 0x000FEE36: {b"CTDA"},
}
REMOVED_GLOBALS = {0x0427E96E, 0x04334F53}


def check(work: Path, original: Path, output_root: Path | None = None):
    checked = []
    errors = []
    output = (output_root or work / "out") / "Reliquary of Myth - Artifact Overhaul"
    for name in ["Reliquary of Myth.esp", "RoM - Dragon Priest Masks Pack.esp"]:
        old, classic = Plugin(original / name), Plugin(output / name)
        if old.masters != classic.masters:
            raise ValueError(f"Unexpected master-table change in {name}")
        records = {r.fid: r for r in classic.records()}
        for record in old.records():
            tags = TAGS.get(record.type, [])
            if not tags or (name == "Reliquary of Myth.esp" and record.fid in REMOVED_GLOBALS):
                continue
            result = records.get(record.fid)
            if result is None:
                errors.append(dict(plugin=name, record=f"{record.fid:08X}", error="Missing baseline mechanical record"))
                continue
            if result.flags != record.flags:
                errors.append(dict(plugin=name, record=f"{record.fid:08X}", error="Changed record flags"))
            exceptions = EXCEPTIONS.get(record.fid, set()) if name == "Reliquary of Myth.esp" else set()
            for tag in tags:
                if tag in exceptions:
                    continue
                a = [value for key, value in record.subs if key == tag]
                b = [value for key, value in result.subs if key == tag]
                checked.append(dict(plugin=name, record=f"{record.fid:08X}", editor_id=record.text(b"EDID"), field=tag.decode()))
                if a != b:
                    errors.append(dict(plugin=name, record=f"{record.fid:08X}", editor_id=record.text(b"EDID"), field=tag.decode()))
    assembly = work / "verification/pex"
    instructions = {
        "esclassic_harkon": [r"CallMethod Mod .* 5\.000000", r"FDivide .* 100\.000000"],
        "esclassic_razor": [r"CallMethod DamageActorValue .*1000", r"CallMethod Kill"],
        "rom_mg07_magnusbeamramp_script": [r"Assign ChargeAmount 50\.000000"],
        "rom_dlc2_tentacleeffect_script": [r"CallStatic utility Wait .* 5\.000000"],
        "rom_da11_wardtoggle_script": [r"CallMethod SetValue ::ROM_DA11_WardMagnitude_Global_var .* 50\.000000"],
    }
    for name, patterns in instructions.items():
        text = (assembly / (name + ".disassemble.pas")).read_text(encoding="utf-8", errors="replace")
        for pattern in patterns:
            if not re.search(pattern, text):
                errors.append(dict(script=name, missing_instruction=pattern))
    trap = (assembly / "rom_da10_soultrap_script.disassemble.pas").read_text(encoding="utf-8", errors="replace")
    if not (trap.index("CallMethod SecurePermission") < trap.index("CallMethod TrapSoul")):
        errors.append(dict(script="rom_da10_soultrap_script", error="Soul trap runs outside the lock"))
    phial = (assembly / "ms12whitephialscript.disassemble.pas").read_text(encoding="utf-8", errors="replace")
    empty = phial[phial.index(".state Empty"):]
    empty = empty[:empty.index(".endState")]
    if "CallMethod Realign" not in empty or "ROM_MS12_PhialIsFullyRepaired_Global" in empty:
        errors.append(dict(script="ms12whitephialscript", error="Empty phial still requires re-enchanting"))
    frenzy = (assembly / "esclassic_bloodfrenzy.disassemble.pas").read_text(encoding="utf-8", errors="replace")
    if "SetPlayerAIDriven" in frenzy or "DisablePlayerControls" in frenzy:
        errors.append(dict(script="esclassic_bloodfrenzy", error="Player-control takeover is not a 3.8 mechanic"))
    (work / "verification/mechanics.json").write_text(json.dumps(dict(checked_fields=checked, errors=errors), indent=2), encoding="utf-8")
    print(f"Baseline mechanical field assertions: {len(checked)}; errors: {len(errors)}")
    if errors:
        raise ValueError("Mechanics checks failed; see verification/mechanics.json")


if __name__ == "__main__":
    check(ROOT / ".scratch/groupb/rom", ROOT / "MO2/mods/Reliquary of Myth - Artifact Overhaul")
