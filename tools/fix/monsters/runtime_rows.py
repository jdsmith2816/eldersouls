"""Run the Monsters Merged in-game rows and the missing-asset spawn checks through DevBench.

Every form is resolved at runtime as plugin plus local ID, so the rows do not depend on a load-order index.
Rows run in god mode in QASmoke from one fixture save. `--batch --launch --close` runs the whole set in one
launch; each item runs in its own process, and a hang or crash relaunches the game and continues.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re
import statistics
import sys
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "tools/dev"))
import devbench_rows as rows
import lane as lanes
import monster_stage

RUNTIME = ROOT / ".scratch/monsters-fix/runtime"
FIXTURE = RUNTIME / "fixture.json"
UNRESOLVED = ROOT / ".scratch/monsters-fix/missing/unresolved-tests.json"
FIXTURE_SAVE = "ESMonsterRows"
TEST_CELL = "QASmoke"
AWAY_CELL = "RiverwoodSleepingGiantInn"
OUTDOOR_CELL = "TestTundra"  # open tundra west of Whiterun (Tamriel 0, -3), for the asset frames
CLEAR_WEATHER = "10A240"  # SkyrimClearTU
STAGE_DISTANCE = 450.0
FLAT_LANE = ROOT / "lanes/flat"
PLAYER = {"form": "0x14"}

MM = "Monsters Merged.esp"
PLUGINS = {name.casefold(): name for name in (MM, "Skyrim.esm", "Dragonborn.esm", "RelicsofHyruleDragonborn.esp")}


def mm(local: int) -> str:
    return f"{MM}:{local:06X}"


FORMS = {
    "xmarker": "Skyrim.esm:00003B",
    "bandit": "Skyrim.esm:01BCD8",  # EncBandit01Melee1HNordM: Bogmort victims and the spell target dummy
    "firebolt": "Skyrim.esm:012FD0",
    "flames": "Skyrim.esm:012FCD",  # a beam, so a hit cannot miss a target in range
    "far_anchor": "Skyrim.esm:013485",  # Delphine's persistent reference, outside QASmoke
    "music": "Skyrim.esm:071E64",  # AudioCategoryMUS; AMB stays on because a Cyclops footstep plays in it
    "carrier": "Skyrim.esm:000E5F",  # TRPImpactImpalex, a one-shot sound marker that plays each descriptor in turn
    "priest": mm(0x001F97),
    "summon_spell": mm(0x001FA8),  # mihailLONreanimate: the reanimate effect plus the six summon effects
    "skeletons": [mm(local) for local in range(0x014C2C, 0x014C32)],
    "rotfiend": mm(0x0020D4),
    "rotfiend_skin": mm(0x002166),  # the ingredient drop activator
    "czart": mm(0x00163E),
    "hypnosis_spell": mm(0x00167B),
    "hypnosis_effect": mm(0x00167D),
    "seeker": "Dragonborn.esm:038FCA",  # DLC2LvlSeekerInvCombat, the base that carries DLC2dunSeekerInvisScript
    "jyrik": mm(0x017164),
    "flame": "Skyrim.esm:0ED2FE",
    "frost": "Skyrim.esm:0ED2FD",
    "storm": "Skyrim.esm:0ED2FC",
    "sacrifice_quest": "ogbm_BogmortThrallQuest",
    "sacrifice_spell": mm(0x02C676),
    "sacrifice_filled": mm(0x064E33),
    "thrall": mm(0x02C67A),
}

# Each comparison plays the monster descriptors and the vanilla references from one source at one distance.
AUDIO = {
    "audio-covetous": {"monster": [mm(0x0337FD), mm(0x0337FE)],
                       "reference": ["Skyrim.esm:03E5FE", "Skyrim.esm:03E600"],
                       "also": ["Skyrim.esm:08758F", "Skyrim.esm:087590"],
                       "expect": "no louder than the giant; the file-level target is the mammoth, so quieter than the giant"},
    "audio-sentinel": {"monster": [mm(0x001056), mm(0x001057)],
                       "reference": ["Skyrim.esm:03E5FE", "Skyrim.esm:03E600"],
                       "expect": "no louder than the giant"},
    "audio-cyclops": {"monster": [mm(0x0015F8), mm(0x0015F9)],
                      "reference": ["Skyrim.esm:03E5FE", "Skyrim.esm:03E600"],
                      "expect": "no louder than the giant"},
    "audio-zombie-dog": {"monster": [mm(0x002E9D), mm(0x042576)],
                         "reference": ["Skyrim.esm:013593"],
                         "expect": "no louder than the vanilla dog"},
}
AUDIO_PLAYS = 6
AUDIO_TOLERANCE_DB = 1.0

# Each Monsters music type holds one track whose path the MM conversion broke; the vanilla boss type is the control.
MUSIC = {"Capra Demon": mm(0x00125C), "Guardian Spectres": mm(0x000F8B), "Lords of Necromancy": mm(0x024B8A),
         "Shadow Atronachs": mm(0x00294F), "Taurus Demon": mm(0x002B65), "control MUSCombatBoss": "Skyrim.esm:0D777A"}
MUSIC_SECONDS = 10.0
MUSIC_FADE_SECONDS = 4.0

# The Rock Atronach and Rock Golem shields now use the vanilla frost atronach shield as their ground and inventory model.
SHIELDS = {"Rock Atronach": mm(0x0021B5), "Rock Golem": mm(0x0021DE)}
WISPS = (mm(0x21756C), mm(0x221775), mm(0x221776))
GROUND_POSE = {"distance": 250, "pitchDeg": 30}
SKYUI_ITEMS = "_root.Menu_mc.inventoryLists.itemList"

# Assets no record reaches are checked by spawning the creature of the mod that owns them.
ORPHAN_OWNERS = {"MM - Bone Colossus": mm(0x0008D6), "MM - Ice Golem": mm(0x001EC6), "MM - Coral Atronachs": mm(0x0014CC)}

CLASSES = ("crash", "invisible or purple", "silent", "no visible problem")  # most severe first
FOOTPRINT_MIN = 0.002  # fraction of the frame a visible object or effect changes
MAGENTA_MIN = 0.001  # extra fraction of magenta pixels that marks a missing texture
PIXEL_DELTA = 30  # summed RGB difference that counts a pixel as changed
SCENE = (0.25, 0.08, 0.85, 0.88)  # left, top, right, bottom: the part of a native capture the HUD and notifications never cover
SLOW_MOTION = 0.25  # sgtm during spell casts, so a burst of captures sees launch, flight and impact
CASTS = 2
BURST_SECONDS = (0.3, 0.7, 1.2, 1.8, 2.5)  # real seconds after each cast
SILENT_DBFS = -50.0
GEOMETRY = re.compile(r"TriShape|ParticleSystem|Geometry", re.IGNORECASE)
SCRIPTS = {"necromancer": ["ESMonstersSummonEffect"], "necrophage": ["ESMonstersNecrophageDeath", "WispCoreScript"],
           "czart": ["ESMonstersHypnosisParticles"], "seeker": ["DLC2dunSeekerInvisScript"],
           "jyrik": ["dunSaarthalMasterSCRIPT"], "bogmort": ["ogbm_SacrificeAliasScript", "ogbm_SacrificeSpellScript"]}


def identity(value: str) -> str:
    plugin, local = value.rsplit(":", 1)
    return f"{PLUGINS.get(plugin.casefold(), plugin)}:{int(local, 16):06X}"


def asset_plan() -> list[dict]:
    """The 42 uncorrected paths (41 unrecoverable, one SE/LE mismatch) with the records that reach each."""
    plan = []
    for group, assets in json.loads(UNRESOLVED.read_text(encoding="utf-8"))["groups"].items():
        for asset in assets:
            records = []
            for test in asset["tests"]:
                record = test["record"]
                mode = "addspell" if any("addspell" in command for command in test["commands"]) else record["type"]
                records.append({"id": identity(record["id"]), "type": record["type"], "edid": record["edid"],
                                "name": record.get("name"), "mode": mode})
            owner = None if records else next(ORPHAN_OWNERS[name] for name in ORPHAN_OWNERS if name in group)
            plan.append({"group": group, "asset": asset["asset"], "classification": asset["source_classification"],
                         "disposition": asset["disposition"], "records": records, "owner": owner})
    return plan


def asset_items(plan: list[dict]) -> list[str]:
    """One item per distinct record or orphan owner; several assets share a record."""
    items = {}
    for asset in plan:
        for record in asset["records"]:
            items.setdefault(f"record:{record['id']}", None)
        if asset["owner"]:
            items.setdefault(f"owner:{asset['owner']}", None)
    return list(items)


ROW_NAMES = ["fixture", "necromancer", "necrophage", "czart", "seeker", "jyrik", "bogmort", *AUDIO, "music", "shield", "wisp"]


def fid(value) -> int:
    if isinstance(value, dict):
        value = value.get("formId", value.get("form"))
    return int(value, 16) if isinstance(value, str) else int(value)


def dbfs(peak: float) -> float:
    return round(20 * math.log10(peak), 1) if peak > 0 else -120.0


def frame_metrics(image, baseline) -> dict:
    """How much of the frame differs from the baseline, and how much more magenta it holds."""
    import numpy

    left, top, right, bottom = SCENE
    width, height = image.size
    box = (int(left * width), int(top * height), int(right * width), int(bottom * height))
    now, before = (numpy.asarray(frame.convert("RGB").crop(box), dtype=numpy.int16) for frame in (image, baseline))
    changed = numpy.abs(now - before).sum(axis=2) > PIXEL_DELTA

    def magenta(pixels):
        r, g, b = pixels[..., 0], pixels[..., 1], pixels[..., 2]
        return float(((r >= 160) & (b >= 160) & (g <= 80)).mean())

    return {"footprint": round(float(changed.mean()), 5), "magenta_gain": round(magenta(now) - magenta(before), 5)}


def luma(image) -> float:
    """Mean brightness (0..255) of the scene part of a frame, to show a stage was lit."""
    left, top, right, bottom = SCENE
    width, height = image.size
    scene = image.convert("L").crop((int(left * width), int(top * height), int(right * width), int(bottom * height)))
    return round(sum(scene.getdata()) / (scene.width * scene.height), 1)


def classify_visual(metrics: list[dict], has_3d: bool = True, geometry: int | None = None) -> str:
    if not has_3d or geometry == 0 or max((m["footprint"] for m in metrics), default=0) < FOOTPRINT_MIN:
        return "invisible or purple"
    if max(m["magenta_gain"] for m in metrics) >= MAGENTA_MIN:
        return "invisible or purple"
    return "no visible problem"


def worst(classes: list[str]) -> str:
    return min(classes, key=CLASSES.index) if classes else "no visible problem"


class Meter:
    """SkyrimSE.exe's Windows audio-session peak meter (0..1, after the game's own volume and the session mute).

    The dev session can be muted in the Windows mixer; `listen` unmutes it and `restore` puts the mute back."""

    def __init__(self):
        from comtypes import CoInitialize
        from pycaw.pycaw import AudioUtilities, IAudioMeterInformation

        CoInitialize()
        for session in AudioUtilities.GetAllSessions():
            if session.Process and session.Process.name().lower() == "skyrimse.exe":
                self.meter = session._ctl.QueryInterface(IAudioMeterInformation)
                self.volume = session.SimpleAudioVolume
                self.muted = self.volume.GetMute()
                return
        raise RuntimeError("No SkyrimSE.exe audio session")

    def listen(self):
        self.volume.SetMute(0, None)

    def restore(self):
        self.volume.SetMute(self.muted, None)

    def peak(self, seconds: float, hz: int = 100) -> float:
        best, end = 0.0, time.monotonic() + seconds
        while time.monotonic() < end:
            best = max(best, self.meter.GetPeakValue())
            time.sleep(1 / hz)
        return best


class MonsterRow(rows.Row):
    def __init__(self, name, out, port, native, flat: bool):
        """`flat`: the game runs from the MO2-free flat lane, which writes its logs to the native Documents folder."""
        self.instance = FLAT_LANE if flat else rows.MAIN
        logs = rows.game_logs(None) if flat else rows.GAME_LOGS
        super().__init__(name, out, port, native, ((logs / "Logs/Script/Papyrus.0.log", False),))
        self.forms, self.spawned, self.freecam = {}, [], False
        self.observations, self.carrier_descriptor = {}, None
        self.staging = None

    def game_running(self) -> bool:
        return any(process["Name"].casefold() == "skyrimse.exe" for process in rows.instance_processes(self.instance))

    def capture(self, label: str) -> Path:
        """Row.capture, also allowed while a spell check runs the game at SLOW_MOTION."""
        self.capture_index += 1
        label = f"{self.capture_index:04d}-{label}"
        directory = self.out / "screenshots"
        def capture(name):
            return rows.retain(self.invoke("capture", dict(rows.capture_args(name, directory, self.native), allowTimeScale=True), name), directory)
        if self.staging is None:
            return capture(label)
        with self.staging.hidden_hud():
            return self.staging.capture(capture, label)

    # Forms and references
    def form(self, key: str) -> dict:
        value = FORMS.get(key, key)
        if value not in self.forms:
            self.forms[value] = {"form": value} if ":" not in value else self.resolve(value)
        return self.forms[value]

    def call(self, script, function, target=None, *args):
        return self.papyrus(script, function, list(args), target)

    def ref(self, target: dict) -> dict:
        result = self.invoke("inspect", {"kind": "refs", "formId": target["form"]}, "ref")
        found = result.get("refs", [result]) if isinstance(result, dict) else result
        return found[0] if found else {}

    def position(self, target: dict) -> list[float]:
        return [float(value) for value in self.ref(target)["position"]]

    def refs(self, form_type: str) -> list[dict]:
        return self.invoke("inspect", {"kind": "refs", "formType": form_type, "radius": 0, "limit": 1000}, "refs " + form_type).get("refs", [])

    def count(self, form_type: str, base: dict) -> int:
        return sum(1 for found in self.refs(form_type) if fid(found["base"]) == fid(base))

    def place(self, base: dict, at: dict) -> dict:
        placed = rows.reference(self.call("ObjectReference", "PlaceAtMe", at, base, 1, False, False))
        self.spawned.append(placed)
        return placed

    def cleanup(self):
        for target in reversed(self.spawned):
            try:
                self.call("ObjectReference", "Disable", target, False)
                self.call("ObjectReference", "Delete", target)
            except RuntimeError as error:  # A row may already have removed or deleted it.
                self.observations.setdefault("cleanup", []).append(f"{target['form']}: {error}"[:200])
        self.spawned.clear()
        if self.carrier_descriptor:
            self.call("PO3_SKSEFunctions", "SetSoundDescriptor", None, self.form("carrier"), self.carrier_descriptor)
            self.carrier_descriptor = None
        self.camera_off()
        self.call("Actor", "DispelAllSpells", PLAYER)
        self.call("Actor", "RestoreActorValue", PLAYER, "Health", 100000.0)

    def console(self, command: str) -> list[str]:
        return self.invoke("console", {"command": command, "capture": True}, "console " + command).get("lines", [])

    def play(self, sound: dict, source: dict) -> int:
        """Play a sound descriptor at a reference through the carrier sound marker; Sound.Play takes markers only."""
        carrier = self.form("carrier")
        if self.carrier_descriptor is None:
            self.carrier_descriptor = rows.reference(self.call("Sound", "GetDescriptor", carrier))
        self.call("PO3_SKSEFunctions", "SetSoundDescriptor", None, carrier, sound)
        return self.call("Sound", "Play", carrier, source)

    # Fixture and staging
    def cell(self):
        return self.invoke("inspect", {"kind": "scene"}, "scene").get("cell")

    def god_mode(self):
        for _ in range(2):
            text = " ".join(self.console("tgm")).casefold()
            if re.search(r"god mode\W+(on|enabled)", text):
                return
            if not re.search(r"god mode\W+(off|disabled)", text):
                raise RuntimeError(f"tgm printed no God Mode state: {text!r}")
        raise RuntimeError("God mode did not turn on")

    def load_save(self, name: str):
        if "Main Menu" not in self.menus():
            self.call("Game", "QuitToMainMenu")
            self.until("Main menu did not open", lambda: "Main Menu" in self.menus(), timeout=120)
            time.sleep(2.0)
        self.invoke("game", {"action": "load", "name": name}, "load " + name)
        self.until(f"{name} did not load", self.loaded, timeout=300)
        time.sleep(2.0)

    def enter_fixture(self, fresh: bool):
        fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
        if fresh or "Main Menu" in self.menus() or not self.loaded() or self.cell() != fixture["cell"]:
            self.load_save(fixture["save"])
            self.check("fixture cell", self.cell(), fixture["cell"])
            self.god_mode()
        self.camera_off()
        self.staging = monster_stage.Stage(self, self.position(PLAYER))

    def enter_cage(self):
        self.enter_fixture(fresh=True)
        self.staging = monster_stage.Stage.from_fixture(self, monster_stage.CAGE)
        self.staging.view()

    def stage(self, distance: float = STAGE_DISTANCE) -> dict:
        """An XMarker on the floor `distance` units ahead of the player."""
        player = self.ref(PLAYER)
        x, y, z = (float(value) for value in player["position"])
        heading = float(player["rotation"][2])
        marker = self.place(self.form("xmarker"), PLAYER)
        self.call("ObjectReference", "SetPosition", marker, x + distance * math.sin(heading), y + distance * math.cos(heading), z)
        return marker

    def enter_outdoors(self):
        """Noon in clear weather on the tundra west of Whiterun; QASmoke is too dark to judge a frame."""
        if "Main Menu" in self.menus() or not self.loaded():
            self.enter_fixture(fresh=True)
        if (self.cell() or {}).get("editorId") != OUTDOOR_CELL:
            self.console(f"coc {OUTDOOR_CELL}")
            time.sleep(2.0)
            self.until("Outdoor cell did not load", self.loaded, timeout=180)
            time.sleep(3.0)
            self.check("outdoor cell", (self.cell() or {}).get("editorId"), OUTDOOR_CELL)
        self.camera_off()
        self.console("set gamehour to 12")
        self.console(f"fw {CLEAR_WEATHER}")
        time.sleep(1.0)
        self.staging = monster_stage.Stage(self, self.position(PLAYER))

    def camera_on(self):
        if not self.freecam:
            self.invoke("camera", {"action": "freecam", "on": True}, "freecam on")
            self.freecam = True

    def camera_off(self):
        if self.invoke("camera", {"action": "get"}, "camera").get("freeCam"):
            self.invoke("camera", {"action": "freecam", "on": False}, "freecam off")
        self.freecam = False

    def frame(self, target: dict, **pose):
        if self.staging is None:
            self.staging = monster_stage.Stage(self, self.position(PLAYER))
        actor = bool(self.ref(target).get("actor"))
        if actor:
            self.call("Actor", "SetDontMove", target, True)
            self.call("Actor", "EnableAI", target, True)
        placement = self.staging.place(target, actor=actor, minimum_distance=pose.get("distance", 0))
        self.observations.setdefault("stage_placements", []).append(dict(reference=target, placement=placement))

    def image(self, label: str):
        from PIL import Image

        path = self.capture(label)
        with Image.open(path) as image:
            return path, image.copy()

    def log_lines(self, names: list[str]) -> list[str]:
        self.poll_logs()
        lines = [line for cursor in self.cursors for line in cursor.lines]
        return [line for line in lines if any(name.casefold() in line.casefold() for name in names)]

    def no_script_errors(self, names: list[str]):
        self.check("no Papyrus lines from " + ", ".join(names), self.log_lines(names), [])


# Rows


def fixture_row(row: MonsterRow, base_save: str):
    row.load_save(base_save)
    row.console(f"coc {TEST_CELL}")
    time.sleep(3.0)
    row.until("Test cell did not load", row.loaded, timeout=300)
    time.sleep(3.0)
    row.god_mode()
    for key in ("position", "rotation", "base", "formId"):
        row.check(f"inspect refs reports {key}", key in row.ref(PLAYER), True)
    row.invoke("game", {"action": "save", "name": FIXTURE_SAVE}, "save fixture")

    def saved():
        listing = row.invoke("game", {"action": "list", "filter": FIXTURE_SAVE, "limit": 5}, "saves")
        return any(save["name"].casefold().startswith(FIXTURE_SAVE.casefold()) and save["mtimeUnix"] >= row.started - 5
                   for save in listing.get("saves", []))
    row.until("Fixture save was not written", saved, timeout=60)
    marker = row.stage()
    row.frame(marker, side="back", distance=900)
    row.capture("staging-area")
    row.cleanup()
    FIXTURE.parent.mkdir(parents=True, exist_ok=True)
    FIXTURE.write_text(json.dumps({"save": FIXTURE_SAVE, "cell": row.cell(), "base_save": base_save,
                                   "created": datetime.now(timezone.utc).isoformat()}, indent=2), encoding="utf-8")


def summon_refs(row: MonsterRow) -> dict[str, list[float]]:
    """Living, loaded skeletons placed from the six summon bases, by reference.

    A placed templated actor's own base is a temporary leveled base (0xFF...), so the base it was placed from comes
    from Actor.GetActorBase."""
    bases = {fid(row.form(key)) for key in FORMS["skeletons"]}
    found = {}
    for actor in row.refs("Actor"):
        state = actor.get("actor", {})
        if fid(actor["base"]) >> 24 != 0xFF or not state.get("alive") or not state.get("loaded3D"):
            continue
        try:
            placed_from = row.call("Actor", "GetActorBase", {"form": actor["formId"]})
        except RuntimeError:  # a dismissed summon can be deleted between the listing and this call
            continue
        if placed_from and fid(placed_from) in bases:
            found[actor["formId"]] = actor["position"]
    return found


def distance(a, b) -> float:
    return math.dist([float(v) for v in a[:2]], [float(v) for v in b[:2]])


def necromancer(row: MonsterRow):
    """Each batch comes from the priest's own cast; its AI is then turned off so a recast cannot overlap the timings."""
    row.enter_fixture(fresh=True)
    findings = row.observations
    spell = row.form("summon_spell")

    def batch(name: str, timeout: float) -> dict:
        """A whole batch: one skeleton per summon effect, each counted once its 3D has loaded."""
        def whole():
            found = summon_refs(row)
            return found if len(found) >= len(FORMS["skeletons"]) else None
        return row.until(name, whole, timeout=timeout, interval=0.25)

    def fight(far: float):
        corpse = row.place(row.form("bandit"), row.stage(far - 150.0))
        priest = row.place(row.form("priest"), row.stage(far))
        row.until("Priest 3D did not load", lambda: row.call("ObjectReference", "Is3DLoaded", priest), timeout=20)
        row.call("Actor", "Kill", corpse, None)
        row.call("Actor", "StartCombat", priest, PLAYER)
        summons = batch("The priest did not summon", 60)
        row.call("Actor", "EnableAI", priest, False)
        return priest, summons

    # Placement and expiry
    priest, summons = fight(800.0)
    appeared = time.monotonic()
    caster, player = row.position(priest), row.position(PLAYER)
    placement = {ref: {"to_caster": round(distance(pos, caster)), "to_player": round(distance(pos, player))} for ref, pos in summons.items()}
    findings["placement"] = {"caster": caster, "player": player, "summons": placement}
    row.capture("necro-summons")
    row.check("the priest's cast places one skeleton per summon effect", len(summons), len(FORMS["skeletons"]))
    for ref, place in placement.items():
        row.check(f"summon {ref} spawns beside its caster", place["to_caster"] < place["to_player"], True)
    row.until("Summons did not expire", lambda: not set(summons) & set(summon_refs(row)), timeout=40, interval=0.25)
    findings["expiry_seconds"] = round(time.monotonic() - appeared, 2)
    row.check("summons last their 20 seconds", 18 <= findings["expiry_seconds"] <= 26, True)

    # Caster death
    row.call("Spell", "Cast", spell, priest, priest)
    current = batch("The cast placed no summons", 15)
    row.call("Actor", "Kill", priest, None)
    killed = time.monotonic()
    row.until("Summons outlived their caster", lambda: not set(current) & set(summon_refs(row)), timeout=5, interval=0.1)
    findings["death_dismissal_seconds"] = round(time.monotonic() - killed, 2)
    row.check("summons dismissed within a second of caster death", findings["death_dismissal_seconds"] <= 1.0, True)

    # Caster unload before expiry: the caster moves to a cell that is not loaded while the player watches its summons
    row.cleanup()
    priest, summons = fight(800.0)
    row.call("ObjectReference", "MoveTo", priest, row.form("far_anchor"), 0.0, 0.0, 0.0, True)
    moved = time.monotonic()
    row.until("Caster 3D did not unload", lambda: not row.call("ObjectReference", "Is3DLoaded", priest), timeout=10, interval=0.1)
    row.until("Summons outlived their caster's unload", lambda: not set(summons) & set(summon_refs(row)), timeout=5, interval=0.1)
    findings["unload_dismissal_seconds"] = round(time.monotonic() - moved, 2)
    row.check("summons dismissed within a second of caster unload", findings["unload_dismissal_seconds"] <= 1.0, True)
    row.capture("necro-after-unload")
    row.no_script_errors(SCRIPTS["necromancer"])
    return {"observations": findings}


def necrophage(row: MonsterRow):
    row.enter_fixture(fresh=False)
    skin = row.form("rotfiend_skin")

    def drops():
        return row.count("Activator", skin)

    before = drops()
    rotfiend = row.place(row.form("rotfiend"), row.stage())
    row.until("Rotfiend 3D did not load", lambda: row.call("ObjectReference", "Is3DLoaded", rotfiend), timeout=20)
    row.frame(rotfiend, distanceScale=2.5)
    row.call("Actor", "Kill", rotfiend, None)
    time.sleep(0.3)
    row.capture("necrophage-explosion")
    row.until("Rotfiend was not removed", lambda: row.call("ObjectReference", "IsDisabled", rotfiend), timeout=10)
    time.sleep(2.0)
    row.capture("necrophage-drop")
    after = drops()
    time.sleep(3.0)
    settled = drops()
    row.observations.update(drops_before=before, drops_after=after, drops_settled=settled)
    row.check("one ingredient drop appears", after - before, 1)
    row.check("the drop appears once", settled, after)
    row.no_script_errors(SCRIPTS["necrophage"])
    row.cleanup()
    return {"observations": row.observations}


def czart(row: MonsterRow):
    row.enter_fixture(fresh=True)
    effect = row.form("hypnosis_effect")

    def hypnotized(target):
        return row.call("Actor", "HasMagicEffect", target, effect)

    frames = {}
    beast = row.place(row.form("czart"), row.stage())
    row.until("Czart 3D did not load", lambda: row.call("ObjectReference", "Is3DLoaded", beast), timeout=20)
    row.capture("czart-before")
    row.call("Actor", "StartCombat", beast, PLAYER)
    try:
        row.until("No natural hypnosis", lambda: hypnotized(beast), timeout=60, interval=0.25)
        trigger = "the Czart's own attack"
    except rows.RowTimeout:
        row.call("Spell", "Cast", row.form("hypnosis_spell"), beast, beast)
        row.until("Hypnosis did not start", lambda: hypnotized(beast), timeout=10, interval=0.1)
        trigger = "Spell.Cast of the Czart's hypnosis spell from the Czart on itself"
    started = time.monotonic()
    time.sleep(0.5)
    frames["during"] = str(row.capture("czart-hypnosis-during"))
    row.until("Hypnosis did not end", lambda: not hypnotized(beast), timeout=45, interval=0.25)
    row.observations["effect_seconds"] = round(time.monotonic() - started, 1)
    time.sleep(1.5)
    frames["after_finish"] = str(row.capture("czart-hypnosis-after-finish"))

    row.call("Spell", "Cast", row.form("hypnosis_spell"), beast, beast)
    row.until("Second hypnosis did not start", lambda: hypnotized(beast), timeout=10, interval=0.1)
    time.sleep(1.0)
    frames["second_during"] = str(row.capture("czart-hypnosis-second"))
    row.call("Actor", "Kill", beast, None)
    time.sleep(2.0)
    frames["after_kill"] = str(row.capture("czart-hypnosis-after-kill"))
    row.check("hypnosis ends with its caster", hypnotized(beast), False)
    row.no_script_errors(SCRIPTS["czart"])
    row.cleanup()
    row.observations.update(trigger=trigger, frames=frames)
    return {"status": "manual", "observations": row.observations,
            "reason": "Effect start and end are asserted; compare the during and after frames for the particles"}


def seeker(row: MonsterRow):
    """Each scenario places a fresh Seeker of the base that carries DLC2dunSeekerInvisScript in QASmoke.

    The listed reference (Dragonborn.esm:03BC84) is held disabled by an enable parent, and reloading its Apocrypha
    cell crashed the renderer, so no scenario enters or reloads that cell."""
    row.enter_fixture(fresh=True)
    findings = row.observations
    current = {}

    def state():
        return row.call("DLC2dunSeekerInvisScript", "GetState", current["ref"])

    def speed():
        return float(row.call("Actor", "GetActorValue", current["ref"], "SpeedMult"))

    def bring(far: float):
        row.cleanup()
        current["ref"] = target = row.place(row.form("seeker"), row.stage(far))
        row.until("Seeker 3D did not load", lambda: row.call("ObjectReference", "Is3DLoaded", target), timeout=20)
        row.check("a placed Seeker waits with its invisibility script", state(), "Waiting")
        row.call("Actor", "StartCombat", target, PLAYER)
        row.until("Seeker did not start its setup", lambda: speed() == 3000.0, timeout=10, interval=0.05)
        return time.monotonic()

    def stacks():
        return row.invoke("inspect", {"kind": "vm"}, "vm").get("runningStacks")

    def leave_and_return():
        for cell in (AWAY_CELL, TEST_CELL):
            row.console(f"coc {cell}")
            time.sleep(2.0)
            row.until(f"{cell} did not load", row.loaded, timeout=180)
            time.sleep(2.0)

    def probe(label: str) -> dict:
        """What a hit should change: script state, Health, the ghost flag and the active effects; plus one frame."""
        target = current["ref"]
        return {"state": state(), "health": float(row.call("Actor", "GetActorValue", target, "Health")),
                "ghost": row.call("Actor", "IsGhost", target),
                "effects": row.invoke("inspect", {"kind": "effects", "formId": target["form"]}, "effects"),
                "frame": str(row.capture(label))}

    def try_hit(route: str, far: float) -> dict:
        """One hit inside the one-second setup, before the delayed SetAlpha(0). The AI stays on: with it off the
        Seeker has no AI process, and its script's SetAlpha logs an error when the Seeker is later removed."""
        setup = bring(far)
        attempt = {"before": probe(f"seeker-{route}-before")}
        row.call("Spell", "Cast", row.form(route), PLAYER, current["ref"])
        try:
            row.until(f"{route} did not return it to normal", lambda: state() == "ReturnToNormal", timeout=3, interval=0.05)
            attempt["returned_after_seconds"] = round(time.monotonic() - setup, 2)
            time.sleep(2.5)  # past the stale continuation's one-second wait
        except rows.RowTimeout:
            attempt["returned_after_seconds"] = None
        attempt["after"] = probe(f"seeker-{route}-after")
        attempt["after"]["speed"] = speed()
        return attempt

    # The hit scenario records its evidence and never stops the row; approach, detach and death decide it.
    findings["hit"] = {"firebolt": try_hit("firebolt", 600.0), "flames": try_hit("flames", 200.0)}
    for route, attempt in findings["hit"].items():
        if attempt["returned_after_seconds"] is not None:
            row.check(f"{route}: the hit landed inside the one-second setup", attempt["returned_after_seconds"] < 1.0, True)
            row.check(f"{route}: interrupted Seeker stays normal", attempt["after"]["state"], "ReturnToNormal")
            row.check(f"{route}: interrupted Seeker keeps normal speed", attempt["after"]["speed"], 100.0)

    # Invisible beyond 512 units, then approached
    bring(900.0)
    time.sleep(1.5)
    findings["invisible"] = {"state": state(), "speed": speed(), "stacks": stacks()}
    row.check("distant Seeker polls while waiting", findings["invisible"]["state"], "Waiting")
    row.call("ObjectReference", "MoveTo", current["ref"], row.stage(250.0), 0.0, 0.0, 0.0, True)
    approached = time.monotonic()
    row.until("Proximity did not return it to normal", lambda: state() == "ReturnToNormal", timeout=5, interval=0.05)
    findings["approach_seconds"] = round(time.monotonic() - approached, 2)
    time.sleep(2.0)
    findings["approach"] = {"state": state(), "speed": speed(), "stacks": stacks()}
    row.check("approached Seeker keeps normal speed", findings["approach"]["speed"], 100.0)
    row.capture("seeker-approached")

    # Cell detach while invisible
    bring(900.0)
    time.sleep(1.5)
    leave_and_return()
    findings["detached"] = {"state": state(), "speed": speed(), "stacks": stacks()}
    row.check("detached Seeker returns to normal", findings["detached"]["state"], "ReturnToNormal")
    row.check("detached Seeker keeps normal speed", findings["detached"]["speed"], 100.0)

    # Death while invisible
    bring(900.0)
    time.sleep(1.5)
    row.call("Actor", "Kill", current["ref"], None)
    row.until("Death did not return it to normal", lambda: state() == "ReturnToNormal", timeout=5, interval=0.05)
    time.sleep(2.0)
    findings["died"] = {"state": state(), "stacks": stacks()}
    row.no_script_errors(SCRIPTS["seeker"])
    row.cleanup()
    return {"observations": findings}


def jyrik(row: MonsterRow):
    row.enter_fixture(fresh=True)
    shade = row.place(row.form("jyrik"), row.stage())
    row.until("Jyrik 3D did not load", lambda: row.call("ObjectReference", "Is3DLoaded", shade), timeout=20)
    abilities = {name: row.form(name) for name in ("flame", "frost", "storm")}

    def form_now():
        held = [name for name, spell in abilities.items() if row.call("Actor", "HasSpell", shade, spell)]
        return held

    row.call("Actor", "SetActorValue", shade, "Variable07", 1.0)
    try:
        natural = row.until("No natural form selection", form_now, timeout=15, interval=0.5)
    except rows.RowTimeout:
        natural = None
    history, transitions = [natural] if natural else [], set()
    for _ in range(80):
        row.call("dunSaarthalMasterSCRIPT", "formSelect", shade)
        held = form_now()
        row.check("exactly one elemental ability", len(held), 1)
        if history:
            transitions.add((history[-1][0], held[0]))
        history.append(held)
        if ("flame", "storm") in transitions and len(transitions) >= 6:
            break
    row.check("fire to storm observed", ("flame", "storm") in transitions, True)
    row.observations.update(natural_first_form=natural, sequence=[held[0] for held in history],
                            transitions=sorted(f"{a}->{b}" for a, b in transitions))
    row.capture("jyrik")
    row.no_script_errors(SCRIPTS["jyrik"])
    row.cleanup()
    return {"observations": row.observations}


def bogmort(row: MonsterRow):
    row.enter_fixture(fresh=True)
    quest, spell, flag = FORMS["sacrifice_quest"], row.form("sacrifice_spell"), row.form("sacrifice_filled")

    def filled():
        return float(row.call("GlobalVariable", "GetValue", flag))

    def alias_text():
        return " ".join(row.console(f"sqv {quest}"))

    def victim(far):
        body = row.place(row.form("bandit"), row.stage(far))
        row.until("Victim 3D did not load", lambda: row.call("ObjectReference", "Is3DLoaded", body), timeout=20)
        row.call("Actor", "Kill", body, None)
        row.until("Victim did not die", lambda: row.call("Actor", "IsDead", body), timeout=10)
        return body, row.call("ObjectReference", "GetNumItems", body)

    def sacrifice(body):
        row.call("Spell", "Cast", spell, PLAYER, body)
        row.until("Sacrifice was not sent", lambda: filled() == 1.0, timeout=15, interval=0.2)

    def wait_hours(hours):
        result = row.invoke("wait", {"hours": hours}, f"wait {hours} h")
        if result.get("completed") is False:
            raise RuntimeError(f"Game-time wait refused: {result}")

    # An emptied alias cancels the callback
    first, first_items = victim(300.0)
    sacrifice(first)
    row.check("alias holds the sacrifice", first["form"][-6:].casefold() in alias_text().casefold(), True)
    row.console(f"ClearQuestAliases {quest}")
    wait_hours(9)
    time.sleep(3.0)
    try:
        items = row.call("ObjectReference", "GetNumItems", first)
    except RuntimeError as error:  # The emptied body sits unloaded at the sacrifice marker.
        items = f"unreadable: {error}"[:200]
    row.observations["empty"] = {"flag": filled(), "items": items, "before": first_items}
    row.check("empty alias resets the sacrifice flag", row.observations["empty"]["flag"], 0.0)

    # A replacement during the five-second transfer wait
    old, _ = victim(300.0)
    new, new_items = victim(-300.0)
    sacrifice(old)
    wait_hours(9)
    row.until("The callback did not start", lambda: row.call("ObjectReference", "GetNumItems", old) == 0, timeout=20, interval=0.1)
    row.console(f"ClearQuestAliases {quest}")
    row.call("GlobalVariable", "SetValue", flag, 0.0)
    row.call("Spell", "Cast", spell, PLAYER, new)
    time.sleep(7.0)  # past the old callback's five-second wait
    row.observations["replaced"] = {"flag": filled(), "new_items": row.call("ObjectReference", "GetNumItems", new),
                                    "new_items_before": new_items, "alias": alias_text()[-400:]}
    row.check("new sacrifice keeps its items", row.observations["replaced"]["new_items"], new_items)
    row.check("new sacrifice stays in the alias", new["form"][-6:].casefold() in alias_text().casefold(), True)
    row.check("new sacrifice keeps the flag", filled(), 1.0)
    row.no_script_errors(SCRIPTS["bogmort"])
    row.cleanup()
    return {"observations": row.observations}


def audio(row: MonsterRow, name: str):
    spec = AUDIO[name]
    row.enter_fixture(fresh=False)
    meter = Meter()
    source = row.stage()
    music = row.form("music")
    row.call("SoundCategory", "Mute", music)
    meter.listen()
    try:
        time.sleep(1.0)
        floor = meter.peak(2.0)
        groups = {group: spec.get(group, []) for group in ("monster", "reference", "also")}
        peaks = {sound: [] for sounds in groups.values() for sound in sounds}
        for _ in range(AUDIO_PLAYS):
            for sound, played in peaks.items():
                row.play(row.form(sound), source)
                played.append(dbfs(meter.peak(2.0)))
    finally:
        meter.restore()
        row.call("SoundCategory", "UnMute", music)
    level = {group: statistics.median([p for sound in sounds for p in peaks[sound]]) for group, sounds in groups.items() if sounds}
    row.observations.update(floor_dbfs=dbfs(floor), peaks_dbfs=peaks, median_dbfs=level, expect=spec["expect"])
    row.check("monster audible above the floor", level["monster"] > dbfs(floor) + 6, True)
    row.check(spec["expect"], level["monster"] <= level["reference"] + AUDIO_TOLERANCE_DB, True)
    row.cleanup()
    return {"observations": row.observations}


def music(row: MonsterRow):
    """Push each music type, listen to the game's audio session, pop it, and require its track above the floor."""
    row.enter_fixture(fresh=False)
    meter = Meter()
    meter.listen()
    levels = {}
    try:
        for name, form in MUSIC.items():
            music_type = row.form(form)
            floor = dbfs(meter.peak(2.0))
            row.call("MusicType", "Add", music_type)
            try:
                peak = dbfs(meter.peak(MUSIC_SECONDS))
            finally:
                row.call("MusicType", "Remove", music_type)
            levels[name] = {"floor_dbfs": floor, "peak_dbfs": peak}
            time.sleep(MUSIC_FADE_SECONDS)
    finally:
        meter.restore()
    row.observations["music"] = levels
    for name, level in levels.items():
        row.check(f"{name} track audible", level["peak_dbfs"] > max(SILENT_DBFS, level["floor_dbfs"] + 6), True)
    row.cleanup()
    return {"observations": row.observations}


def inventory_frame(row: MonsterRow, base: dict, label: str) -> str:
    """Open the inventory with `base` selected in SkyUI's item list and capture its 3D preview."""
    row.invoke("input", {"action": "tap", "device": "keyboard", "key": "i", "durationMs": 80}, "open inventory")
    try:
        row.until("Inventory did not open", lambda: "InventoryMenu" in row.menus(), timeout=10)
        time.sleep(1.0)
        entries = row.gfx("get", SKYUI_ITEMS + "._entryList", "InventoryMenu", depth=2) or []
        found = [index for index, entry in enumerate(entries) if fid(entry.get("formId", 0)) == fid(base)]
        row.check(f"{label} listed once in the inventory", len(found), 1)
        row.gfx("call", SKYUI_ITEMS + ".doSetSelectedIndex", "InventoryMenu", args=[found[0], 0])
        time.sleep(1.5)
        row.check(f"{label} selected", fid(row.gfx("get", SKYUI_ITEMS + ".selectedEntry.formId", "InventoryMenu")), fid(base))
        return str(row.capture(label + "-inventory"))
    finally:
        row.invoke("menu", {"action": "close", "name": "InventoryMenu"}, "close inventory")
        row.until("Inventory did not close", lambda: "InventoryMenu" not in row.menus(), timeout=10)


def shield(row: MonsterRow):
    """Check ground models; playable shields also receive an inventory preview."""
    row.enter_cage()
    results = {}
    for name, form in SHIELDS.items():
        base, label = row.form(form), name.casefold().replace(" ", "-")
        row.call("ObjectReference", "AddItem", PLAYER, base, 1, True)
        row.check(f"{name} shield added", row.call("ObjectReference", "GetItemCount", PLAYER, base), 1)
        dropped = rows.reference(row.call("ObjectReference", "DropObject", PLAYER, base, 1))
        row.spawned.append(dropped)
        row.check(f"{name} shield has ground 3D", try_3d(row, dropped), True)
        ground = visual(row, dropped, label + "-ground", GROUND_POSE)
        row.check(f"{name} shield visible on the ground", ground["classification"], "no visible problem")
        row.camera_off()
        nonplayable = row.call("PO3_SKSEFunctions", "IsRecordFlagSet", None, base, 0x4)
        if nonplayable:
            inventory = {"status": "not-applicable", "reason": "NonPlayable ARMO flag excludes this shield from the inventory menu"}
        else:
            row.call("ObjectReference", "AddItem", PLAYER, base, 1, True)
            inventory = {"status": "pass", "frame": inventory_frame(row, base, label)}
            row.call("ObjectReference", "RemoveItem", PLAYER, base, 1, True)
        results[name] = {"ground": ground, "nonplayable": nonplayable, "inventory": inventory}
    row.observations["shields"] = results
    row.cleanup()
    return {"observations": row.observations}


def wisp(row: MonsterRow):
    """Capture each Blighted Wisp's PlaceAtMe spawn and its steady, lit cage-stage model."""
    row.enter_cage()
    results = row.observations["wisps"] = {}
    for form in WISPS:
        label = "wisp-" + form.rsplit(":", 1)[1].lower()
        marker = row.stage()
        result = results[form] = {"spawn_method": "ObjectReference.PlaceAtMe", "spawn_frames": []}
        try:
            row.console(f"sgtm {SLOW_MOTION}")
            try:
                started = time.monotonic()
                target = row.place(row.form(form), marker)
                result["reference"] = target
                row.check(label + " has loaded 3D", try_3d(row, target), True)
                with row.staging.visual(target, actor=True) as placement:
                    result["placement"] = placement
                    for index, delay in enumerate(BURST_SECONDS):
                        time.sleep(max(0.0, started + delay - time.monotonic()))
                        frame = row.capture(f"{label}-spawn-{index}")
                        result["spawn_frames"].append({"path": str(frame), "seconds_after_spawn": time.monotonic() - started})
            finally:
                row.console("sgtm 1")
            result["steady"] = visual(row, target, label + "-steady", {"distanceScale": 1.6})
            row.check(label + " steady model visible", result["steady"]["classification"], "no visible problem")
        finally:
            row.cleanup()
    return {"observations": row.observations}


# Missing-asset spawn checks


def visual(row: MonsterRow, target: dict, label: str, pose: dict) -> dict:
    """Frame a placed reference with 3D, measure it against the same view with it disabled, and classify."""
    actor = bool(row.ref(target).get("actor"))
    with row.staging.visual(target, actor=actor, pose=pose) as placement:
        time.sleep(0.3)
        shown_path, shown = row.image(label)
        nodes = row.invoke("inspect", {"kind": "nodes", "formId": target["form"], "limit": 2000}, "nodes").get("nodes", [])
        geometry = sum(1 for node in nodes if GEOMETRY.search(str(node.get("type", ""))))
        row.call("ObjectReference", "Disable", target, False)
        time.sleep(0.5)
        _, hidden = row.image(label + "-hidden")
        row.call("ObjectReference", "Enable", target, False)
        metrics = [frame_metrics(shown, hidden)]
        return {"classification": classify_visual(metrics, True, geometry), "metrics": metrics, "geometry_nodes": geometry,
                "placement": placement, "baseline_luma": luma(hidden), "frames": [str(shown_path)], "representative": str(shown_path)}


def try_3d(row: MonsterRow, target: dict) -> bool:
    try:
        row.until("No 3D", lambda: row.call("ObjectReference", "Is3DLoaded", target), timeout=10)
        return True
    except rows.RowTimeout:
        return False


def check_placed(row: MonsterRow, base: dict, actor: bool) -> dict:
    target = row.place(base, row.stage())
    if not try_3d(row, target):
        path = row.capture("no-3d")
        return {"classification": "invisible or purple", "reason": "no 3D within 10 s", "frames": [str(path)], "representative": str(path)}
    pose = {"distanceScale": 1.6} if actor else {"distance": 250, "eyeHeight": 2.0, "pitchDeg": 30}
    result = visual(row, target, "placed", pose)
    if actor:
        row.call("Actor", "StartCombat", target, PLAYER)
        time.sleep(4.0)
        row.frame(target, distanceScale=1.6)
        result["frames"].append(str(row.capture("combat")))
        row.call("Actor", "Kill", target, None)
        time.sleep(2.5)
        result["frames"].append(str(row.capture("dead")))
    return result


def check_spell(row: MonsterRow, spell: dict, mode: str) -> dict:
    """Cast at the dummy (or on the player for self spells) in slow motion, capture a burst from launch to impact
    after each cast, and compare each frame with the view before."""
    if mode == "addspell":
        row.frame(PLAYER, distanceScale=1.6)
        before, baseline = row.image("before")
        row.call("Actor", "AddSpell", PLAYER, spell, False)
        time.sleep(2.0)
        path, image = row.image("ability")
        row.call("Actor", "RemoveSpell", PLAYER, spell)
        metrics = [frame_metrics(image, baseline)]
        return {"classification": classify_visual(metrics), "metrics": metrics, "baseline": str(before), "baseline_luma": luma(baseline),
                "frames": [str(path)], "representative": str(path)}
    effect = row.call("Spell", "GetNthEffectMagicEffect", spell, 0)
    delivery = row.call("MagicEffect", "GetDeliveryType", rows.reference(effect))
    if delivery == 0:  # self
        source = target = PLAYER
        row.frame(PLAYER, distanceScale=1.8)
    else:
        source, target = PLAYER, row.place(row.form("bandit"), row.stage())
        try_3d(row, target)
        row.call("Actor", "EnableAI", target, False)
        middle = row.stage(STAGE_DISTANCE / 2)
        row.frame(middle, side="right", distance=600)
    time.sleep(0.5)
    before, baseline = row.image("before")
    metrics, frames = [], []
    row.console(f"sgtm {SLOW_MOTION}")
    try:
        for cast in range(CASTS):  # a second cast keeps a concentration spell visible
            row.call("Spell", "Cast", spell, source, target)
            cast_at = time.monotonic()
            for index, delay in enumerate(BURST_SECONDS):
                time.sleep(max(0.0, cast_at + delay - time.monotonic()))
                path, image = row.image(f"cast-{cast}-{index}")
                metrics.append(frame_metrics(image, baseline))
                frames.append(str(path))
    finally:
        row.console("sgtm 1")
    best = max(range(len(metrics)), key=lambda index: metrics[index]["footprint"])
    return {"classification": classify_visual(metrics), "metrics": metrics, "baseline": str(before), "baseline_luma": luma(baseline),
            "frames": frames, "representative": frames[best], "delivery": delivery}


def check_sound(row: MonsterRow, sound: dict) -> dict:
    meter = Meter()
    source = row.stage()
    meter.listen()
    try:
        floor = dbfs(meter.peak(1.5))
        peaks = []
        for _ in range(3):
            row.play(sound, source)
            peaks.append(dbfs(meter.peak(2.5)))
    finally:
        meter.restore()
    silent = all(peak < max(SILENT_DBFS, floor + 6) for peak in peaks)
    return {"classification": "silent" if silent else "no visible problem", "floor_dbfs": floor, "peaks_dbfs": peaks}


def record_check(row: MonsterRow, item: str):
    kind, value = item.split(":", 1)
    plan = asset_plan()
    if kind == "owner":
        spec = {"id": value, "type": "NPC_", "mode": "NPC_"}
    else:
        spec = next(record for asset in plan for record in asset["records"] if record["id"] == value)
    if spec["type"] == "SNDR":
        row.enter_fixture(fresh=False)
    else:
        row.enter_outdoors()
    base = row.form(spec["id"])
    if spec["type"] == "SNDR":
        result = check_sound(row, base)
    elif spec["type"] == "SPEL":
        result = check_spell(row, base, spec["mode"])
    else:
        result = check_placed(row, base, actor=spec["type"] == "NPC_")
    result["assets"] = [asset["asset"] for asset in plan if any(r["id"] == value for r in asset["records"]) or asset["owner"] == value]
    row.cleanup()
    return {"record": spec, "check": result}


# Running


def execute(name: str, args):
    def run(row):
        if name == "fixture":
            return fixture_row(row, args.base_save)
        if name in AUDIO:
            return audio(row, name)
        if name.startswith(("record:", "owner:")):
            return record_check(row, name)
        return globals()[name](row)
    return run


def run_item(item: str, args) -> dict:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    name = re.sub(r"[^A-Za-z0-9.-]+", "_", item)  # also names the failure bundle folder
    if args.flat:
        rows.CRASH_LOGS = rows.game_logs(None) / "SKSE"  # run_row collects Crash Logger reports from here
    row = MonsterRow(name, args.out / name / stamp, args.port, args.native, args.flat)
    return rows.run_row(row, execute(item, args), args.failures)


def items(names: list[str]) -> list[str]:
    """Rows and asset items in order; 'rows', 'assets' and 'asset:<n>' (the checks for row n of assets.md) expand."""
    plan = asset_plan()
    groups = {"assets": asset_items(plan), "rows": ROW_NAMES[1:]}
    groups.update({f"asset:{number}": asset_items([asset]) for number, asset in enumerate(plan, 1)})
    everything = ROW_NAMES + groups["assets"]
    if not names:
        return everything
    chosen = []
    for name in names:
        if name not in everything and name not in groups:
            raise ValueError(f"Unknown item: {name}")
        chosen += [item for item in groups.get(name, [name]) if item not in chosen]
    return chosen


def report(folder: Path) -> Path:
    """Per-asset classification table, a contact sheet of each asset's representative frame, and for each asset a
    sheet with one strip per record (the view before, then every captured frame) for the curator."""
    from PIL import Image, ImageDraw

    summary = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
    results = {}
    for entry in summary["rows"]:
        result = json.loads(Path(entry["result"]).read_text(encoding="utf-8")) if entry.get("result") else {}
        results[entry["item"]] = (entry["verdict"], result)
    lines = ["| # | Asset | Source | Checked through | Result | Evidence |", "|---|---|---|---|---|---|"]
    tiles, strips = [], {}
    for number, asset in enumerate(asset_plan(), 1):
        keys = [f"record:{record['id']}" for record in asset["records"]] or [f"owner:{asset['owner']}"]
        classes, shown, evidence = [], None, []
        for key in keys:
            verdict, result = results.get(key, ("not run", {}))
            check = result.get("check", {})
            outcome = "crash" if verdict == "crash" else check.get("classification", verdict)
            classes.append(outcome if outcome in CLASSES else "not run")
            evidence.append(f"{key.split(':', 1)[1]} {outcome}")
            if check.get("representative") and (shown is None or CLASSES.index(classes[-1]) < CLASSES.index(shown[0])):
                shown = (classes[-1], check["representative"])
            frames = ([check["baseline"]] if "baseline" in check else []) + check.get("frames", [])
            if frames:
                strips.setdefault(number, []).append((f"{key.split(':', 1)[1]}: {outcome}", frames))
        known = [value for value in classes if value in CLASSES]
        overall = worst(known) if known else "not run"
        through = "owner creature (no record reaches the path)" if asset["owner"] else f"{len(keys)} record(s)"
        lines.append(f"| {number} | `{asset['asset']}` | {asset['classification']} | {through} | {overall} | {'; '.join(evidence)} |")
        tiles.append((number, overall, shown[1] if shown else None))
    size, caption = (320, 180), 22
    sheet = Image.new("RGB", (7 * size[0], 6 * (size[1] + caption)), "black")
    draw = ImageDraw.Draw(sheet)
    for index, (number, overall, path) in enumerate(tiles):
        x, y = (index % 7) * size[0], (index // 7) * (size[1] + caption)
        if path and Path(path).is_file():
            with Image.open(path) as image:
                sheet.paste(image.convert("RGB").resize(size), (x, y))
        else:
            draw.text((x + 8, y + 80), "sound only" if overall == "silent" else "no frame", fill="white")
        draw.text((x + 4, y + size[1] + 4), f"{number}: {overall}", fill="white")
    sheet_path = folder / "contact-sheet.png"
    sheet.save(sheet_path)
    thumb = (384, 216)
    (folder / "frames").mkdir(exist_ok=True)
    for number, records in strips.items():
        width = max(len(frames) for _, frames in records) * thumb[0]
        page = Image.new("RGB", (width, len(records) * (thumb[1] + caption)), "black")
        draw = ImageDraw.Draw(page)
        for line, (label, frames) in enumerate(records):
            y = line * (thumb[1] + caption)
            draw.text((4, y + 4), label, fill="white")
            for column, path in enumerate(frames):
                if Path(path).is_file():
                    with Image.open(path) as image:
                        page.paste(image.convert("RGB").resize(thumb), (column * thumb[0], y + caption))
        page.save(folder / "frames" / f"asset-{number:02d}.png")
    table = folder / "assets.md"
    table.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return table


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("items", nargs="*", help=f"rows ({', '.join(ROW_NAMES)}), record:/owner: items, 'rows', 'assets', or 'asset:<n>' (row n of assets.md)")
    parser.add_argument("--batch", action="store_true", help="run the items in order in separate processes")
    parser.add_argument("--from", dest="resume", metavar="ITEM", help="batch: start at this item")
    parser.add_argument("--launch", action="store_true", help="batch: start the game first and wait for the main menu")
    parser.add_argument("--close", action="store_true", help="batch: close the game and MO2 afterwards")
    parser.add_argument("--list", action="store_true", help="print the items and exit")
    parser.add_argument("--report", type=Path, metavar="BATCH", help="write assets.md and contact-sheet.png for a finished batch")
    parser.add_argument("--base-save", default="ES228_Base", help="fixture: the save QASmoke is entered from")
    parser.add_argument("--out", type=Path, default=RUNTIME / "rows")
    parser.add_argument("--failures", type=Path, default=RUNTIME / "failures")
    parser.add_argument("--batches", type=Path, default=RUNTIME / "batches")
    parser.add_argument("--port", type=int, help=f"DevBench port (default {rows.PORT}, or the flat lane's)")
    parser.add_argument("--native", action="store_true", help="vanilla screenshot fallback")
    parser.add_argument("--row-timeout", type=float, default=900)
    parser.add_argument("--profile", default="Dev - Classic")
    parser.add_argument("--no-relaunch", action="store_true")
    parser.add_argument("--flat", action="store_true", help="the game runs from lanes/flat without MO2 (lane.py launch flat --flat)")
    parser.add_argument("--who", help="batch: the agent holding the game slot (lane.py claim main --who WHO --wait); "
                                      "needed by --launch and by relaunches, which run as WHO")
    args = parser.parse_args()
    args.port = args.port or (lanes.devbench_port(FLAT_LANE) if args.flat else rows.PORT)
    if args.report:
        print(report(args.report))
        return
    try:
        chosen = items(args.items)
    except ValueError as error:
        parser.error(str(error))
    if args.resume:
        if args.resume not in chosen:
            parser.error(f"--from {args.resume} is not in the batch")
        chosen = chosen[chosen.index(args.resume):]
    if args.list:
        print("\n".join(chosen))
        return
    if not args.batch:
        if len(chosen) != 1:
            parser.error("give exactly one item, or use --batch")
        result = run_item(chosen[0], args)
        print(json.dumps({key: result.get(key) for key in ("row", "status", "result", "bundle")}, indent=2))
        raise SystemExit(0 if result["status"] in rows.PASSING else 1)

    def command(item):
        return [sys.executable, str(Path(__file__).resolve()), item, "--out", str(args.out), "--failures", str(args.failures),
                "--port", str(args.port), "--base-save", args.base_save] + (["--native"] if args.native else []) + (["--flat"] if args.flat else [])

    folder = args.batches / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    relaunches = not (args.no_relaunch or args.flat)
    if (args.launch or relaunches) and not args.who:
        parser.error("--launch and relaunches start the game, so they need --who: the agent that holds the game slot "
                     "(or pass --no-relaunch)")
    if args.launch:
        if args.flat:
            rows.require_slot(args.who, FLAT_LANE)
            rows.lane("launch", "flat", "--flat", "--who", args.who, "--doing", "monster rows",
                      "--wait", "menu", "--timeout", "600", timeout=720)
        else:
            rows.launch(args.profile, args.who, "monster rows")
    try:
        restart = (lambda: rows.relaunch(args.profile, args.who)) if relaunches else None
        passed = rows.run_batch(chosen, command, folder, args.row_timeout, restart)
    finally:
        if args.close:
            if args.flat:
                rows.lane("launch", "flat", "--close", "--flat")
            else:
                rows.close_game()
    if any(item.startswith(("record:", "owner:")) for item in chosen):
        print(report(folder))
    raise SystemExit(0 if passed else 1)


if __name__ == "__main__":
    main()
