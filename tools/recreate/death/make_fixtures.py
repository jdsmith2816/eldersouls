"""Build and verify the issue-228 runtime fixture saves from fixtures.json.

Each fixture loads its source save, runs its DevBench steps, saves under its exact name in the
running profile, reloads that save, and checks the declared state. The runner's row file
(.scratch/death-fix/runtime/fixtures.json) receives each row's `save` and the verified runner
fields; action groups already in that file are kept.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re
import time
import urllib.error
import urllib.request

from runtime_evidence import CONTROLLER_STATE  # also puts tools/reconstruct on sys.path
from game_guard import refuse_under_tests  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
DEFINITIONS = Path(__file__).with_name("fixtures.json")
RUNTIME = ROOT / ".scratch/death-fix/runtime"
VERIFICATION = RUNTIME / "fixture-verification.json"
STATUS = ROOT / ".scratch/ingame-status.txt"
PLAYER = {"form": "0x14"}
CONTROLLER = ("ElderSouls_DeathScript", {"form": "ElderSouls_Death_MainQuest"})
DEATH_MOD = ROOT / "MO2/mods/Elder Souls - Death"
# A load sent as soon as the main menu opens after Game.QuitToMainMenu crashed the game: a null call inside the
# save-load request while the old world was still tearing down (Crash Logger, 2026-12-04 14:38:45). The main menu
# shows no event for the end of that teardown, so the wait after a quit stays fixed.
QUIT_SETTLE = 2.0


def status(text):
    """One overwritten line telling the curator what the game screen is about to show."""
    STATUS.write_text(f"{datetime.now():%H:%M} DeathFixtures: {text}\n", encoding="utf-8")


class Session:
    def __init__(self, definitions, saves, out, port):
        self.definitions, self.saves, self.out, self.port = definitions, saves, out, port
        self.names = {}
        self.god = False
        self.save_during_respawn = False
        self.rules = definitions["messages"]

    def call(self, tool, args, label, timeout=90, attempt=0):
        refuse_under_tests(f"DevBench {tool} on port {self.port}", self.port)
        request = urllib.request.Request(f"http://127.0.0.1:{self.port}/api/tool/{tool}",
            data=json.dumps(args).encode(), headers={"Content-Type": "application/json"})
        code = 200
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                result = json.loads(response.read())
        except urllib.error.HTTPError as error:
            code, result = error.code, json.loads(error.read())
        self.out.mkdir(parents=True, exist_ok=True)
        with (self.out / "calls.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps({"at": datetime.now(timezone.utc).isoformat(), "label": label,
                                     "tool": tool, "args": args, "code": code, "response": result}) + "\n")
        if code == 504 and "abandoned before entry" in json.dumps(result) and attempt < 60:
            # A load screen kept the main-thread task from starting; it never ran, so resend it.
            time.sleep(1.0)
            return self.call(tool, args, label, timeout, attempt + 1)
        if code != 200:
            raise RuntimeError(f"{tool} {label}: {result!r}")
        return result

    # Identities --------------------------------------------------------------------------
    def form(self, value):
        """Resolve "plugin:local", "$name" and "player" to a DevBench form argument."""
        if isinstance(value, list):
            return [self.form(item) for item in value]
        if isinstance(value, dict):
            return {key: self.form(item) for key, item in value.items()}
        if not isinstance(value, str):
            return value
        if value == "player":
            return PLAYER
        if value.startswith("$"):
            return {"form": self.names[value[1:]]}
        if value.startswith("edid:"):
            return {"form": value.removeprefix("edid:")}
        match = re.fullmatch(r"(.+\.es[mpl]):([0-9A-Fa-f]{1,8})", value)
        if not match:
            return value
        resolved = self.papyrus("Game", "GetFormFromFile", [int(match[2], 16), match[1]])
        if not isinstance(resolved, dict) or not resolved.get("formId"):
            raise ValueError(f"{value} does not resolve to a loaded form")
        return {"form": resolved["formId"]}

    def hex_id(self, value):
        try:
            return self.form(value)["form"].removeprefix("0x")
        except ValueError:
            # GetFormFromFile misses a reference whose cell is not loaded. The load-order ID still moves the player there.
            return self.load_order_id(value).removeprefix("0x")

    def load_order_id(self, value):
        """The load-order FormID of "plugin:local", from the plugin's index; works for references in unloaded cells."""
        plugin, local = value.rsplit(":", 1)
        local = int(local, 16)
        index = self.papyrus("Game", "GetModByName", [plugin])
        if isinstance(index, int) and 0 <= index < 0xFE:
            return f"0x{index << 24 | local & 0xFFFFFF:08X}"
        index = self.papyrus("Game", "GetLightModByName", [plugin])
        if isinstance(index, int) and 0 <= index < 0xFFFF:
            return f"0x{0xFE000000 | index << 12 | local & 0xFFF:08X}"
        raise ValueError(f"{plugin} is not in the load order")

    def text(self, value):
        """Substitute ${identity} or ${name} with the resolved hex FormID in a console command."""
        return re.sub(r"\$\{([^}]+)\}", lambda match: self.hex_id(match[1] if ":" in match[1] else "$" + match[1]), value)

    def resolve(self, value):
        """Row placeholders: "$name" is the recorded value, "Plugin.esp:LOCAL" the load-order FormID string."""
        if isinstance(value, list):
            return [self.resolve(item) for item in value]
        if isinstance(value, dict):
            return {key: self.resolve(item) for key, item in value.items()}
        if not isinstance(value, str):
            return value
        if value.startswith("$") and not value.startswith("${"):
            return self.names[value[1:]]
        if re.fullmatch(r".+\.es[mpl]:[0-9A-Fa-f]{1,8}", value):
            return self.load_order_id(value)
        return self.text(value)

    # Game calls ---------------------------------------------------------------------------
    def papyrus(self, script, function, args=(), target=None, label=None):
        request = {"action": "call", "script": script, "function": function, "args": list(args), "timeoutMs": 10000}
        if target is not None:
            request["self"] = target
        try:
            result = self.call("papyrus", request, label or f"{script}.{function}")
        except RuntimeError as error:
            if "no such member function" not in str(error):
                raise
            return self.console_member(script, function, args, target, error)
        if not result.get("called"):
            raise RuntimeError(f"{script}.{function}: {result!r}")
        return result.get("returned")

    def console_member(self, script, function, args, target, error):
        """DevBench cannot call some stock member functions. Read them from the console instead."""
        commands = {
            ("ObjectReference", "IsDisabled"): "getdisabled",
            ("Actor", "IsDead"): "getdead",
            ("Actor", "GetActorValue"): "getav " + str(args[0]).lower(),
        }
        command = commands.get((script, function))
        if command is None or not isinstance(target, dict) or "form" not in target:
            raise error
        ref = str(target["form"]).removeprefix("0x").removeprefix("0X")
        lines = self.console(f"{ref}.{command}")
        match = re.search(r"(-?\d+(?:\.\d+)?)", " ".join(lines))
        if not match:
            raise RuntimeError(f"console {ref}.{command}: {lines!r}") from error
        value = float(match.group(1))
        return value != 0.0 if function != "GetActorValue" else value

    def query(self, function, args=()):
        return self.papyrus(CONTROLLER[0], function, args, CONTROLLER[1])

    def console(self, command):
        result = self.call("console", {"action": "exec", "command": command, "capture": True}, "console")
        if not result.get("completed"):
            raise RuntimeError(f"console {command!r}: {result!r}")
        return result.get("lines") or []

    def menus(self):
        return self.call("menu", {"action": "list"}, "menus")

    def answer_messages(self):
        """Answer every open message box whose body matches a declared rule; refuse unknown ones."""
        answered = []
        while self.menus().get("messageBoxOpen"):
            box = self.call("menu", {"action": "describe"}, "message")
            body, buttons = box.get("bodyText", ""), box.get("buttons", [])
            rule = next((rule for rule in self.rules
                         if body.startswith(rule["prefix"]) and rule["button"] in buttons), None)
            if rule is None:
                raise RuntimeError(f"Unexpected message box: {body!r} {buttons!r}")
            self.call("menu", {"action": "accept", "index": buttons.index(rule["button"])}, "answer")
            answered.append(rule["prefix"])
            time.sleep(1.0)
        return answered

    def settle(self, seconds):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            self.answer_messages()
            time.sleep(0.5)
        self.answer_messages()

    def wait_loaded(self, timeout=180):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.answer_messages()
            state = self.call("inspect", {"kind": "state"}, "state")
            menus = self.menus().get("openMenus", [])
            if state.get("playerLoaded") and not {"Loading Menu", "Main Menu"} & set(menus):
                if self.papyrus("ObjectReference", "Is3DLoaded", target=PLAYER):
                    return
            time.sleep(1.0)
        raise TimeoutError("Player did not finish loading")

    def until(self, label, predicate, timeout):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.answer_messages()
            if predicate():
                return
            time.sleep(0.5)
        raise TimeoutError(label)

    def menu_idle(self):
        """The main menu is up with no load or message box over it, so a load request starts at once. The Fader Menu
        stays open at the main menu, so it is not a blocker."""
        menus = self.menus()
        return "Main Menu" in menus.get("openMenus", []) and "Loading Menu" not in menus.get("openMenus", []) \
            and not menus.get("messageBoxOpen")

    def load(self, save):
        quit_game = bool(self.call("inspect", {"kind": "state"}, "state").get("playerLoaded"))
        if quit_game:
            self.papyrus("Game", "QuitToMainMenu")
        self.until("Main menu did not open", self.menu_idle, 90)
        if quit_game:
            time.sleep(QUIT_SETTLE)
        self.call("game", {"action": "load", "name": save}, "load")
        self.until(f"The load of {save} did not begin", lambda: "Main Menu" not in self.menus().get("openMenus", []), 60)
        self.wait_loaded()

    def time_scale(self):
        """The engine's effective global time multiplier, whoever set it."""
        return self.call("game", {"action": "getTimeScale"}, "time-scale")["effective"]

    def save(self, name):
        path = self.saves / f"{name}.ess"
        started = time.time()
        self.answer_messages()
        if self.god:
            raise RuntimeError("Refusing to save in god mode; add a {\"god\": false} step")
        if self.query("GetRespawnPhase") != 0 and not self.save_during_respawn:
            raise RuntimeError("Refusing to save during a respawn; set the fixture's save_during_respawn")
        try:
            self.until("time scale", lambda: abs(self.time_scale() - 1) <= 0.001, 15)
        except TimeoutError:
            raise RuntimeError(f"Refusing to save at time scale {self.time_scale():.3f}, which stayed off 1 for 15 s. A post-load "
                               "dip clears in seconds; the fixture's time_scale trace shows the step that set it") from None
        # Open only the engine's save bit and restore it afterwards, so a quest's or beast form's waiting block stays in the save.
        blocked = self.papyrus("ESDeathNative", "IsSavingBlocked")
        self.papyrus("ESDeathNative", "SetSavingBlocked", [False])
        try:
            self.call("game", {"action": "save", "name": name}, "save")
            files, sizes = (path, path.with_suffix(".skse")), []

            def written():
                """Both files are from this save and kept their sizes since the previous poll."""
                now = [file.stat().st_size if file.is_file() and file.stat().st_mtime >= started - 1 else None for file in files]
                done = None not in now and now == sizes
                sizes[:] = now
                return done

            deadline = time.monotonic() + 60
            while not written():
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"{name}.ess and its co-save were not written")
                self.answer_messages()
                if self.papyrus("ESDeathNative", "IsSavingBlocked"):
                    # Another script closed the save bit again before the engine ran the save, which it then refused.
                    self.papyrus("ESDeathNative", "SetSavingBlocked", [False])
                    self.call("game", {"action": "save", "name": name}, "save-retry")
                time.sleep(0.5)
        finally:
            self.papyrus("ESDeathNative", "SetSavingBlocked", [blocked])


    def open_bed(self, bed):
        """Move to an unoccupied bed and activate it from Papyrus. Background input cannot aim the crosshair."""
        self.wait_loaded()
        self.papyrus("Debug", "SendAnimationEvent", [PLAYER, "IdleForceDefaultState"])
        self.papyrus("ObjectReference", "MoveTo", [bed, 0.0, -120.0, 0.0, False], PLAYER)
        self.until("Bed is occupied", lambda: self.papyrus(
            "ObjectReference", "IsFurnitureInUse", [True], bed) is False, 15)
        self.until("Load fade did not close", lambda: "Fader Menu" not in self.menus().get("openMenus", []), 30)
        position = [self.papyrus("ObjectReference", "GetPosition" + axis, target=bed) for axis in "XYZ"]
        self.papyrus("ObjectReference", "MoveTo", [bed, 0.0, -80.0, 0.0, False], PLAYER)
        self.papyrus("PO3_SKSEFunctions", "MoveToNearestNavmeshLocation", [PLAYER])
        self.until("Bed 3D not loaded", lambda: self.papyrus("ObjectReference", "Is3DLoaded", target=bed), 15)
        current = [self.papyrus("ObjectReference", "GetPosition" + axis, target=PLAYER) for axis in "XYZ"]
        dx, dy, dz = [position[i] - current[i] for i in range(3)]
        self.papyrus("ObjectReference", "SetAngle", [
            math.degrees(math.atan2(100 - dz, math.hypot(dx, dy))), 0.0,
            math.degrees(math.atan2(dx, dy)) % 360], PLAYER)
        self.papyrus("Game", "ForceFirstPerson")

        def opened():
            return "Sleep/Wait Menu" in self.menus().get("openMenus", [])

        self.papyrus("ObjectReference", "Activate", [PLAYER, True], bed)
        try:
            self.until("Bed did not open Sleep/Wait Menu", opened, 8)
        except TimeoutError:
            pass
        else:
            # This activation opened the menu and did not send TESActivateEvent. Close it so the console
            # activation can record the bed and open the menu again. A second activate while it is open closes it.
            self.call("menu", {"action": "close", "name": "Sleep/Wait Menu"}, "close-uncredited-sleep")
            self.until("Uncredited Sleep menu stayed open", lambda: not opened(), 5)
        ref = str(bed["form"]).removeprefix("0x").removeprefix("0X")
        self.console(f"prid {ref}")
        self.console("activate 14")
        self.until("Bed did not open Sleep/Wait Menu", opened, 15)
    # Steps --------------------------------------------------------------------------------
    def run_step(self, step):
        kind, value = next(iter(step.items()))
        if kind == "console":
            self.console(self.text(value))
        elif kind == "bed":
            self.open_bed(self.form(value))
        elif kind == "papyrus":
            returned = self.papyrus(value["script"], value["function"], self.form(value.get("args", [])),
                                    self.form(value["self"]) if "self" in value else None)
            if "as" in value:
                self.names[value["as"]] = returned["formId"]
        elif kind == "place":
            placed = self.papyrus("ObjectReference", "PlaceAtMe", [self.form(value["base"]), 1, True, False],
                                  self.form(value.get("at", "player")))
            self.names[value["as"]] = placed["formId"]
            for command in value.get("then", []):
                self.console(command.replace("{ref}", placed["formId"].removeprefix("0x")))
        elif kind == "moveto":
            form_id = self.hex_id(value)

            def target():
                try:
                    return self.form(value)
                except ValueError:
                    return {"form": "0x" + form_id}

            def distance():
                return self.papyrus("ObjectReference", "GetDistance", [target()], PLAYER)

            def arrived():
                if "Loading Menu" in self.menus().get("openMenus", []):
                    return True
                try:
                    return distance() < 512
                except (RuntimeError, ValueError) as error:
                    text = str(error)
                    if "504" in text or "not found" in text or "does not resolve" in text:
                        return False
                    raise
            # A moveto sent while another load runs (a quest scene's own teleport) can be dropped; send it again.
            for _ in range(3):
                self.wait_loaded()
                self.console(f"player.moveto {form_id}")
                try:
                    self.until("moveto", arrived, 15)
                except TimeoutError:
                    pass  # wait_loaded below still requires the loaded player
                self.wait_loaded()
                try:
                    if distance() < 512:
                        break
                except (RuntimeError, ValueError):
                    pass
            else:
                raise RuntimeError(f"player.moveto {value} left the player {distance():.0f} units away")
        elif kind == "settle":
            self.settle(value)
        elif kind == "until":
            check = value["check"]
            self.until(json.dumps(check), lambda: self.observe(check) == value["equals"], value.get("timeout", 60))
        elif kind == "record":
            self.names[value["as"]] = self.observe(value["check"])
        elif kind == "god":
            # Other console output (an on-load batch) can share the capture; read the toggle's own line.
            def toggle():
                return [line for line in self.console("tgm") if line.startswith("God Mode")][-1:]
            lines = toggle()
            if lines == ["God Mode enabled."] and not value or lines == ["God Mode disabled."] and value:
                lines = toggle()
            self.god = lines == ["God Mode enabled."]
            if self.god != value:
                raise RuntimeError(f"God mode did not switch: {lines!r}")
        elif kind == "tool":
            response = self.call(value["tool"], self.resolve(value["args"]), "step-" + value["tool"])
            if "as" in value:
                self.names[value["as"]] = response
        elif kind == "status":
            status(value)
        else:
            raise ValueError(f"Unknown step {kind}")

    def observe(self, check):
        """Read one declared observation."""
        kind = check["kind"]
        if kind == "controller":
            return self.query(check["function"], self.form(check.get("args", [])))
        if kind == "papyrus":
            return self.papyrus(check["script"], check["function"], self.form(check.get("args", [])),
                                self.form(check["self"]) if "self" in check else None)
        if kind == "cell":
            return self.papyrus("ObjectReference", "GetParentCell", target=PLAYER)
        if kind == "distance":
            return self.papyrus("ObjectReference", "GetDistance", [self.form(check["to"])], PLAYER)
        if kind == "controls":
            # The runner's control baseline, in its order.
            return [self.papyrus("Game", function) for function in (
                "IsMovementControlsEnabled", "IsFightingControlsEnabled", "IsCamSwitchControlsEnabled",
                "IsLookingControlsEnabled", "IsSneakingControlsEnabled", "IsMenuControlsEnabled",
                "IsActivateControlsEnabled", "IsJournalControlsEnabled")]
        if kind == "hostiles":
            # Living actors hostile to the player within the radius.
            position = self.call("inspect", {"kind": "scene"}, "scene")["position"]
            refs = self.call("inspect", {"kind": "refs", "formType": "Actor", "radius": 0, "limit": 1000}, "actors")["refs"]
            return sum(1 for ref in refs if ref["formId"] != "0x00000014" and ref.get("actor", {}).get("alive")
                       and ref["actor"].get("hostileToPlayer")
                       and sum((a - b) ** 2 for a, b in zip(position, ref["position"])) <= check["radius"] ** 2)
        raise ValueError(f"Unknown observation {kind}")

    def verify(self, fixture):
        results = []
        for check in fixture["verify"]:
            try:
                actual = self.observe(check)
                if "equals" in check:
                    expected = self.form(check["equals"]) if isinstance(check["equals"], str) and ":" in check["equals"] else check["equals"]
                    passed = actual == expected or (isinstance(actual, dict) and isinstance(expected, dict)
                                                    and actual.get("formId", "").casefold() == expected.get("form", "").casefold())
                elif "at_most" in check:
                    passed = isinstance(actual, (int, float)) and actual <= check["at_most"]
                else:
                    passed = isinstance(actual, (int, float)) and actual >= check["at_least"]
            except Exception as error:
                actual, passed = f"error: {error}", False
            results.append({"check": check, "actual": actual, "passed": passed})
        return results

    def baseline(self):
        """The saved state a load must reproduce before a row acts on it: the controller's getters, the native
        transformation state, the death quest's stage, KillMove, and the player's gold, ledger, controls and body."""
        def identity(value):
            return value.get("formId") if isinstance(value, dict) else value
        state = {name: identity(self.query(name)) for name in CONTROLLER_STATE}
        state.update({
            "IsPlayerTransformationActive": self.papyrus("ESDeathNative", "IsPlayerTransformationActive"),
            "quest_stage": self.papyrus("Quest", "GetStage", target=CONTROLLER[1]),
            "killmove": self.papyrus("GlobalVariable", "GetValue", target={"form": "KillMove"}),
            "ledger": self.papyrus("GlobalVariable", "GetValueInt", target={"form": "ElderSouls_Death_PlayerGold"}),
            "gold": self.papyrus("ObjectReference", "GetItemCount", [{"form": "0x0000000F"}], PLAYER),
            "controls": self.observe({"kind": "controls"}),
            "race": identity(self.papyrus("Actor", "GetRace", target=PLAYER)),
            "bleeding_out": self.papyrus("Actor", "IsBleedingOut", target=PLAYER),
            "dead": self.papyrus("Actor", "IsDead", target=PLAYER)})
        return state


def runner_fields(session, fields):
    resolved = {}
    for key, value in fields.items():
        if isinstance(value, str) and value.startswith("$"):
            resolved[key] = session.names[value[1:]]
        elif isinstance(value, list):
            resolved[key] = [session.names[item[1:]] if isinstance(item, str) and item.startswith("$") else item for item in value]
        else:
            resolved[key] = value
    return resolved


def ordered(fixtures, selected, roots):
    """Fixtures in dependency order. Every chain must start at a new-game root save, because a save that
    started the death quest under an older plugin never fills its later aliases."""
    by_save = {fixture["save"]: fixture for fixture in fixtures}
    order, seen = [], set()

    def visit(name):
        if name in seen or name not in by_save:
            if name not in by_save and name not in roots:
                raise SystemExit(f"{name} is neither a fixture nor a new-game root ({', '.join(roots)})")
            return
        visit(by_save[name]["from"])
        seen.add(name)
        order.append(by_save[name])

    for name in selected or by_save:
        if name not in by_save:
            raise SystemExit(f"Unknown fixture {name}")
        visit(name)
    return order if not selected else [fixture for fixture in order if fixture["save"] in selected]


def merge_rows(session, definitions, fixture, runner, rows):
    """Give each of the fixture's rows its save, recorded runner fields and resolved row definition."""
    for row in fixture.get("rows", []):
        rows.setdefault(row, {}).update({"save": fixture["save"], **runner, **session.resolve(definitions.get("rows", {}).get(row, {}))})
    for capture in fixture.get("captures", []):
        rows.setdefault("entry-shaders", {}).setdefault("capture_saves", {})[capture] = fixture["save"]


class _Unresolved:
    """Stands in for a session when no game answers: row placeholders stay as written."""
    @staticmethod
    def resolve(value):
        return value


def check_definitions(definitions):
    """Offline: what each runner row would lack once every fixture verified, from the definitions alone."""
    from runtime_tests import NOT_APPLICABLE, ROWS, missing_fixture_fields  # runtime_tests imports this module
    rows = {}
    for fixture in ordered(definitions["fixtures"], [], definitions["new_game_roots"]):
        merge_rows(_Unresolved, definitions, fixture, fixture.get("runner", {}), rows)
    return {row: missing for row in ROWS if row not in NOT_APPLICABLE
            if (missing := missing_fixture_fields(row, rows[row]) if row in rows else ["fixture"])}


def save_stat(path):
    stat = path.stat() if path.is_file() else None
    return [stat.st_size, stat.st_mtime_ns] if stat else None


def install_fingerprint(profile):
    """What every fixture save depends on besides its own steps: the installed Death files and the profile's order."""
    files = sorted(path for path in DEATH_MOD.rglob("*")
                   if path.is_file() and path.suffix.casefold() in {".esp", ".pex", ".dll", ".ini", ".swf"})
    files += [ROOT / "MO2/profiles" / profile / name for name in ("modlist.txt", "plugins.txt", "loadorder.txt")]
    digest = hashlib.sha256()
    for path in files:
        digest.update(path.relative_to(ROOT).as_posix().encode() + hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def fixture_fingerprint(definitions, fixture, report, saves, install):
    """A save stays current while its definition, its source save and the install it was built on are unchanged."""
    source = fixture["from"]
    parent = save_stat(saves / f"{source}.ess") if source in definitions["new_game_roots"] \
        else report.get(source, {}).get("fingerprint")
    return hashlib.sha256(json.dumps([fixture, definitions["messages"], parent, install], sort_keys=True).encode()).hexdigest()


def is_current(entry, fingerprint, save):
    """A verified save built from these inputs and untouched since its verification."""
    return bool(entry.get("passed") and entry.get("fingerprint") == fingerprint and entry.get("save_stat") == save_stat(save)
                and ("baseline" in entry or entry.get("save_during_respawn")))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixtures", nargs="*", help="fixture save names (default: all, in dependency order)")
    parser.add_argument("--verify-only", action="store_true", help="reload and verify existing saves without rebuilding")
    parser.add_argument("--rows-only", action="store_true",
                        help="refresh the runner's row fields from the definitions for fixtures that already verified; loads no save")
    parser.add_argument("--check", action="store_true",
                        help="offline: list what each row would lack after a full build; checks every chain's root; exit 1 if anything")
    parser.add_argument("--profile", default="Dev - Classic")
    parser.add_argument("--port", type=int, default=8921)
    parser.add_argument("--skip", nargs="*", default=[], help="fixtures to leave out; fixtures built on them are refused too")
    args = parser.parse_args()

    definitions = json.loads(DEFINITIONS.read_text(encoding="utf-8"))
    if args.check:
        problems = check_definitions(definitions)
        for row, missing in problems.items():
            print(f"{row}: {', '.join(missing)}")
        raise SystemExit(1 if problems else 0)
    saves = ROOT / "MO2/profiles" / args.profile / "saves"
    out = RUNTIME / "fixture-builds" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    session = Session(definitions, saves, out, args.port)
    report = json.loads(VERIFICATION.read_text(encoding="utf-8")) if VERIFICATION.is_file() else {}
    rows_path = RUNTIME / "fixtures.json"
    rows = json.loads(rows_path.read_text(encoding="utf-8")) if rows_path.is_file() else {}

    failures = 0
    failed = set(args.skip)
    current = []
    install = install_fingerprint(args.profile)
    for fixture in ordered(definitions["fixtures"], args.fixtures, definitions["new_game_roots"]):
        name = fixture["save"]
        if name in args.skip:
            print(json.dumps({"fixture": name, "passed": False, "error": "left out with --skip"}))
            continue
        if args.rows_only:
            previous = report.get(name, {})
            if previous.get("passed"):
                session.names = dict(previous.get("names", {}))
                merge_rows(session, definitions, fixture, previous.get("runner", {}), rows)
                rows_path.write_text(json.dumps(rows, indent=2), encoding="utf-8")
            print(json.dumps({"fixture": name, "rows_refreshed": bool(previous.get("passed"))}))
            continue
        previous = report.get(name, {})
        fingerprint = fixture_fingerprint(definitions, fixture, report, saves, install)
        if not args.fixtures and not args.verify_only and is_current(previous, fingerprint, saves / f"{name}.ess"):
            current.append((fixture, previous))
            print(json.dumps({"fixture": name, "passed": True, "current": True}))
            continue
        entry = {"at": datetime.now(timezone.utc).isoformat(), "from": fixture["from"], "rows": fixture.get("rows", []),
                 "save_during_respawn": fixture.get("save_during_respawn", False),
                 "fingerprint": previous.get("fingerprint") if args.verify_only else fingerprint}
        try:
            if fixture["from"] in failed and not args.verify_only:
                raise RuntimeError(f"Source save {fixture['from']} failed in this run; refusing to build on its older copy")
            session.rules = fixture.get("messages", []) + definitions["messages"]
            session.save_during_respawn = fixture.get("save_during_respawn", False)
            if not args.verify_only:
                session.names.clear()
                status(f"building {name} ({fixture['purpose']}); loading {fixture['from']}, then scripted moves")
                session.load(fixture["from"])
                entry["time_scale"] = [[f"loaded {fixture['from']}", session.time_scale()]]
                session.run_step({"god": False})
                for step in fixture["steps"]:
                    session.run_step(step)
                    entry["time_scale"].append([json.dumps(step)[:120], session.time_scale()])
                status(f"saving {name}; the screen should hold still")
                session.save(name)
                entry["names"] = dict(session.names)
                entry["runner"] = runner_fields(session, fixture.get("runner", {}))
            else:
                session.names = dict(previous.get("names", {}))
                entry["names"], entry["runner"] = previous.get("names", {}), previous.get("runner", {})
            entry["save_stat"] = save_stat(saves / f"{name}.ess")
            status(f"verifying {name}: reloading it and reading state; no input")
            session.load(name)
            session.settle(fixture.get("verify_settle", 4))
            entry["checks"] = session.verify(fixture)
            entry["passed"] = all(check["passed"] for check in entry["checks"])
            if entry["passed"] and not fixture.get("save_during_respawn"):
                entry["baseline"] = session.baseline()
        except Exception as error:
            entry.update(passed=False, error=str(error), game_lost=isinstance(error, (ConnectionError, urllib.error.URLError)))
        failures += not entry["passed"]
        if not entry["passed"]:
            failed.add(name)
        report[name] = entry
        VERIFICATION.parent.mkdir(parents=True, exist_ok=True)
        VERIFICATION.write_text(json.dumps(report, indent=2), encoding="utf-8")
        if entry["passed"]:
            merge_rows(session, definitions, fixture, entry["runner"], rows)
            rows_path.write_text(json.dumps(rows, indent=2), encoding="utf-8")
        print(json.dumps({"fixture": name, "passed": entry["passed"], "error": entry.get("error")}))
        if entry.get("game_lost"):
            raise SystemExit(f"DevBench stopped answering while building {name}; the game is gone, so later fixtures were not tried")
    if current:
        # Row placeholders resolve through Papyrus, which runs only in a loaded game: one load when nothing was built.
        if not session.call("inspect", {"kind": "state"}, "state").get("playerLoaded"):
            session.load(current[0][0]["save"])
        for fixture, previous in current:
            session.names = dict(previous.get("names", {}))
            merge_rows(session, definitions, fixture, previous.get("runner", {}), rows)
        rows_path.write_text(json.dumps(rows, indent=2), encoding="utf-8")
    raise SystemExit(1 if failures else 0)


if __name__ == "__main__":
    main()
