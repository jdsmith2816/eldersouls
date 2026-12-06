"""Run issue-228 rows against named real saves and retain an evidence bundle for each failure.

The stall and hang handling adapts bryantmh/tes4skyrim's test_instance.py and repeat_case.py
(MIT; see runtime_evidence.py for the notice and the pinned commit).
"""
from __future__ import annotations

import argparse
import math
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import statistics
import time
import traceback

import runtime_evidence as evidence
from runtime_evidence import CONTROLLER, CONTROLS, GOLD, PLAYER, QUEST, ROOT, call, capture_args, retain, vm
from make_fixtures import DEFINITIONS, QUIT_SETTLE, VERIFICATION, Session
from game_guard import refuse_under_tests  # noqa: E402  (runtime_evidence put tools/reconstruct on sys.path)

sys.path.insert(0, str(ROOT / "tools/reconstruct"))
from paths import instance_processes

RUNTIME = ROOT / ".scratch/death-fix/runtime"
ENTRY_REVIEW = ROOT / "plugins/elder-souls-death/entry-review.json"
STALL_SECONDS = 30  # Quiet time before a stall is reported and the game is probed; a responsive row keeps waiting.
HANG_SECONDS = 60  # How long the main thread may stay unanswered before the row ends as a hang.
PROBE_TIMEOUT = 15
PROBE_INTERVAL = 2
SNAPSHOT_BUDGET = 120
LAUNCH_SECONDS = 600
UNSTARTED_RETRIES = 30  # Resends of a call DevBench never started because a load screen held the main thread.
PASSING = {"pass", "manual", "not-applicable"}
REPORTED = ("row", "entry", "status", "result", "bundle", "duration_seconds", "end_phase")  # What a row process prints for the batch.
LOST = {"hang", "crash"}
QUIT_VM_RACE = "SkyrimSE.exe+144EF1A"
QUIT_VM_RACE_SECONDS = 8  # Both observed hits were within 3 s; the ruling says a few seconds.
GRAVE_LIGHT_REF = "Elder Souls - Death.esp:0EA4B0"
# The statue rows talk to the Statue of Mara in LAL's start cell before character creation completes.
CHARGEN = "Alternate Start - Live Another Life.esp:000DAF"
STATUE_REF = "Alternate Start - Live Another Life.esp:1386B8"
CELL_BED = "Alternate Start - Live Another Life.esp:0386DC"
STATUE_WARNINGS = json.loads(Path(__file__).with_name("guard_policy.json").read_text(encoding="utf-8"))["statue_warnings"]
READABLE_SECONDS = 5.0  # The minimum on-screen duration accepted by the statue rows.
ROWS = {
    "standing": "death", "fall": "death", "knockback": "death", "dispel": "death",
    "grave": "grave", "second-death": "second", "rapid-recovery": "recovery",
    "mounted": "death", "water": "death", "werewolf": "death", "werebear": "death", "vampire-lord": "death",
    "owned-bed": "bed", "rented-bed": "bed", "faction-bed": "bed", "unowned-bed": "bed-reject",
    "interrupted-sleep": "bed-reject", "dungeon-bed": "bed-reject", "restored-bed": "restore",
    "guarded": "guard", "apocrypha": "owner", "coldharbour": "checkpoint",
    "nested-domains": "restore", "conditional-guard": "guard", "world-flag": "guard",
    "college-after-training": "death", "college-withdrawn": "death",
    "coldharbour-reentry": "checkpoint", "restored-bed-travel-veto": "restore",
    "guarded-door": "entry", "scripted-entry": "entry",
    "entry-shaders": "shader",
    "training-purchase": "training", "training-cap": "training", "training-cancel": "training",
    "ini-off": "ini", "killmove-reload": "killmove", "killmove-setting": "killmove-setting", "lookup-timing": "timing",
    "kill-melee": "attribution", "kill-spell": "attribution", "kill-dot": "attribution",
    "kill-rip-and-tear": "attribution", "kill-follower": "attribution", "kill-summon": "attribution",
    "kill-ancient-lich": "attribution", "kill-own-summon": "attribution", "kill-reanimated": "attribution",
    "kill-simultaneous": "attribution", "kill-environment": "attribution", "essential-bleedout": "attribution",
    "lal-campsite-death": "death", "lal-thalmor-death": "death", "lal-jail-death": "guard",
    "lal-jail-out-death": "death", "lal-open-world-death": "death", "lal-helgen-death": "death",
    "lal-cidhna-death": "guard", "lal-cidhna-out-death": "death",
    "lal-forsworn-death": "guard", "lal-forsworn-out-death": "death", "lal-forsworn-return-death": "death",
    "lal-northwatch-death": "guard", "lal-northwatch-out-death": "death",
    "statue-jail": "statue", "statue-helgen": "statue", "statue-camp": "statue", "statue-open": "statue",
    "save-surfaces": "save", "save-sleep": "save", "save-sleep-interrupted": "save", "save-window": "save",
    "save-sleep-positionfix": "save", "save-scroll": "save", "save-scroll-menu-open": "save", "save-scroll-overlay": "save",
    "save-scroll-combat": "save", "save-scroll-falling": "save", "save-scroll-foreign-block": "save",
    "save-block-lifted": "save", "save-werewolf-revert": "save", "save-death-during-read": "save",
    "save-reload-training": "save", "save-off": "save", "save-switch-flip": "save",
}
SCROLL_BOOK = "Elder Souls - Death.esp:0083F4"
SKILLS = ("OneHanded", "TwoHanded", "Marksman", "Block", "Smithing", "HeavyArmor", "LightArmor", "Pickpocket", "Lockpicking",
          "Sneak", "Alchemy", "Speechcraft", "Alteration", "Conjuration", "Destruction", "Illusion", "Restoration", "Enchanting")
_RECOVERY_OWNERS = {row["key"]: row for row in json.loads(Path(__file__).with_name("realm_policy.json").read_text(encoding="utf-8"))["recovery_owners"]}
ROWS.update({f"owner-{key}": "owner" for key in _RECOVERY_OWNERS})
# Rows the release list cannot reach. They record the reason and never contact the game.
NOT_APPLICABLE = {
    "werebear": "No enabled mod in the 1. Elder Souls profile gives the player a werebear form; scripts that name "
                "DLC2WerebearBeastRace only compare the player's race or transform NPCs (audit 2026-12-04).",
}
VISUAL = {"standing", "fall", "knockback", "grave", "coldharbour", "guarded-door", "scripted-entry", "entry-shaders", "save-scroll-overlay"}
# The action groups and fields each row reads from its fixture, by family, then per row.
FAMILY_NEEDS = {
    "death": ({"stimulus"}, set()), "grave": ({"stimulus"}, set()), "recovery": ({"stimulus"}, set()),
    "second": ({"stimulus", "between-deaths"}, {"second_gold"}),
    "ini": ({"stimulus", "kill", "sleep", "guard"}, {"victims"}),
    "bed": ({"stimulus"}, {"expected_checkpoint", "expected_source"}),
    "restore": ({"stimulus"}, {"expected_checkpoint", "expected_source"}),
    "checkpoint": ({"stimulus"}, {"expected_checkpoint", "expected_source"}),
    "bed-reject": ({"stimulus"}, {"expected_checkpoint"}),
    "guard": ({"stimulus"}, set()), "owner": ({"stimulus", "owner-outcome"}, set()),
    "entry": ({"confirm-entry", "cancel-entry"}, {"source_cell", "destination_cell"}),
    "shader": (set(), set()), "training": ({"sleep", "stimulus"}, {"expected_ranks", "expected_charge"}),
    "killmove": ({"stimulus"}, {"protected_save"}), "killmove-setting": (set(), {"expected_killmove"}),
    "attribution": ({"stimulus"}, {"victims", "expected_award"}), "timing": (set(), {"places"}), "save": (set(), set()),
    "statue": (set(), {"topics", "description", "warning", "checkpoint_kind"}),
}
ROW_NEEDS = {
    "werewolf": (set(), {"transformed_race", "normal_race", "normal_controls", "preserved_powers"}),
    "vampire-lord": (set(), {"transformed_race", "normal_race", "normal_controls", "preserved_powers"}),
    "college-after-training": ({"enter-training", "leave-training"}, set()),
    "college-withdrawn": ({"withdraw-training"}, set()),
    "owner-college-training": (set(), {"owner_destination"}),
    "apocrypha": (set(), {"entry_domain"}),
    "dispel": (set(), {"burning_effect"}),
}


def missing_fixture_fields(row, fixture):
    """The action groups and fields this row would read but its fixture lacks."""
    groups, fields = FAMILY_NEEDS[ROWS[row]]
    if row == "apocrypha":
        groups = groups - {"owner-outcome"}
    extra_groups, extra_fields = ROW_NEEDS.get(row, (set(), set()))
    actions = fixture.get("actions", {})
    return sorted({"save"} - fixture.keys() | (fields | extra_fields) - fixture.keys()) + \
        sorted(f"actions.{group}" for group in groups | extra_groups if not actions.get(group))


def same(actual, expected):
    """FormIDs match across VM wrappers. Equal numbers match across int and float. Bool stays distinct from 1."""
    if isinstance(actual, dict) and isinstance(expected, dict) and "formId" in actual and "formId" in expected:
        return actual["formId"].casefold() == expected["formId"].casefold()
    if isinstance(actual, bool) or isinstance(expected, bool):
        return type(actual) is type(expected) and actual == expected
    if isinstance(actual, (int, float)) and isinstance(expected, (int, float)):
        return actual == expected
    return type(actual) is type(expected) and actual == expected


def reference(value):
    if isinstance(value, dict):
        for key in ("formId", "form"):
            if key in value:
                return reference(value[key])
    if isinstance(value, int) and not isinstance(value, bool) and value > 0:
        return {"form": f"0x{value:08X}"}
    if isinstance(value, str) and re.fullmatch(r"(?:0x)?[0-9A-Fa-f]{1,8}", value) and int(value, 16):
        return {"form": "0x" + value.removeprefix("0x")}
    raise ValueError(f"Expected a real reference FormID, got {value!r}")


class RowTimeout(Exception):
    """A bounded wait expired while the game still answered."""


class NotApplicable(Exception):
    """The release list cannot produce the row's state."""



class StimulusFailed(Exception):
    """The player cast or swing did not produce the state the award is measured on."""


class GameLost(Exception):
    """The game's main thread stopped answering (hang) or its process exited (crash)."""

    def __init__(self, verdict, probe):
        super().__init__(f"{verdict}: " + "; ".join(probe["attempts"][-1:]))
        self.verdict, self.probe = verdict, probe


def quit_transition_vm_race(text, seconds_since_quit):
    """A crash at the quit-transition VM return site, within a few seconds of the loader's quit."""
    return (isinstance(text, str) and QUIT_VM_RACE in text and seconds_since_quit is not None
            and 0 <= seconds_since_quit <= QUIT_VM_RACE_SECONDS)


def matching_quit_race(quit_at):
    """The crash log for this quit, or None. File mtime is the crash time Crash Logger recorded."""
    if quit_at is None:
        return None
    for path in evidence.crash_logs(quit_at - 1):
        seconds = path.stat().st_mtime - quit_at
        if quit_transition_vm_race(path.read_text(encoding="utf-8", errors="replace"), seconds):
            return path, seconds
    return None


def relaunch_after_quit_race():
    """Close and start Dev - Classic again without giving up the MO2 claim."""
    refuse_under_tests("closing and relaunching the game through lane.py")
    queue = json.loads((ROOT / ".scratch/game-queue.json").read_text(encoding="utf-8"))
    holders = [entry["who"] for entry in queue if entry.get("held") and entry.get("slot") == "MO2"]
    if len(holders) != 1:
        raise RuntimeError(f"Quit-race relaunch needs one MO2 holder, found {holders}")
    holder = holders[0]
    lane = [sys.executable, str(ROOT / "tools/dev/lane.py"), "launch", "main"]
    commands = [lane + ["--close", "--who", holder, "--keep-claim"],
                lane + ["--profile", "Dev - Classic", "--exe", "SKSE", "--wait", "menu",
                        "--timeout", str(LAUNCH_SECONDS), "--who", holder,
                        "--doing", "death runner: quit-transition VM race retry"]]
    for command in commands:
        process = subprocess.run(command, capture_output=True, text=True, timeout=LAUNCH_SECONDS + 300)
        if process.returncode:
            raise RuntimeError(f"{subprocess.list2cmdline(command)} exited {process.returncode}: "
                               f"{process.stdout}{process.stderr}")



class Row:
    reuse_loaded = False  # The fixture save is already loaded and untouched; skip the reload.
    left_state = False  # The row changed game state that a reused save must not carry into the next capture.

    def __init__(self, name, fixture, out, port, native):
        self.name, self.fixture, self.out = name, fixture, out
        self.port, self.native = port, native
        self.label = name + ("-" + fixture["entry"]["capture"] if "entry" in fixture else "")
        self.assertions, self.samples, self.stalls = [], [], []
        self.capture_index = 0
        self.death_index = 0
        self.admitted = False
        self.manual_reason = None
        self.pid = None
        self.names = {}
        self.last_step = None
        self.out.mkdir(parents=True, exist_ok=False)
        self.started = time.time()
        self.cursors = [evidence.LogCursor(evidence.PAPYRUS_LOG, out / "log-Papyrus.0.log"),
                        evidence.LogCursor(evidence.NATIVE_LOG, out / "log-ElderSoulsDeath.log", keep_all=True)]

    def poll_logs(self):
        return any([cursor.poll() for cursor in self.cursors])

    def game_running(self):
        return any(process["Name"].casefold() == "skyrimse.exe" and self.pid in (None, process["ProcessId"])
                   for process in instance_processes(ROOT / "MO2"))

    def probe(self):
        """Tell a slow row from a lost game: 'responsive', 'hang', or 'crash', with the evidence."""
        result = {"at": datetime.now(timezone.utc).isoformat(), "attempts": []}
        deadline = time.monotonic() + HANG_SECONDS
        while True:
            try:
                result["frame"] = call("inspect", {"kind": "state"}, self.out, "probe", self.port, PROBE_TIMEOUT).get("frame")
                return "responsive", result
            except Exception as error:
                result["attempts"].append(f"{type(error).__name__}: {error}"[:500])
            if not self.game_running():
                return "crash", result
            if time.monotonic() >= deadline:
                try:
                    result["health"] = evidence.health(self.port)
                except Exception as error:
                    result["health"] = f"{type(error).__name__}: {error}"
                return "hang", result
            time.sleep(PROBE_INTERVAL)

    def invoke(self, tool, args, label):
        for attempt in range(UNSTARTED_RETRIES + 1):
            try:
                result = call(tool, args, self.out, label, self.port)
                break
            except Exception as error:
                verdict, probe = self.probe()
                if verdict != "responsive":
                    raise GameLost(verdict, probe) from error
                # DevBench abandons a main-thread task that a load screen kept from starting; it never ran, so resend it.
                if "abandoned before entry" not in str(error) or attempt == UNSTARTED_RETRIES:
                    raise
        if not isinstance(result, dict) or result.get("ok") is False or result.get("error"):
            raise RuntimeError(f"{tool} failed: {result!r}")
        self.last_step = {"label": label, "tool": tool, "at": datetime.now(timezone.utc).isoformat()}
        return result

    def papyrus(self, script, function, args=(), target=None):
        result = self.invoke(*vm(script, function, target, args), script + "." + function)
        if not result.get("called") or "returned" not in result or "returnedType" not in result:
            raise RuntimeError(f"Incomplete VM response: {result!r}")
        return result["returned"]

    def query(self, function):
        return self.papyrus(CONTROLLER, function, target=QUEST)

    def check(self, name, actual, expected):
        passed = same(actual, expected)
        self.assertions.append({"name": name, "actual": actual, "expected": expected, "passed": passed})
        if not passed:
            raise AssertionError(f"{name}: expected {expected!r}, got {actual!r}")

    def until(self, name, predicate, timeout=90):
        deadline = time.monotonic() + timeout
        quiet_since = time.monotonic()
        while time.monotonic() < deadline:
            result = predicate()
            if result:
                return result
            if self.poll_logs():
                quiet_since = time.monotonic()
            elif time.monotonic() - quiet_since >= STALL_SECONDS:
                verdict, probe = self.probe()
                self.stalls.append(dict(probe, step=name, quiet_seconds=round(time.monotonic() - quiet_since, 1), verdict=verdict))
                print(f"ROW STALLED in {name!r}: quiet for {STALL_SECONDS} s; game {verdict}", file=sys.stderr, flush=True)
                if verdict != "responsive":
                    raise GameLost(verdict, probe)
                quiet_since = time.monotonic()
            time.sleep(0.1)
        raise RowTimeout(name)

    def menus(self):
        result = self.invoke("menu", {"action": "list"}, "menus")
        if not isinstance(result.get("openMenus"), list):
            raise ValueError(result)
        return result["openMenus"]

    def load(self, save, verify=True, initialized=True):
        try:
            self.load_save(save, verify, initialized)
        except GameLost as error:
            raced = matching_quit_race(getattr(self, "quit_at", None)) if error.verdict == "crash" else None
            if raced is None:
                raise
            path, seconds = raced
            record = {"crash": str(path), "seconds_after_quit": round(seconds, 3), "site": QUIT_VM_RACE,
                      "retried": True}
            self.quit_vm_races = [record]
            print(f"QUIT VM RACE: {path.name} {seconds:.1f}s after QuitToMainMenu; "
                  "relaunching and retrying the row once", flush=True)
            (self.out / "quit-vm-race.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
            relaunch_after_quit_race()
            self.pid = None
            self.quit_at = None
            self.load_save(save, verify, initialized)

    def load_save(self, save, verify, initialized):
        # From the main menu (a fresh launch), Game.QuitToMainMenu never completes and the call times out.
        quit_game = self.invoke("inspect", {"kind": "state"}, "load-state").get("playerLoaded") is True
        if quit_game:
            self.quit_at = time.time()
            self.papyrus("Game", "QuitToMainMenu")
        # The Fader Menu stays open at the main menu; only a load still under way delays the next one.
        self.until("Main menu did not open", lambda: "Main Menu" in (menus := self.menus()) and "Loading Menu" not in menus)
        if quit_game:
            time.sleep(QUIT_SETTLE)
        self.invoke("game", {"action": "load", "name": save}, "load-fixture")
        self.until("Fixture did not load", lambda: self.invoke("inspect", {"kind": "state"}, "load-state").get("playerLoaded") is True
                   and not any(menu in self.menus() for menu in ("Loading Menu", "Main Menu")))
        # Logged in runtime.jsonl: a scale off 1 here that never recovers is a stuck slow-motion, not a load dip.
        self.invoke("game", {"action": "getTimeScale"}, "time-scale-after-load")
        if initialized:  # A statue row loads before character creation, which initializes the controller.
            self.until("Death controller did not initialize", lambda: self.query("IsInitialized") is True)
        self.until("Loaded respawn did not finish", lambda: self.query("GetRespawnPhase") == 0)
        self.check("idle after fixture load", self.query("GetRespawnPhase"), 0)
        if verify and save != self.fixture.get("protected_save"):
            self.preconditions(save)

    def preconditions(self, save):
        """Prove the load reproduced the state its fixture verified, so state leaked from earlier loads in this
        session cannot pass for the fixture: the fixture's own verify checks and the baseline recorded with them."""
        entry = json.loads(VERIFICATION.read_text(encoding="utf-8")).get(save, {}) if VERIFICATION.is_file() else {}
        fixture = next((item for item in json.loads(DEFINITIONS.read_text(encoding="utf-8"))["fixtures"] if item["save"] == save), None)
        if fixture is None or not entry.get("passed") or "baseline" not in entry:
            raise ValueError(f"{save} has no verified fixture baseline; rebuild it with make_fixtures.py")
        session = Session({"messages": []}, None, self.out / "preconditions", self.port)
        session.names = dict(entry.get("names", {}))
        actual = {}
        try:
            self.until(f"{save} baseline", lambda: actual.update(session.baseline()) or actual == entry["baseline"], 15)
        except RowTimeout:
            pass
        for name, expected in entry["baseline"].items():
            self.check(f"precondition {save}: {name}", actual.get(name), expected)
        for result in session.verify(fixture):
            self.check(f"precondition {save}: {json.dumps(result['check'])} (observed {result['actual']!r})", result["passed"], True)

    def capture(self, label):
        self.capture_index += 1
        label = f"{self.capture_index:04d}-{label}"
        directory = self.out / "screenshots"
        return retain(self.invoke("capture", capture_args(label, directory, self.native), label), directory)

    def gold(self):
        return self.papyrus("ObjectReference", "GetItemCount", [GOLD], PLAYER)

    def light_disabled(self):
        return self.papyrus("ObjectReference", "IsDisabled", target=self.resolve(GRAVE_LIGHT_REF))

    def ledger(self):
        return self.papyrus("GlobalVariable", "GetValueInt", target={"form": "ElderSouls_Death_PlayerGold"})

    def global_value(self, name):
        return self.papyrus("GlobalVariable", "GetValue", target={"form": name})

    def position(self, target):
        return [self.papyrus("ObjectReference", "GetPosition" + axis, target=target) for axis in "XYZ"]

    def resolve(self, identity):
        """A "Plugin.esp:LOCAL" identity, or a load-order FormID the generator already resolved."""
        if ":" not in identity:
            return reference(identity)
        plugin, local = identity.rsplit(":", 1)
        return reference(self.papyrus("Game", "GetFormFromFile", [int(local, 16), plugin]))

    def bound(self, value):
        names = getattr(self, "names", {})
        if isinstance(value, str) and value.startswith("@") and value[1:] in names:
            return names[value[1:]]
        return value

    def substitute(self, value):
        if isinstance(value, list):
            return [self.substitute(item) for item in value]
        if isinstance(value, dict):
            return {key: self.substitute(item) for key, item in value.items()}
        return self.bound(value)

    def prepare_action(self, value):
        """Bind live names, then plugin FormIDs, so a staged row does not keep a saved reference."""
        value = self.substitute(value)
        if isinstance(value, list):
            return [self.prepare_action(item) for item in value]
        if isinstance(value, dict):
            return {key: self.prepare_action(item) for key, item in value.items()}
        if isinstance(value, str) and re.fullmatch(r".+\.es[mpl]:[0-9A-Fa-f]{1,8}", value):
            return self.resolve(value)["form"]
        return value

    def apply_live_stage(self):
        """Created references do not survive a reload, so these rows place their actors after the load."""
        source = json.loads(DEFINITIONS.read_text(encoding="utf-8")).get("rows", {}).get(self.name, {})
        if "stage" not in source.get("actions", {}):
            return
        self.fixture = {**self.fixture, "save": source.get("save", "ES228_Base"), "victims": source["victims"],
                        "expected_award": source["expected_award"], "actions": source["actions"],
                        "outcome_seconds": source.get("outcome_seconds", 45),
                        "victims_from_stimulus": source.get("victims_from_stimulus", False),
                        "starts_dead": source.get("starts_dead", False)}

    def stage_arg(self, value):
        value = self.bound(value)
        if value == "player":
            return PLAYER
        if isinstance(value, str) and ":" in value:
            return self.resolve(value)
        if isinstance(value, str) and value.startswith("0x"):
            return reference(value)
        return value

    def stage_actors(self):
        self.names = {}
        self.invoke("console", {"action": "exec", "command": "player.setav magicka 500", "capture": True}, "stage-magicka")
        self.papyrus("Game", "ForceFirstPerson")
        for step in self.fixture["actions"]["stage"]:
            self.stage_step(step)

    def stage_step(self, step):
        if "god" in step:
            want = "God Mode enabled." if step["god"] else "God Mode disabled."
            def toggle():
                result = self.invoke("console", {"action": "exec", "command": "tgm", "capture": True}, "stage-god")
                return [line for line in (result.get("lines") or []) if str(line).startswith("God Mode")]
            got = toggle()
            if got != [want]:
                got = toggle()
            if got != [want]:
                raise RuntimeError(f"God mode did not switch: {got!r}")
            return
        if "moveto" in step:
            target = self.resolve(step["moveto"])
            self.invoke("console", {"action": "exec", "command": "player.moveto " + target["form"].removeprefix("0x"),
                                    "capture": True}, "stage-moveto")
            def arrived():
                if "Loading Menu" in self.menus():
                    return False
                try:
                    return self.papyrus("ObjectReference", "GetDistance", [target], PLAYER) < 800
                except RuntimeError:
                    return False
            self.until("stage moveto", arrived, 40)
            self.invoke("console", {"action": "exec", "command": "player.setav magicka 500", "capture": True}, "stage-magicka")
            self.papyrus("Game", "ForceFirstPerson")
            self.papyrus("ObjectReference", "SetAngle", [0.0, 0.0, 0.0], PLAYER)
            return
        if "settle" in step:
            time.sleep(step["settle"])
            return
        if "place" in step:
            spec = step["place"]
            placed = self.papyrus("ObjectReference", "PlaceAtMe",
                                  [self.resolve(spec["base"]), 1, True, False], self.stage_arg(spec.get("at", "player")))
            form_id = placed["formId"]
            self.names[spec["as"]] = form_id
            for command in spec.get("then", []):
                self.invoke("console", {"action": "exec", "command": command.replace("{ref}", form_id.removeprefix("0x")),
                                        "capture": True}, "stage")
            return
        if "await_base" in step:
            spec = step["await_base"]
            wanted = self.resolve(spec["base"])["form"].casefold()
            def found():
                listing = self.invoke("inspect", {"kind": "refs", "formType": "Actor", "radius": 4096, "limit": 40}, "stage-actors")
                for ref in listing.get("refs") or []:
                    form_id = ref.get("formId")
                    if not form_id or int(form_id, 16) == 0x14:
                        continue
                    try:
                        base = self.papyrus("Actor", "GetActorBase", target=reference(form_id))
                    except RuntimeError:
                        continue
                    if not isinstance(base, dict) or base.get("formId", "").casefold() != wanted:
                        continue
                    if self.papyrus("Actor", "IsDead", target=reference(form_id)) is True:
                        continue
                    self.names[spec["as"]] = form_id
                    return True
                return False
            self.until(spec["as"] + " did not appear", found, spec.get("timeout", 25))
            for command in spec.get("then", []):
                self.invoke("console", {"action": "exec",
                                        "command": command.replace("{ref}", self.names[spec["as"]].removeprefix("0x")),
                                        "capture": True}, "stage")
            return
        if "until" in step:
            spec = step["until"]
            def ready():
                target = self.stage_arg(spec["self"]) if "self" in spec else None
                return self.papyrus(spec["script"], spec["function"],
                                    [self.stage_arg(arg) for arg in spec.get("args", [])], target) == spec["equals"]
            self.until(spec.get("name", "stage until"), ready, spec.get("timeout", 20))
            return
        if "papyrus" in step:
            call = step["papyrus"]
            returned = self.papyrus(call["script"], call["function"],
                                    [self.stage_arg(arg) for arg in call.get("args", [])],
                                    self.stage_arg(call["self"]) if "self" in call else None)
            if "as" in call and isinstance(returned, dict) and "formId" in returned:
                self.names[call["as"]] = returned["formId"]
            return
        if "aim" in step:
            target = self.stage_arg(step["aim"])
            origin = [self.papyrus("ObjectReference", "GetPosition" + axis, target=PLAYER) for axis in "XYZ"]
            dest = [self.papyrus("ObjectReference", "GetPosition" + axis, target=target) for axis in "XYZ"]
            dx, dy, dz = dest[0] - origin[0], dest[1] - origin[1], (dest[2] + 60) - origin[2]
            yaw = math.degrees(math.atan2(dx, dy)) % 360
            pitch = math.degrees(math.atan2(-dz, max(math.hypot(dx, dy), 1)))
            self.papyrus("ObjectReference", "SetAngle", [pitch, 0.0, yaw], PLAYER)
            return
        raise ValueError(f"Unknown stage step {sorted(step)}")

    def record_award(self, initial):
        victims = []
        for token in self.fixture.get("victims", []):
            try:
                form = reference(self.bound(token))
                victims.append({"form": form["form"], "dead": self.papyrus("Actor", "IsDead", target=form)})
            except Exception as error:
                victims.append({"form": str(token), "error": str(error)[:200]})
        gold = self.gold()
        payload = {"initial": initial, "gold": gold, "award": gold - initial,
                   "expected": self.fixture.get("expected_award"), "victims": victims}
        (self.out / "award.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return payload

    def recovery_owner(self):
        key = self.name.removeprefix("owner-") if self.name.startswith("owner-") else "college-training"
        return self.resolve(_RECOVERY_OWNERS[key]["quest"])

    def live_victims(self):
        victims = [reference(self.bound(victim)) for victim in self.fixture["victims"]]
        if not victims or len({int(victim["form"], 16) for victim in victims}) != len(victims):
            raise ValueError("A kill row needs distinct, real victims")
        if self.name == "kill-simultaneous" and len(victims) < 2:
            raise ValueError("The simultaneous row needs at least two victims")
        expect_dead = self.fixture.get("starts_dead", False)
        for victim in victims:
            self.check("victim starts dead " + victim["form"] if expect_dead else "victim starts alive " + victim["form"],
                       self.papyrus("Actor", "IsDead", target=victim), expect_dead)
            if not expect_dead:
                self.check("victim starts outside bleedout " + victim["form"], self.papyrus("Actor", "IsBleedingOut", target=victim), False)
        return victims

    def observe_award(self, initial, expected):
        deadline = time.monotonic() + self.fixture.get("award_settle_seconds", 15)
        last = None
        stable = None
        while time.monotonic() < deadline:
            current = self.gold()
            if current == initial + expected:
                break
            if current != last:
                last, stable = current, time.monotonic()
            elif current != initial and stable is not None and time.monotonic() - stable >= 3:
                break
            time.sleep(0.2)
        self.check("observed award", self.gold() - initial, expected)
        deadline = time.monotonic() + self.fixture.get("award_observation_seconds", 3.0)
        while time.monotonic() < deadline:
            self.check("award remains one-shot", self.gold() - initial, expected)
            time.sleep(0.1)

    def observe_killmove_setting(self):
        expected = float(self.fixture["expected_killmove"])
        deadline = time.monotonic() + self.fixture.get("killmove_observation_seconds", 3.0)
        while time.monotonic() < deadline:
            self.check("player KillMove setting survives load", self.global_value("KillMove"), expected)
            time.sleep(0.1)

    def state(self, label):
        state = {"phase": self.query("GetRespawnPhase"), "gold": self.gold(), "ledger": self.ledger(),
                 "killmove": self.global_value("KillMove"), "checkpoint": self.position(reference(self.query("GetCheckpointReference"))),
                 "source": self.query("GetCheckpointSource"), "kind": self.query("GetCheckpointKind"),
                 "domain": self.query("GetCheckpointDomain"), "depth": self.query("GetDomainDepth"),
                 "sleep_starts": self.query("GetSleepStartCount"), "sleep_stops": self.query("GetSleepStopCount"),
                 "sleep_interrupted": self.query("WasLastSleepInterrupted"),
                 "grave_position": self.position(reference(self.query("GetGraveReference"))),
                 "light_disabled": self.light_disabled(),
                 "controls": [self.papyrus("Game", function) for function in CONTROLS],
                 "objective": self.papyrus("Quest", "IsObjectiveDisplayed", [10], QUEST)}
        path = self.out / (label + ".json")
        if path.exists():
            path = self.out / (label + "-" + datetime.now(timezone.utc).strftime("%H%M%S%f") + ".json")
        path.write_text(json.dumps(state, indent=2), encoding="utf-8")
        return state

    def actions(self, group, tolerate=False):
        """Run a fixture action group. With tolerate, an action the game refuses is recorded in attempts.json, not raised."""
        actions = self.fixture.get("actions", {}).get(group)
        if not actions:
            raise ValueError(f"Fixture needs actual {group!r} actions for {self.name}; no action was fabricated")
        attempts = []
        for raw in actions:
            action = self.prepare_action(raw)
            text = json.dumps(action).lower()
            forbidden = ("begindeath", "recovergold", "earncheckpoint", "onsleep", "ontraining", "killessential", "setessential", "setrecoverysuspended")
            if any(name in text for name in forbidden):
                raise ValueError("A runtime row cannot replace an engine event with a controller call")
            if (ROWS[self.name] in {"attribution", "owner"} or self.name == "college-withdrawn") and (re.search(r"\bkill(?:all)?\b", text) or "damageav" in text):
                raise ValueError("This row needs an actual combat hit, not a synthetic death")
            if group == "owner-outcome" and "wait" not in action and "capture" not in action:
                raise ValueError("An owner outcome must observe the quest, not force its recovery")
            try:
                if "wait" in action:
                    observation = action["wait"]
                    tool, args = observation["tool"], observation["args"]
                    readonly = tool == "inspect" or (tool == "menu" and args.get("action") in {"list", "describe"})
                    readonly |= tool == "gfx" and args.get("op") == "get"
                    readonly |= tool == "papyrus" and args.get("action") == "call" and args.get("function", "").startswith(("Get", "Is", "Was", "Has"))
                    if not readonly:
                        raise ValueError("Wait steps require a read-only observation")
                    def ready():
                        value = self.invoke(tool, args, group + "-wait")
                        for segment in observation["path"].split("."):
                            value = value[int(segment)] if isinstance(value, list) else value[segment]
                        if "contains" in observation:
                            return observation["contains"] in value
                        if "at_most" in observation:
                            return isinstance(value, (int, float)) and not isinstance(value, bool) and value <= observation["at_most"]
                        if "at_least" in observation:
                            return isinstance(value, (int, float)) and not isinstance(value, bool) and value >= observation["at_least"]
                        expected = observation["equals"]
                        return type(value) is type(expected) and value == expected
                    self.until(group + " observation did not settle", ready, action.get("timeout", 30))
                elif "bed" in action:
                    session = Session({"messages": json.loads(DEFINITIONS.read_text(encoding="utf-8"))["messages"]},
                                      None, self.out / "bed", self.port)
                    session.open_bed(reference(action["bed"]))
                elif action.get("capture") or action.get("tool") == "capture":
                    self.capture(group)
                elif "await_base" in action or "aim" in action:
                    self.stage_step(action)
                else:
                    self.invoke(action["tool"], action["args"], group)
                attempts.append({"action": action, "error": None})
            except (RuntimeError, RowTimeout) as error:
                if not tolerate:
                    raise
                attempts.append({"action": action, "error": f"{type(error).__name__}: {error}"[:500]})
        if tolerate:
            (self.out / (group + ".json")).write_text(json.dumps(attempts, indent=2), encoding="utf-8")

    def dialogue(self, path, **extra):
        """Read the dialogue menu's own state."""
        request = {"op": "get", "menu": "Dialogue Menu", "path": "_root.DialogueMenu_mc." + path, **extra}
        return self.invoke("gfx", request, "dialogue " + path).get("value")

    def tap(self, key):
        self.invoke("input", {"action": "tap", "device": "keyboard", "key": key, "durationMs": 60}, "tap " + key)
        time.sleep(0.2)

    def choose_topic(self, text):
        """Select a statue topic by its prompt with real key presses, as the player would."""
        self.until(f"Topic list for {text!r} did not open",
                   lambda: "Dialogue Menu" in self.menus() and self.dialogue("menuState") == "list", 30)
        prompts = [entry.get("text") for entry in self.dialogue("entries", depth=3, limit=1000) or []]
        if prompts.count(text) != 1:
            raise AssertionError(f"Topic {text!r} is not offered exactly once: {prompts!r}")
        target = prompts.index(text)
        for _ in range(2 * len(prompts)):
            selected = self.dialogue("selectedIndex")
            if selected == target:
                break
            self.tap("down" if selected < target else "up")
        self.check(f"topic {text!r} selected", self.dialogue("selectedIndex"), target)
        time.sleep(1.0)  # The menu ignores activation for 750 ms after the speaker's voice is ready.
        self.tap("enter")
        self.until(f"Topic {text!r} was not activated",
                   lambda: "Dialogue Menu" not in self.menus() or self.dialogue("menuState") != "list", 10)

    def statue_lines(self, timeout=90):
        """Every subtitle the statue shows until its dialogue closes, and how long each stayed on screen."""
        spans = []

        def sample():
            try:
                text = self.dialogue("SubtitleText.text")
            except RuntimeError:
                if "Dialogue Menu" not in self.menus():
                    return True
                raise
            now = time.monotonic()
            if not spans or spans[-1]["text"] != text:
                spans.append({"text": text, "start": now, "end": now})
            spans[-1]["end"] = now
            return "Dialogue Menu" not in self.menus()
        self.until("The statue's dialogue did not close", sample, timeout)
        lines = [{"text": span["text"], "seconds": round(span["end"] - span["start"], 2)} for span in spans if span["text"]]
        (self.out / "subtitles.json").write_text(json.dumps(lines, indent=2), encoding="utf-8")
        return lines

    def statue_start(self):
        """Choose a start through the Statue of Mara's real dialogue and read the subtitles it shows, then sleep in the
        cell bed and check that the start went ahead and claimed or deferred the first respawn point."""
        chargen = self.resolve(CHARGEN)
        self.check("character creation still open", self.papyrus("Quest", "IsCompleted", target=chargen), False)
        self.papyrus("ObjectReference", "Activate", [PLAYER, False], self.resolve(STATUE_REF))
        for topic in self.fixture["topics"]:
            self.choose_topic(topic)
        lines = self.statue_lines()
        texts = [line["text"] for line in lines]
        description = self.fixture["description"]
        self.check("start description shown", description in texts, True)
        following = lines[texts.index(description) + 1:]
        if self.fixture["warning"] is None:
            self.check("no statue warning", [text for text in texts if text in STATUE_WARNINGS.values()], [])
        else:
            self.check("warning follows the start description", [line["text"] for line in following[:1]],
                       [STATUE_WARNINGS[self.fixture["warning"]]])
            self.check(f"warning stays at least {READABLE_SECONDS} s (shown {following[0]['seconds']} s)",
                       following[0]["seconds"] >= READABLE_SECONDS, True)
        self.capture("statue-dialogue-closed")
        session = Session({"messages": json.loads(DEFINITIONS.read_text(encoding="utf-8"))["messages"]}, None,
                          self.out / "start", self.port)

        def answered(predicate):
            session.answer_messages()
            return predicate()
        self.papyrus("ObjectReference", "Activate", [PLAYER, False], self.resolve(CELL_BED))
        self.until("Character creation did not complete",
                   lambda: answered(lambda: self.papyrus("Quest", "IsCompleted", target=chargen) is True), 120)
        pending_quest = self.resolve(self.fixture["pending_initialization_quest"]) if "pending_initialization_quest" in self.fixture else None
        if pending_quest:
            self.until("The quest that delays initialization did not start",
                       lambda: answered(lambda: self.papyrus("Quest", "IsRunning", target=pending_quest) is True), 60)
        else:
            self.until("Death controller did not initialize", lambda: answered(lambda: self.query("IsInitialized") is True), 60)
        # Observe several controller polls, including the initialization gate for the vanilla start.
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            session.answer_messages()
            time.sleep(0.5)
            if pending_quest:
                self.check("initialization quest still incomplete", self.papyrus("Quest", "IsCompleted", target=pending_quest), False)
                self.check("controller waits for quest completion", self.query("IsInitialized"), False)
        if "cell" in self.fixture:
            self.check("start cell", self.papyrus("ObjectReference", "GetParentCell", target=PLAYER)["formId"].casefold(),
                       self.fixture["cell"].casefold())
        if "dungeon" in self.fixture:
            self.check("start in a dungeon-type location", self.papyrus(CONTROLLER, "IsDungeonBed", [PLAYER], QUEST), self.fixture["dungeon"])
        self.check("first respawn point", self.query("GetCheckpointKind"), self.fixture["checkpoint_kind"])
        self.capture("start-arrival")

    def death(self):
        self.death_index += 1
        self.capture("before-death")
        if not self.native:
            self.invoke("capture", {"action": "burst", "kind": "auto", "excludeUi": False,
                "count": 600, "everyNFrames": 3, "checkpointId": f"death-{self.death_index}", "outDir": str((self.out / "frames").resolve())}, "death-burst")
        self.actions("stimulus")
        seen = set()
        def sample():
            phase = self.query("GetRespawnPhase")
            self.samples.append({"at": datetime.now(timezone.utc).isoformat(), "phase": phase})
            if phase and phase not in seen:
                seen.add(phase)
                self.capture("phase-" + str(phase))
            return 2 in seen and phase == 0
        self.until("Death did not reach collapse and standing arrival", sample, self.fixture.get("timeout", 120))
        self.check("standing", self.papyrus("Actor", "IsBleedingOut", target=PLAYER), False)
        self.check("not in killmove", self.papyrus("Actor", "IsInKillMove", target=PLAYER), False)
        self.check("standing knock state", self.papyrus("PO3_SKSEFunctions", "GetActorKnockState", [PLAYER]), 0)
        self.check("normal camera after standing", self.invoke("camera", {"action": "get"}, "arrival-camera")["stateId"] in (0, 9), True)
        self.capture("arrival")
        return self.state("after")

    def recover(self):
        grave = reference(self.query("GetGraveReference"))
        before, amount = self.gold(), self.ledger()
        for _ in range(5):
            self.papyrus("ObjectReference", "Activate", [PLAYER, False], grave)
        self.until("Recovery did not consume claim", lambda: self.ledger() == 0)
        self.observe_award(before, amount)
        self.papyrus("ObjectReference", "Activate", [PLAYER, False], grave)
        self.check("repeated recovery pays nothing", self.gold(), before + amount)
        self.check("grave disabled", self.papyrus("ObjectReference", "IsDisabled", target=grave), True)
        self.check("objective cleared", self.papyrus("Quest", "IsObjectiveDisplayed", [10], QUEST), False)
        self.capture("recovered")

    def execute(self):
        self.apply_live_stage()
        family = ROWS[self.name]
        identity = self.invoke("inspect", {"kind": "state"}, "instance-identity")
        self.pid = identity.get("pid")
        expected_exe = ROOT / "MO2/Stock Game/SkyrimSE.exe"
        process = next((process for process in instance_processes(ROOT / "MO2") if process["ProcessId"] == identity.get("pid")), {})
        if not process.get("ExecutablePath"):
            raise ValueError(f"Cannot verify answering process: {identity!r}")
        self.check("instance executable", str(Path(process["ExecutablePath"]).resolve()).casefold(), str(expected_exe.resolve()).casefold())
        self.admitted = True
        self.invoke("input", {"action": "capabilities"}, "input-contract")
        if self.reuse_loaded:
            self.check("idle in the reused save", self.query("GetRespawnPhase"), 0)
        else:
            self.load(self.fixture["save"], initialized=family != "statue")
        before = None if family == "statue" else self.state("before")
        if self.name in {"college-after-training", "college-withdrawn"}:
            owner = self.recovery_owner()
            if self.name == "college-after-training":
                self.check("training fixture starts stopped", self.papyrus("Quest", "IsRunning", target=owner), False)
                self.actions("enter-training")
                self.until("Training did not start", lambda: self.papyrus("Quest", "IsRunning", target=owner) is True)
                self.actions("leave-training")
                self.until("Training did not stop", lambda: self.papyrus("Quest", "IsRunning", target=owner) is False)
            else:
                self.check("withdrawal fixture starts in training", self.papyrus("Quest", "IsRunning", target=owner), True)
                self.actions("withdraw-training")
                self.until("Training did not withdraw recovery", lambda: self.papyrus(CONTROLLER, "IsRecoverySuspended", [owner], QUEST) is True)
            self.check("training boundary has not accepted death", self.query("GetRespawnPhase"), 0)
            player_base = reference(self.papyrus("Actor", "GetActorBase", target=PLAYER))
            self.until("Training did not release its base essential flag",
                       lambda: self.papyrus("ActorBase", "IsEssential", target=player_base) is False, 15)
            self.check("training releases its base essential flag", self.papyrus("ActorBase", "IsEssential", target=player_base), False)
            before = self.state("training-boundary-before")
        if family in {"death", "grave", "second", "recovery", "ini"}:
            if family == "ini":
                for getter in ("IsGoldOnKillEnabled", "IsSkillTrainingEnabled", "IsGraveGoldEnabled"):
                    self.check(getter, self.papyrus("ESDeathNative", getter), False)
            if self.name == "mounted":
                self.check("mounted fixture", self.papyrus("Actor", "IsOnMount", target=PLAYER), True)
            if self.name == "water":
                self.check("water fixture", self.papyrus("PO3_SKSEFunctions", "IsActorInWater", [PLAYER]), True)
            if self.name in {"werewolf", "vampire-lord"}:
                self.check("transformed fixture", self.papyrus("Actor", "GetRace", target=PLAYER), self.fixture["transformed_race"])
            after = self.death()
            self.check("killmove restored", after["killmove"], before["killmove"])
            self.check("owned controls restored", after["controls"], self.fixture["normal_controls"] if self.name in {"werewolf", "vampire-lord"} else before["controls"])
            self.check("grave objective active", after["objective"], True)
            self.check("grave light enabled", self.light_disabled(), False)
            self.check("death amount", after["ledger"], 0 if family == "ini" else before["gold"])
            self.check("death debit", after["gold"], before["gold"] if family == "ini" else 0)
            if self.name == "dispel":
                effect = {"form": self.fixture["burning_effect"]}
                self.check("burning effect dispelled", self.papyrus("Actor", "HasMagicEffect", [effect], PLAYER), False)
                deadline = time.monotonic() + 10.0
                while time.monotonic() < deadline:
                    self.check("full health after the respawn", self.papyrus("Actor", "GetActorValuePercentage", ["Health"], PLAYER), 1.0)
                    time.sleep(0.2)
            if self.name in {"werewolf", "vampire-lord"}:
                self.check("normal race restored", self.papyrus("Actor", "GetRace", target=PLAYER), self.fixture["normal_race"])
                for spell in self.fixture["preserved_powers"]:
                    self.check("preserved power " + spell, self.papyrus("Actor", "HasSpell", [{"form": spell}], PLAYER), True)
            if family == "second":
                self.actions("between-deaths")
                self.death()
                self.check("second death replaces ledger", self.ledger(), self.fixture["second_gold"])
            if family == "recovery":
                self.recover()
            if family == "ini":
                victims = self.live_victims()
                self.actions("kill")
                self.until("INI-off victims did not die", lambda: all(self.papyrus("Actor", "IsDead", target=victim) is True for victim in victims))
                self.observe_award(after["gold"], 0)
                saves = self.save_files()
                self.actions("sleep")
                self.until("INI-off sleep did not complete", lambda: self.query("GetSleepStopCount") > before["sleep_stops"])
                self.until("INI-off sleep save did not settle", lambda: self.query("IsSavePending") is False, 60)
                self.check("restricted saving still saves the INI-off sleep once", len(self.new_saves(saves)["numbered"]), 1)
                self.check("disabled training panel", "CustomMenu" in self.menus(), False)
                self.actions("guard")
                self.until("Guarded death remains vanilla with INI off", lambda: self.papyrus("Actor", "IsDead", target=PLAYER) is True)
                self.check("disabled gold leaves ledger unchanged", self.ledger(), 0)
        elif family in {"bed", "bed-reject", "restore", "checkpoint"}:
            self.actions("stimulus")
            if family in {"bed", "bed-reject"}:
                self.until("No engine sleep stop was observed", lambda: self.query("GetSleepStopCount") > before["sleep_stops"])
                self.check("engine sleep started", self.query("GetSleepStartCount") > before["sleep_starts"], True)
                self.check("sleep interruption", self.query("WasLastSleepInterrupted"), self.name == "interrupted-sleep")
            expected = self.fixture["expected_checkpoint"]
            self.until("Checkpoint did not settle", lambda: self.query("GetRespawnPhase") == 0 and
                       self.query("GetCheckpointKind") == expected["kind"] and
                       (family == "bed-reject" or same(self.query("GetCheckpointSource"), self.fixture["expected_source"])))
            after = self.state("after")
            self.check("checkpoint kind", after["kind"], expected["kind"])
            self.check("checkpoint domain", after["domain"], expected["domain"])
            if self.name == "restored-bed-travel-veto":
                self.check("travel veto remains active during restoration", self.papyrus("Game", "IsFastTravelControlsEnabled"), False)
            if family == "bed-reject":
                self.check("rejected sleep preserves source", after["source"], before["source"])
                self.check("rejected sleep preserves checkpoint", after["checkpoint"], before["checkpoint"])
            else:
                self.check("checkpoint source", after["source"], self.fixture["expected_source"])
                if family == "bed":
                    self.check("successful sleep changes source", after["source"] != before["source"], True)
            self.capture("checkpoint")
        elif family in {"guard", "owner"}:
            if family == "owner" and self.name != "apocrypha":
                owner = self.recovery_owner()
                info = _RECOVERY_OWNERS[self.name.removeprefix("owner-")]
                self.check("specific owner alias filled", self.papyrus("ElderSouls_Death_RealmPolicy", "AliasOwnsRecovery", [owner, info["alias"], PLAYER], QUEST), True)
                self.check("owner protection active", self.papyrus(CONTROLLER, "IsRecoverySuspended", [owner], QUEST), False)
                if self.name == "owner-college-training":
                    marker = self.resolve(self.fixture["owner_destination"])
                    marker_cell = self.papyrus("ObjectReference", "GetParentCell", target=marker)
                    marker_position = self.position(marker)
                    away = self.papyrus("ObjectReference", "GetParentCell", target=PLAYER) != marker_cell or sum((a - b) ** 2 for a, b in zip(self.position(PLAYER), marker_position)) > 40000
                    self.check("training recovery starts away from healing marker", away, True)
            self.actions("stimulus")
            if family == "guard":
                self.until("Guarded death did not complete", lambda: self.papyrus("Actor", "IsDead", target=PLAYER) is True)
            elif self.name == "apocrypha":
                self.until("Apocrypha did not return the player", lambda: self.query("GetRespawnPhase") == 0 and self.papyrus("ElderSouls_Death_RealmPolicy", "DomainAt", [PLAYER], QUEST) != self.fixture["entry_domain"])
            else:
                self.actions("owner-outcome")
                self.until("Quest recovery did not restore the player", lambda: self.papyrus("Actor", "IsDead", target=PLAYER) is False and self.papyrus("Actor", "IsBleedingOut", target=PLAYER) is False and self.papyrus("Actor", "GetActorValue", ["Health"], PLAYER) > 0)
                if self.name != "owner-college-training":
                    self.until("Quest did not release its recovery alias", lambda: self.papyrus("ElderSouls_Death_RealmPolicy", "AliasOwnsRecovery", [owner, info["alias"], PLAYER], QUEST) is False)
                if self.name == "owner-college-training":
                    self.until("Training did not move the player to its healing marker", lambda: self.papyrus("ObjectReference", "GetParentCell", target=PLAYER) == marker_cell and sum((a - b) ** 2 for a, b in zip(self.position(PLAYER), marker_position)) <= 40000)
            self.check("guard preserves ledger", self.ledger(), before["ledger"])
            self.check("guard does not accept respawn", self.query("GetRespawnPhase"), 0)
            after = self.state("guard-after")
            for field in ("ledger", "grave_position", "light_disabled", "objective"):
                self.check("guard preserves " + field, after[field], before[field])
            self.capture("guard-result")
        elif family == "entry":
            self.actions("confirm-entry")
            self.until("Initial entry confirmation did not open", lambda: self.invoke("menu", {"action": "describe"}, "initial-entry-prompt").get("messageBoxOpen") is True)
            self.capture("initial-entry-warning")
            self.invoke("menu", {"action": "accept", "index": 0}, "initial-enter")
            self.until("Initial confirmed entry did not travel", lambda: self.papyrus("ObjectReference", "GetParentCell", target=PLAYER) == self.fixture["destination_cell"])
            self.capture("initial-confirmed-entry")
            self.load(self.fixture["save"])
            stages = {quest: self.papyrus("Quest", "GetStage", target={"form": quest}) for quest in self.fixture.get("entry_quests", [])}
            self.actions("cancel-entry")
            self.until("Pre-entry confirmation did not open", lambda: self.invoke("menu", {"action": "describe"}, "entry-prompt").get("messageBoxOpen") is True)
            self.capture("pre-entry-warning")
            self.invoke("menu", {"action": "accept", "index": 1}, "turn-back")
            self.check("cancel preserves source cell", self.papyrus("ObjectReference", "GetParentCell", target=PLAYER), self.fixture["source_cell"])
            for quest, stage in stages.items():
                self.check("cancel preserves quest " + quest, self.papyrus("Quest", "GetStage", target={"form": quest}), stage)
            self.actions("confirm-entry")
            self.until("Repeat confirmation did not open", lambda: self.invoke("menu", {"action": "describe"}, "repeat-prompt").get("messageBoxOpen") is True)
            self.invoke("menu", {"action": "accept", "index": 0}, "enter")
            self.until("Confirmed entry did not travel", lambda: self.papyrus("ObjectReference", "GetParentCell", target=PLAYER) == self.fixture["destination_cell"])
            self.capture("confirmed-entry")
        elif family == "shader":
            entry = self.fixture["entry"]
            source = self.resolve(entry["reference"])
            destination = self.resolve(entry["destination"])
            self.papyrus("ObjectReference", "MoveTo", [source, 0.0, 0.0, 0.0, False], PLAYER)
            self.until("Entry cell did not load", lambda: self.papyrus("ObjectReference", "Is3DLoaded", target=PLAYER) is True)
            prompt = self.invoke("menu", {"action": "describe"}, "arrival-prompt")
            if prompt.get("messageBoxOpen"):
                if prompt.get("bodyText") != "Death here is final. No fire will call you back.":
                    raise ValueError("Unexpected message while framing the entry")
                self.invoke("menu", {"action": "accept", "index": 0}, "acknowledge-arrival")
                self.left_state = True
            if self.papyrus("ObjectReference", "IsDisabled", target=source):
                self.manual_reason = "Entry is currently disabled; no shader default is approved from this context capture"
                self.capture("disabled-entry-context")
                return
            self.until("Entry reference has no loaded 3D", lambda: self.papyrus("ObjectReference", "Is3DLoaded", target=source) is True)
            camera = self.invoke("camera", {"action": "get"}, "camera-before")
            try:
                self.invoke("camera", {"action": "frame", "formId": source["form"], "side": "front", "distanceScale": 1.3}, "frame-entry")
                query = "ScriptedEntryWarningDomain" if entry["kind"] in {"book", "precursor"} else "EntryWarningDomain"
                domain = self.papyrus(CONTROLLER, query, [destination], QUEST)
                if domain < 0:
                    self.manual_reason = "The entry is not guarded in this fixture state; captures cannot approve an active shader"
                else:
                    self.until_fog(source)
                for candidate in (-1, 0, 1, 2, 3):
                    self.papyrus("ESDeathNative", "SetEntryShaderCandidate", [candidate])
                    frame = self.invoke("inspect", {"kind": "state"}, "shader-frame")["frame"]
                    self.until("Renderer did not advance", lambda: self.invoke("inspect", {"kind": "state"}, "shader-settle")["frame"] >= frame + 3)
                    self.capture("shader-default" if candidate == -1 else f"shader-candidate-{candidate}")
            finally:
                self.papyrus("ESDeathNative", "SetEntryShaderCandidate", [-1])
                self.invoke("camera", {"action": "freecam", "on": False}, "restore-camera")
                if camera.get("pov") in {"first", "third", "vanity"}:
                    self.invoke("camera", {"action": "setPov", "pov": camera["pov"]}, "restore-pov")
                if self.papyrus("Actor", "IsInCombat", target=PLAYER) or self.query("GetRespawnPhase") != 0:
                    self.left_state = True
        elif family == "training":
            ranks = {skill: self.papyrus("Actor", "GetBaseActorValue", [skill], PLAYER) for skill in self.fixture["expected_ranks"]}
            self.actions("sleep")
            self.until("Training sleep did not complete", lambda: self.query("GetSleepStopCount") > before["sleep_stops"])
            self.until("Training panel did not open", lambda: "CustomMenu" in self.menus())
            self.capture("training-panel")
            self.actions("stimulus")
            self.until("Training panel did not close", lambda: "CustomMenu" not in self.menus())
            for skill, expected in self.fixture["expected_ranks"].items():
                self.check(skill + " rank", self.papyrus("Actor", "GetBaseActorValue", [skill], PLAYER), float(expected))
            self.check("training charge", self.gold(), before["gold"] - self.fixture["expected_charge"])
            (self.out / "training-before.json").write_text(json.dumps(ranks, indent=2), encoding="utf-8")
            self.capture("training-result")
        elif family == "killmove":
            self.actions("stimulus")
            self.load(self.fixture["protected_save"])
            self.until("Saved native protection did not restore", lambda: self.query("GetRespawnPhase") == 0)
            self.check("KillMove restored after reload", self.global_value("KillMove"), before["killmove"])
            self.capture("protection-restored")
        elif family == "killmove-setting":
            self.observe_killmove_setting()
            self.capture("killmove-setting")
        elif family == "timing":
            self.measure_lookups()
        elif family == "attribution":
            self.query("IsInitialized")
            self.papyrus(CONTROLLER, "SetAttributionTracing", [True], QUEST)
            try:
                if self.fixture.get("actions", {}).get("stage"):
                    self.stage_actors()
                paid_from = self.gold()
                if not self.fixture.get("victims_from_stimulus"):
                    victims = self.live_victims()
                self.actions("stimulus")
                if self.fixture.get("victims_from_stimulus"):
                    victims = [reference(self.bound(token)) for token in self.fixture["victims"]]
            except RowTimeout as error:
                raise StimulusFailed(str(error)) from error
            expected_dead = self.name != "essential-bleedout"
            try:
                self.until("Victim outcome did not occur", lambda: all(
                    self.papyrus("Actor", "IsDead", target=victim) is expected_dead for victim in victims),
                           self.fixture.get("outcome_seconds", 45))
                if self.name == "essential-bleedout":
                    self.until("Essential target never entered bleedout", lambda: all(
                        self.papyrus("Actor", "IsBleedingOut", target=victim) is True for victim in victims))
                self.observe_award(paid_from, self.fixture["expected_award"])
            finally:
                try:
                    self.record_award(paid_from)
                except Exception:
                    pass
                try:
                    self.papyrus(CONTROLLER, "SetAttributionTracing", [False], QUEST)
                except Exception:
                    pass
            try:
                self.capture("attribution-result")
            except RuntimeError as error:
                if "capture provider" not in str(error):
                    raise
        elif family == "save":
            self.save_row()
        elif family == "statue":
            self.statue_start()
        else:
            raise ValueError(f"Unknown row family {family}")

    def save_files(self):
        """Each save file's modification time, by name."""
        listing = self.invoke("game", {"action": "list", "limit": 5000}, "save-list")
        if listing.get("truncated"):
            raise ValueError("The save list was truncated; the row cannot count new saves")
        return {item["name"]: item["mtimeUnix"] for item in listing["saves"]}

    def new_saves(self, before):
        """Saves written or rewritten since the before listing, by kind."""
        time.sleep(3)  # A save the engine is still writing lists only once its file is complete.
        written = {"numbered": [], "quick": [], "auto": [], "other": []}
        for name, mtime in self.save_files().items():
            if before.get(name) != mtime:
                lowered = name.casefold()
                kind = "quick" if lowered.startswith("quicksave") else "auto" if lowered.startswith("autosave") else \
                    "numbered" if re.match(r"save\d+_", lowered) else "other"
                written[kind].append(name)
        return written

    def scroll_count(self):
        return self.papyrus("ObjectReference", "GetItemCount", [self.resolve(SCROLL_BOOK)], PLAYER)

    def ranks(self):
        return [self.papyrus("Actor", "GetBaseActorValue", [skill], PLAYER) for skill in SKILLS]

    def frame_rate(self):
        first, started = self.invoke("inspect", {"kind": "state"}, "fps-start")["frame"], time.monotonic()
        time.sleep(2)
        return (self.invoke("inspect", {"kind": "state"}, "fps-end")["frame"] - first) / (time.monotonic() - started)

    def saving_state(self, expected, label):
        if "blocked" in expected:
            self.until(label + ": saving block did not settle",
                       lambda: self.papyrus("ESDeathNative", "IsSavingBlocked") is expected["blocked"], 5)
        for key, function in (("blocked", "IsSavingBlocked"), ("waiting_blocked", "IsWaitingBlocked")):
            if key in expected:
                self.check(f"{label}: {function}", self.papyrus("ESDeathNative", function), expected[key])
        if "scroll" in expected:
            self.check(label + ": Elder Scroll count", self.scroll_count(), expected["scroll"])
        if "checkpoint_kind" in expected:
            self.check(label + ": checkpoint kind", self.query("GetCheckpointKind"), expected["checkpoint_kind"])
        if "expected_source" in self.fixture and expected.get("checkpoint_kind") == 1:
            self.check(label + ": checkpoint source", self.query("GetCheckpointSource"), self.fixture["expected_source"])

    def save_row(self):
        """Count the save files a stimulus writes, check the saving state it leaves, then optionally load the result."""
        self.check("bRestrictSaving", self.papyrus("ESDeathNative", "IsSaveRestricted"), self.fixture.get("restricted", True))
        if "max_fps" in self.fixture:
            fps = self.frame_rate()
            (self.out / "fps.json").write_text(json.dumps({"fps": fps}), encoding="utf-8")
            if fps > self.fixture["max_fps"]:
                self.manual_reason = (f"Ran at {fps:.0f} fps. The save window needs this row under a frame limit of "
                                      f"{self.fixture['max_fps']} fps or less to count as a pass")
        before = self.save_files()
        actions = self.fixture.get("actions", {})
        if actions.get("attempts"):
            self.actions("attempts", tolerate=True)
        if actions.get("stimulus"):
            self.actions("stimulus")
        if actions.get("death"):
            self.actions("death")
            seen, blocked = set(), []
            def respawned():
                phase = self.query("GetRespawnPhase")
                if phase:
                    seen.add(phase)
                    blocked.append(self.papyrus("ESDeathNative", "IsSavingBlocked"))
                return 2 in seen and phase == 0
            self.until("Death did not reach collapse and standing arrival", respawned, 120)
            self.check("saving blocked throughout the respawn", all(blocked), True)
        self.until("Save did not settle", lambda: self.query("IsSavePending") is False, 60)
        written = self.new_saves(before)
        (self.out / "saves.json").write_text(json.dumps(written, indent=2), encoding="utf-8")
        expected = self.fixture.get("expect", {})
        for kind in written:
            if kind in expected:
                self.check(f"new {kind} saves", len(written[kind]), expected[kind])
        self.saving_state(expected, "after the stimulus")
        self.capture("save-result")
        reload = self.fixture.get("reload")
        if reload:
            self.reload_save(reload, written)

    def reload_save(self, reload, written):
        files = self.save_files()
        name = reload.get("save") or max(written["numbered"], key=lambda save: files[save], default=None)
        if name not in files:
            raise ValueError(f"No save {name!r} to load; the row that writes it must run first")
        for dismiss in reload.get("dismiss", [None]):
            self.load(name, verify=False)
            loaded = time.monotonic()
            for seconds in reload.get("captures", []):
                time.sleep(max(0.0, loaded + seconds - time.monotonic()))
                self.capture(f"loaded-{seconds}s")
            self.saving_state(reload, "after loading " + name)
            if not dismiss:
                continue
            gold, ranks = self.gold(), self.ranks()
            self.until("Training panel did not reopen after the load", lambda: "CustomMenu" in self.menus(), 30)
            self.until("Training panel did not become ready", lambda: self.invoke(
                "gfx", {"op": "get", "menu": "CustomMenu", "path": "_root.ready"}, "panel-ready").get("value") is True, 20)
            self.capture("training-reopened")
            if dismiss == "escape":
                self.invoke("input", {"action": "tap", "device": "keyboard", "key": "escape"}, "dismiss-escape")
            else:
                self.invoke("gfx", {"op": "call", "menu": "CustomMenu", "path": "_root.cancel"}, "dismiss-cancel")
            self.until(f"{dismiss} did not close the training panel", lambda: "CustomMenu" not in self.menus(), 20)
            time.sleep(5)
            self.check(f"{dismiss} leaves the panel closed", "CustomMenu" in self.menus(), False)
            self.check(f"{dismiss} keeps gold", self.gold(), gold)
            self.check(f"{dismiss} keeps ranks", self.ranks(), ranks)

    def bundle(self, result, root):
        """Write the failure evidence while the game is still in its failed state, before teardown."""
        path = root / f"{self.label}-{self.out.name}"
        path.mkdir(parents=True, exist_ok=False)
        bundle = {key: result.get(key) for key in ("row", "entry", "status", "error", "traceback", "save", "probe")}
        bundle.update(row_output=str(self.out), last_step=self.last_step, stalls=self.stalls,
                      last_passed_assertion=next((item for item in reversed(self.assertions) if item["passed"]), None),
                      failed_assertion=next((item for item in reversed(self.assertions) if not item["passed"]), None))
        if self.admitted and result["status"] not in LOST:
            try:
                capture = call("capture", capture_args("failure", path, self.native), path, "failure-screenshot", self.port, PROBE_TIMEOUT)
                bundle["screenshot"] = retain(capture, path).name
            except Exception as error:
                bundle["screenshot"] = f"{type(error).__name__}: {error}"
            bundle["state"] = evidence.snapshot(path, "state", self.port, PROBE_TIMEOUT, SNAPSHOT_BUDGET)
        else:
            bundle["state"] = "not read: " + ("the game no longer answers" if result["status"] in LOST else "the game was not admitted")
        for cursor in self.cursors:
            if cursor.copy.is_file():
                (path / "logs").mkdir(exist_ok=True)
                shutil.copyfile(cursor.copy, path / "logs" / cursor.copy.name)
        bundle["logs"] = [cursor.report() for cursor in self.cursors]
        crashes = evidence.crash_logs(self.started)
        for crash in crashes:
            (path / "crash").mkdir(exist_ok=True)
            shutil.copyfile(crash, path / "crash" / crash.name)
        bundle["crash_logs"] = [crash.name for crash in crashes]
        (path / "bundle.json").write_text(json.dumps(bundle, indent=2), encoding="utf-8")
        return path

    def measure_lookups(self):
        """Time the realm lookups against the DevBench round trip in each fixture place."""
        calls = {"round-trip": ("Utility", "GetCurrentRealTime", [], None),
                 "DomainAt": ("ElderSouls_Death_RealmPolicy", "DomainAt", [PLAYER], QUEST),
                 "GuardDomainAt": ("ElderSouls_Death_RealmPolicy", "GuardDomainAt", [PLAYER], QUEST)}
        report = []
        for place in self.fixture["places"]:
            if place["save"] != self.fixture["save"]:
                self.load(place["save"])
            timings = {}
            for name, (script, function, args, target) in calls.items():
                samples = []
                for _ in range(self.fixture.get("calls", 5)):
                    clock = time.perf_counter()
                    value = self.papyrus(script, function, args, target)
                    samples.append(round((time.perf_counter() - clock) * 1000, 2))
                    if name != "round-trip":
                        self.check(f"{function} in {place['save']}", value, place["domain"])
                timings[name] = {"samples_ms": samples, "median_ms": statistics.median(samples)}
            trip = timings["round-trip"]["median_ms"]
            report.append({"save": place["save"], "domain": place["domain"], "timings": timings})
            (self.out / "timing.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
            for name in ("DomainAt", "GuardDomainAt"):
                self.check(f"{name} median within 5 ms of the round trip in {place['save']}", timings[name]["median_ms"] - trip <= 5.0, True)
                self.check(f"{name} slowest call within 100 ms of the round trip in {place['save']}", max(timings[name]["samples_ms"]) - trip <= 100.0, True)
            self.capture("lookup-" + place["save"])

    def until_fog(self, source, seconds=5.0):
        """Wait briefly for the native log to report the entry's own fog; a reference already lit before this row logs nothing new."""
        needle = f"Entry fog: reference={int(source['form'], 16):08X}"
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            self.poll_logs()
            copy = self.cursors[1].copy
            if copy.is_file() and needle in copy.read_text(encoding="utf-8", errors="replace"):
                break
            time.sleep(0.2)
        else:
            needle = None
        (self.out / "fog.json").write_text(json.dumps({"logged": needle is not None, "waited_seconds": seconds}), encoding="utf-8")


def run_row(row, entry, args, loaded=None):
    """Run one row and write its result.json; returns the result."""
    clock = time.monotonic()
    output = args.out / row / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    output.mkdir(parents=True, exist_ok=False)
    result = {"row": row, "entry": entry, "status": "fail", "started": datetime.now(timezone.utc).isoformat()}
    runner = None
    try:
        if row in NOT_APPLICABLE:
            raise NotApplicable(NOT_APPLICABLE[row])
        raw = args.fixtures.read_bytes()
        fixtures = json.loads(raw)
        fixture = fixtures[row]
        if row == "entry-shaders":
            catalogue = json.loads(ENTRY_REVIEW.read_text())
            matches = [item for item in catalogue["entries"] if item["capture"] == entry]
            if len(matches) != 1:
                raise ValueError("--entry must identify exactly one real entry-review capture ID")
            fixture = dict(fixture, entry=matches[0], save=fixture.get("capture_saves", {}).get(entry, fixture["save"]))
            result["entry_catalogue_sha256"] = hashlib.sha256(ENTRY_REVIEW.read_bytes()).hexdigest()
        result.update(fixture_sha256=hashlib.sha256(raw).hexdigest(), fixture=fixture, save=fixture["save"])
        if row == "entry-shaders":
            raise NotApplicable("Classic ships every entry shader at 0. This row does not assert a visible effect. "
                                "Warning rows are unchanged.")
        # Row creates its own directory so a rerun can never overwrite earlier evidence.
        output.rmdir()
        runner = Row(row, fixture, output, args.port, args.native)
        runner.reuse_loaded = loaded == fixture["save"]
        runner.execute()
        result["automated_status"] = "pass"
        result["status"] = "manual" if row in VISUAL or runner.manual_reason else "pass"
        if result["status"] == "manual":
            result["reason"] = "State assertions passed; inspect the retained frames for the named visual requirement"
            if runner.manual_reason:
                result["reason"] = runner.manual_reason
    except NotApplicable as error:
        result.update(status="not-applicable", reason=str(error))
    except GameLost as error:
        result.update(status=error.verdict, error=str(error), probe=error.probe, traceback=traceback.format_exc())
    except RowTimeout as error:
        result.update(status="timeout", error=f"Timed out: {error}", traceback=traceback.format_exc())
    except StimulusFailed as error:
        result.update(status="stimulus-failed", error=str(error), traceback=traceback.format_exc())
    except Exception as error:
        result.update(error=str(error), traceback=traceback.format_exc())
    output.mkdir(parents=True, exist_ok=True)
    if runner:
        runner.poll_logs()
        if result["status"] not in PASSING:
            result["bundle"] = str(runner.bundle(result, args.failures))
        if runner.admitted and result["status"] not in LOST:
            try:
                runner.invoke("input", {"action": "releaseAll"}, "row-cleanup")
            except Exception as error:
                result["cleanup_error"] = str(error)
                if result["status"] in PASSING:
                    result["status"] = error.verdict if isinstance(error, GameLost) else "fail"
                    result["bundle"] = str(runner.bundle(result, args.failures))
            try:
                result["end_phase"] = runner.query("GetRespawnPhase")
            except Exception as error:
                result["end_phase"] = f"unread: {error}"[:300]
        runner.poll_logs()
        result.update(assertions=runner.assertions, phases=runner.samples, stalls=runner.stalls, last_step=runner.last_step,
                      logs=[cursor.report() for cursor in runner.cursors],
                      crash_logs=[str(path) for path in evidence.crash_logs(runner.started)])
    result["finished"] = datetime.now(timezone.utc).isoformat()
    result["duration_seconds"] = round(time.monotonic() - clock, 1)
    result["result"] = str(output / "result.json")
    result["left_state"] = runner is None or runner.left_state or result["status"] not in PASSING
    (output / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def run_captures(captures, args):
    """Run entry captures in order, loading a base save only when it changes or a capture left state behind."""
    results, loaded = [], None
    for capture in captures:
        result = run_row("entry-shaders", capture, args, loaded)
        results.append(result)
        if result["status"] in LOST:
            break
        loaded = None if result["left_state"] else result.get("save")
    return results


def batch_items(names):
    """Expand row names into runnable items; entry-shaders alone means every entry-review capture."""
    captures = [item["capture"] for item in json.loads(ENTRY_REVIEW.read_text(encoding="utf-8"))["entries"]]
    items = []
    for name in names or [row for row in ROWS if row != "entry-shaders"] + ["entry-shaders"]:
        row, _, entry = name.partition(":")
        if row not in ROWS or (entry and (row != "entry-shaders" or entry not in captures)):
            raise ValueError(f"Unknown row or capture: {name}")
        items += [f"{row}:{capture}" for capture in captures] if row == "entry-shaders" and not entry else [name]
    return items


def relaunch(args):
    """Close the lost game and its MO2, start them again, and wait for the main menu through lane.py, which exits
    within seconds when the game crashes on the way."""
    refuse_under_tests("closing and relaunching the game through lane.py")
    lane = [sys.executable, str(ROOT / "tools/dev/lane.py"), "launch", "main"]
    for command in (lane + ["--close"],
                    lane + ["--profile", args.profile, "--exe", "SKSE", "--wait", "menu", "--timeout", str(LAUNCH_SECONDS),
                            "--who", args.who, "--doing", "death runner: fresh launch before the next row"]):
        process = subprocess.run(command, capture_output=True, text=True, timeout=LAUNCH_SECONDS + 300)
        if process.returncode:
            raise RuntimeError(f"{subprocess.list2cmdline(command[1:])} exited {process.returncode}: {process.stdout}{process.stderr}")


def write_summary(folder, rows, stopped):
    (folder / "summary.json").write_text(json.dumps({"rows": rows, "stopped": stopped}, indent=2), encoding="utf-8")
    lines = ["| Row | Verdict | Rerun after a fresh launch | Cause | Duration (s) | Bundle |", "|---|---|---|---|---|---|"]
    for row in rows:
        rerun = row.get("rerun") or {}
        bundles = " ".join(bundle for bundle in (row["bundle"], rerun.get("bundle")) if bundle)
        lines.append(f"| {row['item']} | {row['verdict']} | {rerun.get('verdict', '')} | {row.get('cause', '')} | {row['duration_seconds']} | {bundles} |")
    if stopped:
        lines += ["", stopped]
    (folder / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def needs_fresh_launch(record):
    """A lost or timed-out row, or one that ended inside a respawn, can leave scripts and engine state in the session."""
    return record["verdict"] in LOST | {"timeout"} or record.get("end_phase") not in (0, None)


def failure_signature(record):
    """What a failed attempt ended on, with numbers masked, so one harness fault matches across rows; None when it passed."""
    if record["verdict"] in PASSING:
        return None
    path = Path(record["result"]) if record.get("result") else None
    result = json.loads(path.read_text(encoding="utf-8")) if path and path.is_file() else {}
    text = f"{result.get('error') or record.get('note') or ''} at {(result.get('last_step') or {}).get('label')}"
    return record["verdict"] + ": " + re.sub(r"0x[0-9A-Fa-f]+|\d+(?:\.\d+)?", "#", text)[:300]


def run_group(args, group):
    """Run one item, or one base save's captures, in its own process; one record per item that reported."""
    row, _, entry = group[0].partition(":")
    command = [sys.executable, str(Path(__file__).resolve()), row, "--fixtures", str(args.fixtures),
               "--out", str(args.out), "--failures", str(args.failures), "--port", str(args.port)]
    for item in group:
        command += ["--entry", item.partition(":")[2]] if entry else []
    if args.native:
        command.append("--native")
    clock = time.monotonic()
    records = [{"item": item, "verdict": "fail", "bundle": None, "result": None} for item in group]
    try:
        process = subprocess.run(command, capture_output=True, text=True, timeout=args.row_timeout * len(group))
        reports = json.loads(process.stdout)
        reports = reports if isinstance(reports, list) else [reports]
        records = records[:len(reports)] or records[:1]
        for record, report in zip(records, reports):
            record.update(verdict=report["status"], bundle=report.get("bundle"), result=report["result"],
                          duration_seconds=report.get("duration_seconds"), end_phase=report.get("end_phase"))
    except subprocess.TimeoutExpired:
        records = [dict(records[0], verdict="timeout", note=f"The row process exceeded {args.row_timeout * len(group):g} s and was stopped")]
    except (ValueError, KeyError) as error:
        records = [dict(records[0], note=f"The row process reported no result ({error}): {process.stderr[-2000:]}")]
    for record in records:
        record.setdefault("duration_seconds", None)
    if len(records) == 1 and len(group) == 1:
        records[0]["duration_seconds"] = round(time.monotonic() - clock, 1)
    return records


def batch(args, items):
    """Run each item in its own process and continue after failures. A failed gameplay row runs once more after a
    fresh launch, so state leaked within the session is told apart from a defect; a lost, timed-out or mid-respawn
    item is followed by a fresh launch before the next item. Two consecutive items that fail the same way stop the
    batch before any rerun, because a shared fault (harness, session, fixture) would fail every later item too."""
    folder = args.batches / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    folder.mkdir(parents=True)
    rows, stopped, last = [], None, (None, None)
    queue = list(items)
    while queue:
        entry = queue[0].partition(":")[2]
        group = [queue[0]]
        if entry:
            save = capture_save(args.fixtures, entry)
            while len(group) < len(queue) and queue[len(group)].startswith("entry-shaders:") and \
                    capture_save(args.fixtures, queue[len(group)].partition(":")[2]) == save:
                group.append(queue[len(group)])
        records = run_group(args, group)
        first = records[0]
        for record in records:
            signature = failure_signature(record)
            if signature and signature == last[1] and not stopped:
                stopped = f"{last[0]} and {record['item']} failed the same way ({signature}); resume with --from {record['item']}"
            last = (record["item"], signature)
        if not stopped and not entry and first["verdict"] not in PASSING and not args.no_relaunch:
            print(f"{first['item']}: {first['verdict']}; rerunning after a fresh launch", flush=True)
            try:
                relaunch(args)
            except Exception as error:
                stopped = f"Relaunch before rerunning {first['item']} failed ({error}); resume with --from {first['item']}"
            else:
                retry = run_group(args, group)[0]
                first["rerun"] = {key: retry.get(key) for key in ("verdict", "bundle", "result", "duration_seconds", "end_phase", "note")}
                first["cause"] = "leakage" if retry["verdict"] in PASSING else "reproduced"
                last = (first["item"], failure_signature(first["rerun"]))
        del queue[:len(records)]
        rows += records
        for record in records:
            print(f"{record['item']}: {record['verdict']} ({record['duration_seconds']} s)"
                  + (f"; rerun {record['rerun']['verdict']} ({record['cause']})" if "rerun" in record else ""), flush=True)
        final = records[-1].get("rerun") or records[-1]
        if not stopped and queue and needs_fresh_launch(final):
            if args.no_relaunch:
                stopped = f"Stopped after a {final['verdict']} (respawn phase {final.get('end_phase')}); resume with --from {queue[0]}"
            else:
                try:
                    relaunch(args)
                except Exception as error:
                    stopped = f"Relaunch failed ({error}); resume with --from {queue[0]}"
        write_summary(folder, rows, stopped)
        if stopped:
            break
    write_summary(folder, rows, stopped)
    print(f"Summary: {folder / 'summary.md'}")
    return all((row.get("rerun") or row)["verdict"] in PASSING for row in rows) and not stopped


def capture_save(path, capture):
    """The base save an entry capture loads: its window save, or the row's default."""
    fixture = json.loads(path.read_text(encoding="utf-8")).get("entry-shaders", {}) if path.is_file() else {}
    return fixture.get("capture_saves", {}).get(capture, fixture.get("save"))


def check_fixtures(path, items):
    """Offline: what each item's fixture lacks, so a batch never spends game time on a missing field."""
    fixtures = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    problems = {}
    for row in dict.fromkeys(item.partition(":")[0] for item in items):
        if row in NOT_APPLICABLE:
            continue
        missing = missing_fixture_fields(row, fixtures[row]) if row in fixtures else ["fixture"]
        if missing:
            problems[row] = missing
    return problems


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("rows", nargs="*", metavar="row",
                        help="one row; with --batch, rows or entry-shaders:<capture> items (default: every row and capture)")
    parser.add_argument("--batch", action="store_true", help="run the items in order and write one summary table")
    parser.add_argument("--from", dest="resume", metavar="ITEM", help="batch: start at this item")
    parser.add_argument("--fixtures", type=Path, default=RUNTIME / "fixtures.json")
    parser.add_argument("--out", type=Path, default=RUNTIME / "rows")
    parser.add_argument("--failures", type=Path, default=RUNTIME / "failures")
    parser.add_argument("--batches", type=Path, default=RUNTIME / "batches")
    parser.add_argument("--port", type=int, default=8921)
    parser.add_argument("--native", action="store_true", help="Explicit low-fidelity capture fallback; presentation remains manual")
    parser.add_argument("--entry", action="append", help="entry-shaders: capture ID from the native entry-review.json; repeat to run captures in one session")
    parser.add_argument("--row-timeout", type=float, default=3600, help="batch: seconds before a row process is stopped")
    parser.add_argument("--profile", default="Dev - Classic", help="batch: MO2 profile for a relaunch")
    parser.add_argument("--who", default="death runner", help="batch: agent named in the in-game status file on a relaunch")
    parser.add_argument("--no-relaunch", action="store_true", help="batch: stop at a hang or crash instead of relaunching")
    parser.add_argument("--check", action="store_true", help="offline: list what each batch item's fixture lacks; exit 1 if anything")
    args = parser.parse_args()
    if args.check:
        try:
            problems = check_fixtures(args.fixtures, batch_items(args.rows))
        except ValueError as error:
            parser.error(str(error))
        for row, missing in problems.items():
            print(f"{row}: {', '.join(missing)}")
        raise SystemExit(1 if problems else 0)
    if args.batch:
        try:
            items = batch_items(args.rows)
        except ValueError as error:
            parser.error(str(error))
        # Captures sharing a base save run together, so each base save loads once.
        rows = [item for item in items if not item.startswith("entry-shaders:")]
        captures = [item for item in items if item.startswith("entry-shaders:")]
        saves = list(dict.fromkeys(capture_save(args.fixtures, item.partition(":")[2]) for item in captures))
        items = rows + sorted(captures, key=lambda item: saves.index(capture_save(args.fixtures, item.partition(":")[2])))
        if args.resume:
            if args.resume not in items:
                parser.error(f"--from {args.resume} is not in the batch")
            items = items[items.index(args.resume):]
        raise SystemExit(0 if batch(args, items) else 1)
    if len(args.rows) != 1 or args.rows[0] not in ROWS:
        parser.error("give exactly one row, or use --batch")
    if args.rows[0] == "entry-shaders" and args.entry and len(args.entry) > 1:
        results = run_captures(args.entry, args)
        print(json.dumps([{key: result.get(key) for key in REPORTED} for result in results], indent=2))
        raise SystemExit(0 if all(result["status"] in PASSING for result in results) and len(results) == len(args.entry) else 1)
    result = run_row(args.rows[0], args.entry[0] if args.entry else None, args)
    print(json.dumps({key: result.get(key) for key in REPORTED}, indent=2))
    raise SystemExit(0 if result["status"] in PASSING else 1)


if __name__ == "__main__":
    main()
