"""Compile our scripts and narrowly modified, currently downloadable RoM scripts."""
from pathlib import Path
import hashlib
import shutil
import subprocess
import sys
import struct


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"Expected one source match for {old!r}")
    return text.replace(old, new, 1)


def normalized_header(data):
    if data[:8] != bytes.fromhex("fa57c0de03020001"):
        raise ValueError("Expected Skyrim PEX 3.2")
    cursor = 16
    strings = []
    for _ in range(3):
        size = struct.unpack_from(">H", data, cursor)[0]
        end = cursor + 2 + size
        strings.append(data[cursor:end])
        cursor = end
    return data[:8] + bytes(8) + strings[0] + bytes(4) + data[cursor:]


def build_scripts(root, extracted, target, work, compiler, imports):
    sys.path.insert(0, str(root / "tools/reconstruct"))
    from wjlib import BsaReader
    sources = work / "compile/source"
    sources.mkdir(parents=True, exist_ok=True)
    for group, archive in [("01 ROM - Core Files", "Reliquary of Myth.bsa"), ("01 ROM - DPM Files", "RoM - Dragon Priest Masks Pack.bsa")]:
        bsa = BsaReader(extracted / group / archive)
        try:
            for member in bsa.files:
                if member.endswith(".psc"):
                    (sources / member.split("\\")[-1]).write_bytes(bsa.read(member))
        finally:
            bsa.close()
    edits = {
        "rom_mg07_magnusbeamramp_script.psc": [("Float ChargeAmount = 25", "Float ChargeAmount = 50")],
        "rom_dlc2_tentacleeffect_script.psc": [("Utility.Wait(8.0)", "Utility.Wait(5.0)")],
        "rom_da11_wardtoggle_script.psc": [("ROM_DA11_WardMagnitude_Global.SetValue(25)", "ROM_DA11_WardMagnitude_Global.SetValue(50)")],
    }
    generated = []
    for name, replacements in edits.items():
        path = sources / name
        text = path.read_text(encoding="utf-8-sig")
        for old, new in replacements:
            text = replace_once(text, old, new)
        path.write_text(text, encoding="utf-8")
        generated.append(path)
    phial = sources / "ms12whitephialscript.psc"
    text = phial.read_text(encoding="utf-8-sig")
    start = text.index("State Empty\n")
    end = text.index("EndState", start) + len("EndState")
    text = text[:start] + '''State Empty
Event OnEquipped(Actor akActor)
    If akActor == Game.GetPlayer()
        (GetOwningQuest() as MS12PostQuestScript).Realign()
    EndIf
EndEvent
EndState''' + text[end:]
    phial.write_text(text, encoding="utf-8")
    generated.append(phial)
    soultrap = sources / "rom_da10_soultrap_script.psc"
    text = soultrap.read_text(encoding="utf-8-sig")
    text = replace_once(text, "0x05070E9F", "0x070E9F")
    start = text.index("Event OnDying(Actor akKiller)")
    lock_start = text.index("\t\t; Initiate lock", start)
    return_start = text.index("\t\t; Return Black Soul Gems", lock_start)
    recharge_start = text.index("\n\tElse\n", return_start)
    count_start = text.index("\n\tIf !ROM_DA10_MolagBalKillCounter_Quest", recharge_start)
    lock = text[lock_start:return_start].replace("\n\t\t", "\n\t")
    returns = text[return_start:recharge_start].replace("\n\t\t", "\n\t")
    returns = replace_once(returns, "\tSoulTrapController.ReleasePermission(CasterActor)",
                           "\tIf SoulTrapController != None\n\t\tSoulTrapController.ReleasePermission(CasterActor)\n\tEndIf")
    text = (text[:start] + "Event OnDying(Actor akKiller)\n" + lock +
            "\n\tBool bSoulTrapped = CasterActor.TrapSoul(Victim)\n" + returns +
            "\n\tIf bSoulTrapped\n\t\tPlaySoulTrapEffects()" +
            text[recharge_start:count_start] + text[count_start:])
    soultrap.write_text(text, encoding="utf-8")
    generated.append(soultrap)
    for path in (root / "tools/fix/rom/scripts").glob("*.psc"):
        destination = sources / path.name
        shutil.copyfile(path, destination)
        generated.append(destination)
    for relative in ["Scripts/rom_dpm_messageifplayerend_script.pex", "Scripts/Source/rom_dpm_messageifplayerend_script.psc"]:
        (target / relative).unlink(missing_ok=True)
    include = [sources, imports, root / ".scratch/stock-1170/Data/Source/Scripts"]
    # Resolve native API declaration inputs already present in this reconstruction.
    for instance in [root / "MO2", root / "lanes/original"]:
        for path in (instance / "mods").glob("*/Scripts/Source/PO3_SKSEFunctions.psc"):
            include.append(path.parent)
        for path in (instance / "mods").glob("*/Source/Scripts/PO3_SKSEFunctions.psc"):
            include.append(path.parent)
    extender = root / ".scratch/gt-sources/PapyrusExtender/Papyrus/Source/scripts"
    if extender.exists():
        include.insert(1, extender)
    flags = root / "tools/fix/rom/Classic.flg"
    output = target / "Scripts"
    output.mkdir(parents=True, exist_ok=True)
    logs = []
    cache = root / ".scratch/groupb/rom/script-cache"
    cache.mkdir(parents=True, exist_ok=True)
    inputs = hashlib.sha256(b"Classic Papyrus optimized header-normalized v1")
    inputs.update(compiler.read_bytes())
    inputs.update(flags.read_bytes())
    for index, directory in enumerate(include):
        inputs.update(str(index).encode())
        for declaration in sorted(directory.glob("*.psc"), key=lambda p: p.name.casefold()):
            inputs.update(declaration.name.casefold().encode() + b"\0" + declaration.read_bytes())
    for path in generated:
        digest = inputs.copy()
        digest.update(path.name.casefold().encode() + b"\0" + path.read_bytes())
        cached = cache / (digest.hexdigest() + ".pex")
        compiled = output / (path.stem + ".pex")
        if cached.exists():
            shutil.copyfile(cached, compiled)
            logs.append(f"Reused compiled source {path.name}: {digest.hexdigest()}")
        else:
            command = [str(compiler), str(path), "-optimize", f"-i={';'.join(str(p) for p in include)}", f"-o={output}", f"-f={flags}"]
            result = subprocess.run(command, cwd=work, capture_output=True, text=True)
            logs.append(result.stdout + result.stderr)
            if result.returncode or not compiled.exists():
                (work / "compile.log").write_text("\n".join(logs), encoding="utf-8")
                raise RuntimeError(logs[-1])
            compiled.write_bytes(normalized_header(compiled.read_bytes()))
            pending = cached.with_suffix(".pending")
            shutil.copyfile(compiled, pending)
            pending.replace(cached)
        destination = target / "Scripts/Source" / path.name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, destination)
    (work / "compile.log").write_text("\n".join(logs), encoding="utf-8")
