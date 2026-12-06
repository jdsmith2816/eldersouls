"""Compile optional-property guards for creature script errors.

Mihail effects reuse SprigganFXSCRIPT and fill only the property that effect uses.
USSEP 4.2.4b's script still calls Play, Stop, PlayIdle and Cast on the rest.
defaultGhostScript adds pGhostAbilityNew before the filled resist ability, so a
missing first property aborts OnLoad. FXSkeletonNecroScript calls Play, Stop,
the death shader and AttachAshPile on properties other effects leave empty.
Those empty properties are legitimate. The dragon guard preserves Fixed Dragon
Stalking Fix's winning PEX, including its cleanup functions and update registrations.
FXSovengardeSCRIPT and ArnimaTeleportTestScript also leave optional visuals empty.
The Ayleid Lich effect leaves DragonPriestActorScript's eye glow empty.

The builder reads hash-pinned inputs and writes only PEX under .scratch/creature-fixes/mod.
It does not install. python tools/upgrade/apply.py installs the mod after this build.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/reconstruct"))
sys.path.insert(0, str(ROOT))
from paths import MO2, local_path
from wjlib import BsaReader

OUT = ROOT / ".scratch/creature-fixes"
MOD = OUT / "mod"

USSEP_BSA = MO2 / "mods/Unofficial Skyrim Special Edition Patch/Unofficial Skyrim Special Edition Patch.bsa"
USSEP_BSA_SHA256 = "0ef8a1c4afee73adbf28c5c678e2bfe4ac4b2c572bd1f65f2b0b1fc00021c367"
SPRIGGAN_MEMBER = "scripts\\source\\sprigganfxscript.psc"
SPRIGGAN_SHA256 = "cc76f27aee4836856d56ac822ce4c545d30389c1850ea9af57826bfd4a00bbdb"
GHOST_SOURCE = ROOT / ".scratch/stock-1170/Data/Source/Scripts/defaultGhostScript.psc"
GHOST_SHA256 = "33432220a4451feb564b16449c0a7e52341824b585c463e42dc5fbca27b3e0d9"
NECRO_MEMBER = "scripts\\source\\fxskeletonnecroscript.psc"
NECRO_SHA256 = "b4b06f58c792c8f1c7a3fea340bf9488ab7d52fa5eb950786d35c2acfaf562dc"
DAEDRA_MEMBER = "scripts\\source\\dlc2hmdaedradeathscript.psc"
DAEDRA_SHA256 = "e35e83756fc6f053ae9f043de35adb932b599862a398f688b2a27bf5b0f927ad"
DRAGON_PEX = MO2 / "mods/Fixed Dragon Stalking Fix/scripts/dragonactorscript.pex"
DRAGON_SHA256 = "df1832741d8e9d02de3506a5661286d7088d861533f022f76d1a09d8f7b0acfe"
DRAGON_EXPORT_SHA256 = "1f6b1a22af638b886f607c8ff8b296c4aaa901d6e65f682755c8f615a7163350"
SOV_MEMBER = "scripts\\source\\fxsovengardescript.psc"
SOV_SHA256 = "92668709f413c713db8648020072c69c03919637d59fbbf0e656bb3e0641cda1"
ARNIMA_BSA = MO2 / "mods/Beyond Reach/arnima.bsa"
ARNIMA_BSA_SHA256 = "14ac8f707bf02e3615802080cdd27fc03af3ae7a90f295a2f7e9577211a03b21"
ARNIMA_MEMBER = "scripts\\source\\arnimateleporttestscript.psc"
ARNIMA_SHA256 = "1e2be9ad60e2cbd234238a784bcce75f3ed570016664614194e06b434dc64152"
PRIEST_MEMBER = "scripts\\source\\dragonpriestactorscript.psc"
PRIEST_SHA256 = "5c3a78a54d2883664b16209cd0794a9e0b09fc8c95a89748bee02c4061fb3b1b"
BASE_CODES = {
    "SprigganFXSCRIPT": "0954cf83f9f9da2c70ab8dcbd4ed26678cd37f776c0f16c9694ed51c3692ef10",
    "defaultGhostScript": "0051b8c85abc64923f0ea3a87009a745a07c9cc4d9477ec542e179b9520eab15",
    "FXSkeletonNecroScript": "f100baeba1dbe98cf777807d40efc3fb73c3ec946ba5e668e895ee6c6cd9c4b1",
    "DLC2HMDaedraDeathScript": "65a274ebc586349a2b26bdee2d3548d0aa60cccb70786f0e7f60b08495e5fcfe",
    "dragonActorSCRIPT": "8453e9b75e68a3967b1611d11cd48dd52c0782aaa4f6ebdecc5eec5db418bf66",
    "FXSovengardeSCRIPT": "d1fd357377418c9c86ed3f09b0896cde011cd9b0e30d54d1e10309511a33acf8",
    "ArnimaTeleportTestScript": "a6ccecda03581096aa7cd62850d1769a3602182eaca3dbed622b8cbcfa1f3f40",
    "DragonPriestActorScript": "969f27fcf25ac8812b390dd88bc2d3c1b326291a3cc8039186258760f9b83046",
}

SPRIGGAN_EDITS = (
    (
        "\t\t\tif( selfRef.Is3DLoaded() )\n"
        "\t\t\t\tSprigganFXAttachEffect.Play(selfRef, -1)\n",
        "\t\t\tif( selfRef.Is3DLoaded() && SprigganFXAttachEffect != None )\n"
        "\t\t\t\tSprigganFXAttachEffect.Play(selfRef, -1)\n",
    ),
    (
        "\tEvent OnEffectFinish(Actor akTarget, Actor akCaster)\n"
        "\t\tSprigganFXAttachEffect.Stop(selfRef)\n"
        "\tendEvent\n",
        "\tEvent OnEffectFinish(Actor akTarget, Actor akCaster)\n"
        "\t\tif( SprigganFXAttachEffect != None )\n"
        "\t\t\tSprigganFXAttachEffect.Stop(selfRef)\n"
        "\t\tEndIf\n"
        "\tendEvent\n",
    ),
    (
        "\t\tSprigganFXAttachEffect.Play(selfRef, -1)\n"
        "\t\tselfRef.PlaySubGraphAnimation( \"Revive\" )\n",
        "\t\tif( SprigganFXAttachEffect != None )\n"
        "\t\t\tSprigganFXAttachEffect.Play(selfRef, -1)\n"
        "\t\tEndIf\n"
        "\t\tselfRef.PlaySubGraphAnimation( \"Revive\" )\n",
    ),
    (
        "\t\twait(10.0)\n"
        "\t\tSprigganFXAttachEffect.Stop(selfRef)\t\n",
        "\t\twait(10.0)\n"
        "\t\tif( SprigganFXAttachEffect != None )\n"
        "\t\t\tSprigganFXAttachEffect.Stop(selfRef)\n"
        "\t\tEndIf\n",
    ),
    (
        "\t\tif aeCombatState == 1\n"
        "\t\t\tselfRef.playIdle(FFselfIdle)\n"
        "\t\t\tutility.wait(3.0)\n"
        "\t\t\t\n"
        "\t\t\t;USKP 2.0.1 - If the 3D isn't loaded, don't cast.\n"
        "\t\t\tif( selfRef.Is3DLoaded() )\n"
        "\t\t\t\tcrSprigganCallCreatures.cast(selfRef,selfRef)\n"
        "\t\t\tEndIf\n",
        "\t\tif aeCombatState == 1\n"
        "\t\t\tif( FFselfIdle != None )\n"
        "\t\t\t\tselfRef.playIdle(FFselfIdle)\n"
        "\t\t\tEndIf\n"
        "\t\t\tutility.wait(3.0)\n"
        "\t\t\t\n"
        "\t\t\t;USKP 2.0.1 - If the 3D isn't loaded, don't cast.\n"
        "\t\t\tif( selfRef.Is3DLoaded() && crSprigganCallCreatures != None )\n"
        "\t\t\t\tcrSprigganCallCreatures.cast(selfRef,selfRef)\n"
        "\t\t\tEndIf\n",
    ),
    (
        "\t\t\tif( selfRef.Is3DLoaded() )\n"
        "\t\t\t\tcrSprigganHeal01.Cast(selfRef)\n",
        "\t\t\tif( selfRef.Is3DLoaded() && crSprigganHeal01 != None )\n"
        "\t\t\t\tcrSprigganHeal01.Cast(selfRef)\n",
    ),
)

GHOST_EDITS = (
    (
        "\t; // add on the abilities\n"
        "\tSELF.addSpell(pGhostAbilityNew)\n"
        "\tSELF.addSpell(pGhostResistsAbility)\n",
        "\t; // add on the abilities\n"
        "\tif( pGhostAbilityNew != None )\n"
        "\t\tSELF.addSpell(pGhostAbilityNew)\n"
        "\tEndIf\n"
        "\tif( pGhostResistsAbility != None )\n"
        "\t\tSELF.addSpell(pGhostResistsAbility)\n"
        "\tEndIf\n",
    ),
)
NECRO_EDITS = (
    (
        "\t\tFXNecroSkeletonMultiEffect.play(selfRef, -1)\n"
        "\t\tFXSkeletonNecroEyeGlowEffect.play(selfRef, -1)\n",
        "\t\tif( FXNecroSkeletonMultiEffect != None )\n"
        "\t\t\tFXNecroSkeletonMultiEffect.play(selfRef, -1)\n"
        "\t\tEndIf\n"
        "\t\tif( FXSkeletonNecroEyeGlowEffect != None )\n"
        "\t\t\tFXSkeletonNecroEyeGlowEffect.play(selfRef, -1)\n"
        "\t\tEndIf\n",
    ),
    (
        "\t\tFXNecroSkeletonMultiEffect.Stop(selfRef)\n"
        "\t\tFXSkeletonNecroEyeGlowEffect.Stop(selfRef)\n",
        "\t\tif( FXNecroSkeletonMultiEffect != None )\n"
        "\t\t\tFXNecroSkeletonMultiEffect.Stop(selfRef)\n"
        "\t\tEndIf\n"
        "\t\tif( FXSkeletonNecroEyeGlowEffect != None )\n"
        "\t\t\tFXSkeletonNecroEyeGlowEffect.Stop(selfRef)\n"
        "\t\tEndIf\n",
    ),
    (
        "\t\tFXNecroSkeletonMultiEffect.stop(selfRef)\n"
        "\t\tFXSkeletonNecroEyeGlowEffect.stop(selfRef)\n"
        "\t\tSkeletonNecroDeathFXS.play(selfRef)\n",
        "\t\tif( FXNecroSkeletonMultiEffect != None )\n"
        "\t\t\tFXNecroSkeletonMultiEffect.stop(selfRef)\n"
        "\t\tEndIf\n"
        "\t\tif( FXSkeletonNecroEyeGlowEffect != None )\n"
        "\t\t\tFXSkeletonNecroEyeGlowEffect.stop(selfRef)\n"
        "\t\tEndIf\n"
        "\t\tif( SkeletonNecroDeathFXS != None )\n"
        "\t\t\tSkeletonNecroDeathFXS.play(selfRef)\n"
        "\t\tEndIf\n",
    ),
    (
        "\t\tselfRef.AttachAshPile(AshPileObject)\t\t\n",
        "\t\tif( AshPileObject != None )\n"
        "\t\t\tselfRef.AttachAshPile(AshPileObject)\n"
        "\t\tEndIf\n",
    ),
)
DAEDRA_EDITS = (
    (
        "\t; // add on the abilities\n"
        "\tSELF.addSpell(DLC2AbFXHMDaedraSpell)\n",
        "\t; // add on the abilities\n"
        "\tif( DLC2AbFXHMDaedraSpell != None )\n"
        "\t\tSELF.addSpell(DLC2AbFXHMDaedraSpell)\n"
        "\tEndIf\n",
    ),
)

DRAGON_EDITS = (
    (
        "  If akNewLoc != None\n",
        "  If akNewLoc != None && WI != None\n",
    ),
    (
        "    If akTarget == Game.getPlayer()\n",
        "    If akTarget == Game.getPlayer() && WI != None\n",
    ),
    (
        "    WI.startWIDragonKillQuest(Self as Actor)\n",
        "    If WI != None\n"
        "      WI.startWIDragonKillQuest(Self as Actor)\n"
        "    EndIf\n",
    ),
    (
        "  Event onBeginState()\n",
        "  Event onBeginState()\n"
        "    If MQkillDragon == None\n"
        "      Return\n"
        "    EndIf\n",
    ),
)

SOV_EDITS = (
    (
        "\t\t;myGlow.setScale(myScale)\n"
        "\t\tSovengardeFXS.Play(selfRef)\n",
        "\t\t;myGlow.setScale(myScale)\n"
        "\t\tif SovengardeFXS != None\n"
        "\t\t\tSovengardeFXS.Play(selfRef)\n"
        "\t\tendif\n",
    ),
)
ARNIMA_EDITS = (
    (
        "\t\t\t\tfadeOutFX.play(casterRef)\n",
        "\t\t\t\tif fadeOutFX != None\n"
        "\t\t\t\t\tfadeOutFX.play(casterRef)\n"
        "\t\t\t\tendif\n",
    ),
    (
        "instanceID = mySound.play(casterref)\n",
        "if mySound != None\n"
        "\tinstanceID = mySound.play(casterref)\n"
        "endif\n",
    ),
    (
        "\tfadeOutFX.stop(casterRef)\n",
        "\tif fadeOutFX != None\n"
        "\t\tfadeOutFX.stop(casterRef)\n"
        "\tendif\n",
    ),
)
PRIEST_EDITS = (
    (
        "\t\tDragonPriestEyeGlowFX.play(selfRef, -1)\n\tendIf",
        "\t\tif DragonPriestEyeGlowFX != None\n"
        "\t\t\tDragonPriestEyeGlowFX.play(selfRef, -1)\n"
        "\t\tendif\n\tendIf",
    ),
    (
        "\t\tDragonPriestEyeGlowFX.play(selfRef, -1)\n\tendEvent",
        "\t\tif DragonPriestEyeGlowFX != None\n"
        "\t\t\tDragonPriestEyeGlowFX.play(selfRef, -1)\n"
        "\t\tendif\n\tendEvent",
    ),
    (
        "\tDragonPriestEyeGlowFX.Stop(selfRef)\n",
        "\tif DragonPriestEyeGlowFX != None\n"
        "\t\tDragonPriestEyeGlowFX.Stop(selfRef)\n"
        "\tendif\n",
    ),
)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def text_of(data: bytes) -> str:
    return data.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")


def apply_edits(text: str, edits: tuple[tuple[str, str], ...], label: str) -> str:
    for old, new in edits:
        count = text.count(old)
        if count != 1:
            raise ValueError(f"{label} expected one match, found {count}")
        text = text.replace(old, new, 1)
    return text


def patch_spriggan(text: str) -> str:
    return apply_edits(text, SPRIGGAN_EDITS, "SprigganFXSCRIPT")


def patch_ghost(text: str) -> str:
    return apply_edits(text, GHOST_EDITS, "defaultGhostScript")

def patch_necro(text: str) -> str:
    return apply_edits(text, NECRO_EDITS, "FXSkeletonNecroScript")


def patch_daedra(text: str) -> str:
    return apply_edits(text, DAEDRA_EDITS, "DLC2HMDaedraDeathScript")


def patch_dragon(text: str) -> str:
    return apply_edits(text, DRAGON_EDITS, "dragonActorSCRIPT")


def patch_sovengarde(text: str) -> str:
    return apply_edits(text, SOV_EDITS, "FXSovengardeSCRIPT")


def load_arnima() -> str:
    if sha256(ARNIMA_BSA.read_bytes()) != ARNIMA_BSA_SHA256:
        raise ValueError("Beyond Reach arnima.bsa hash changed")
    reader = BsaReader(ARNIMA_BSA)
    try:
        source = reader.read(ARNIMA_MEMBER)
    finally:
        reader.close()
    if sha256(source) != ARNIMA_SHA256:
        raise ValueError("ArnimaTeleportTestScript.psc hash changed")
    return text_of(source)


def patch_arnima(text: str) -> str:
    return apply_edits(text, ARNIMA_EDITS, "ArnimaTeleportTestScript")


def load_priest() -> str:
    if sha256(USSEP_BSA.read_bytes()) != USSEP_BSA_SHA256:
        raise ValueError("USSEP BSA hash changed")
    reader = BsaReader(USSEP_BSA)
    try:
        source = reader.read(PRIEST_MEMBER)
    finally:
        reader.close()
    if sha256(source) != PRIEST_SHA256:
        raise ValueError("USSEP DragonPriestActorScript.psc hash changed")
    return text_of(source)


def patch_priest(text: str) -> str:
    return apply_edits(text, PRIEST_EDITS, "DragonPriestActorScript")


def load_dragon() -> str:
    from tools.audit.script_conflicts import export_sources

    if sha256(DRAGON_PEX.read_bytes()) != DRAGON_SHA256:
        raise ValueError("Fixed Dragon Stalking Fix dragonActorSCRIPT.pex hash changed")
    exports, errors = export_sources([], {DRAGON_SHA256: (str(DRAGON_PEX), None)}, OUT, [DRAGON_SHA256])
    if errors:
        raise ValueError(f"Dragon script export failed: {errors}")
    source = (ROOT / exports[DRAGON_SHA256]).read_bytes()
    if sha256(source) != DRAGON_EXPORT_SHA256:
        raise ValueError("Exported dragonActorSCRIPT.psc hash changed")
    return apply_edits(text_of(source), ((
        "    Float FOVpower = 1 as Float - (1 as Float / fFOVfalloff / playerDist)\n",
        "    Float FOVpower = 1 as Float - (1 as Float / (fFOVfalloff / playerDist))\n",
    ),), "Dragon FOV export precedence")


def base_winners() -> dict:
    from tools.audit.script_conflicts import release
    from tools.recreate.death.scan.papyrus import code_sha256

    layout = release(MO2, "1. Elder Souls")
    wanted = {f"scripts/{name.casefold()}.pex": name for name in BASE_CODES}
    winners = {}
    for archive in layout["archives"]:
        if not archive["vfs_visible"]:
            continue
        reader = BsaReader(ROOT / archive["path"])
        try:
            for member in reader.files:
                name = wanted.get(member.replace("\\", "/").casefold())
                if name:
                    winners[name] = {"mod": archive["mod"], "code_sha256": code_sha256(reader.read(member))}
        finally:
            reader.close()
    for mod, root in layout["roots"]:
        if mod == "Elder Souls - Creature Script Fixes":
            continue
        directory = root / "Scripts"
        if not directory.is_dir():
            continue
        for path in directory.iterdir():
            name = wanted.get("scripts/" + path.name.casefold())
            if name and path.is_file():
                winners[name] = {"mod": mod, "code_sha256": code_sha256(path.read_bytes())}
    for name, expected in BASE_CODES.items():
        actual = winners.get(name)
        if actual is None or actual["code_sha256"] != expected:
            raise ValueError(f"{name} pinned base is not the release winner: {actual}; expected {expected}")
    return winners

def compile_one(source: Path, output: Path) -> None:
    compiler = local_path("steam_game") / "Papyrus Compiler/PapyrusCompiler.exe"
    flags = ROOT / "tools/fix/rom/Classic.flg"
    imports = ROOT / ".scratch/stock-1170/Data/Source/Scripts"
    output.mkdir(parents=True, exist_ok=True)
    include = f"{source.parent};{imports}"
    command = [str(compiler), source.name, "-optimize", f"-i={include}", f"-o={output}", f"-f={flags}"]
    result = subprocess.run(command, cwd=source.parent, capture_output=True, text=True)
    log = result.stdout + result.stderr
    (output / (source.stem + ".log")).write_text(log, encoding="utf-8")
    if result.returncode or "0 error(s)" not in log or "0 warning(s)" not in log:
        raise SystemExit(log or f"compiler exit {result.returncode}")


def compiled_object(data: bytes, name: str) -> dict:
    sys.path.insert(0, str(ROOT / "tools/fix"))
    from serana.pex import read_pex
    objects = read_pex(data)
    row = objects.get(name.casefold())
    if row is None:
        raise ValueError(f"Compiled script is not {name}: {sorted(objects)}")
    return row


def load_sources() -> tuple[str, str, str, str, str, str]:
    bsa_hash = sha256(USSEP_BSA.read_bytes())
    if bsa_hash != USSEP_BSA_SHA256:
        raise ValueError(f"USSEP BSA hash changed: {bsa_hash}")
    reader = BsaReader(USSEP_BSA)
    try:
        spriggan = reader.read(SPRIGGAN_MEMBER)
        necro = reader.read(NECRO_MEMBER)
        daedra = reader.read(DAEDRA_MEMBER)
        sovengarde = reader.read(SOV_MEMBER)
    finally:
        reader.close()
    if sha256(spriggan) != SPRIGGAN_SHA256:
        raise ValueError("USSEP SprigganFXSCRIPT.psc hash changed")
    if sha256(necro) != NECRO_SHA256:
        raise ValueError("USSEP FXSkeletonNecroScript.psc hash changed")
    if sha256(daedra) != DAEDRA_SHA256:
        raise ValueError("USSEP DLC2HMDaedraDeathScript.psc hash changed")
    if sha256(sovengarde) != SOV_SHA256:
        raise ValueError("USSEP FXSovengardeSCRIPT.psc hash changed")
    ghost = GHOST_SOURCE.read_bytes()
    if sha256(ghost) != GHOST_SHA256:
        raise ValueError("defaultGhostScript.psc hash changed")
    return text_of(spriggan), text_of(ghost), text_of(necro), text_of(daedra), load_dragon(), text_of(sovengarde)


def build() -> dict:
    winners = base_winners()
    spriggan, ghost, necro, daedra, dragon, sovengarde = load_sources()
    patched = {
        "SprigganFXSCRIPT.psc": patch_spriggan(spriggan),
        "defaultGhostScript.psc": patch_ghost(ghost),
        "FXSkeletonNecroScript.psc": patch_necro(necro),
        "DLC2HMDaedraDeathScript.psc": patch_daedra(daedra),
        "dragonActorSCRIPT.psc": patch_dragon(dragon),
        "FXSovengardeSCRIPT.psc": patch_sovengarde(sovengarde),
        "ArnimaTeleportTestScript.psc": patch_arnima(load_arnima()),
        "DragonPriestActorScript.psc": patch_priest(load_priest()),
    }
    if "SprigganFXAttachEffect.Play(selfRef, -1)" not in patched["SprigganFXSCRIPT.psc"]:
        raise ValueError("Spriggan guard dropped the filled Play call")
    if "selfRef.PlaySubGraphAnimation( \"KillFX\" )" not in patched["SprigganFXSCRIPT.psc"]:
        raise ValueError("Spriggan guard changed the KillFX call")
    if "utility.wait(3.0)" not in patched["SprigganFXSCRIPT.psc"]:
        raise ValueError("Spriggan guard dropped the combat wait")
    necro_text = patched["FXSkeletonNecroScript.psc"]
    if "If selfRef == Game.GetPlayer()" not in necro_text:
        raise ValueError("Necro guard dropped the player dispel")
    if "selfRef.SetAlpha (0.0)" not in necro_text:
        raise ValueError("Necro guard dropped the death fade")
    if "FXNecroSkeletonMultiEffect.play(selfRef, -1)" not in necro_text:
        raise ValueError("Necro guard dropped the filled Play call")
    daedra_text = patched["DLC2HMDaedraDeathScript.psc"]
    if "SELF.addSpell(DLC2AbFXHMDaedraSpell)" not in daedra_text:
        raise ValueError("Daedra guard dropped the filled AddSpell")
    if "IF(DLC2HMDaedraAshPile != none)" not in daedra_text:
        raise ValueError("Daedra guard changed USSEP's ash pile check")
    if "SELF.SetAlpha (0.0,True)" not in daedra_text:
        raise ValueError("Daedra guard dropped the authored death fade")
    dragon_text = patched["dragonActorSCRIPT.psc"]
    if "MQKillDragonS.deathSequence(Self as Actor, None, False)" not in dragon_text:
        raise ValueError("Dragon guard dropped the filled death sequence")
    if "MQKillDragonS.ShouldMiraakAppear(Self as Actor)" not in dragon_text:
        raise ValueError("Dragon guard dropped the Miraak check")
    if "WI.updateWIDragonTimer()" not in dragon_text:
        raise ValueError("Dragon guard dropped the filled timer call")
    if "Function NoStalking()" not in dragon_text or dragon_text.count("Self.RegisterForSingleUpdateGameTime(0.5)") != 3:
        raise ValueError("Dragon guard dropped Fixed Dragon Stalking Fix")
    sov_text = patched["FXSovengardeSCRIPT.psc"]
    if "FXSovengardeGlowEffect.play(selfRef, -1)" not in sov_text:
        raise ValueError("Sovengarde guard dropped the filled glow")
    if "SovengardeFXS.Play(selfRef)" not in sov_text:
        raise ValueError("Sovengarde guard dropped the filled shader play")
    source_dir = OUT / "source"
    source_dir.mkdir(parents=True, exist_ok=True)
    compiled = OUT / "compiled"
    scripts = MOD / "Scripts"
    scripts.mkdir(parents=True, exist_ok=True)
    rows = []
    for name, text in patched.items():
        path = source_dir / name
        path.write_text(text, encoding="utf-8", newline="\n")
        compile_one(path, compiled)
        pex = compiled / (path.stem + ".pex")
        data = pex.read_bytes()
        if path.stem == "SprigganFXSCRIPT" and b"OnAnimationEvent" not in data:
            raise ValueError("Compiled SprigganFXSCRIPT lost the USSEP animation handler")
        row = compiled_object(data, path.stem)
        destination = scripts / pex.name
        destination.write_bytes(data)
        rows.append({"script": pex.name, "sha256": sha256(destination.read_bytes()),
                     "functions": sorted(row["functions"])})
    report = {"scripts": rows, "ussep_bsa": USSEP_BSA_SHA256, "spriggan_source": SPRIGGAN_SHA256,
              "ghost_source": GHOST_SHA256, "necro_source": NECRO_SHA256, "daedra_source": DAEDRA_SHA256,
              "dragon_pex": DRAGON_SHA256, "dragon_export": DRAGON_EXPORT_SHA256, "sovengarde_source": SOV_SHA256,
              "priest_source": PRIEST_SHA256,
              "arnima_bsa": ARNIMA_BSA_SHA256, "arnima_source": ARNIMA_SHA256, "base_winners": winners}
    (OUT / "build.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def preflight(mo2, dry) -> None:
    report = build()
    if dry:
        print(f"would install {len(report['scripts'])} creature script guards")


def apply(mo2, dry) -> None:
    return None


if __name__ == "__main__":
    print(json.dumps(build(), indent=2))
