"""Run the Elder Souls UI in-game rows through DevBench and keep an evidence bundle for each failure.

`python runtime_rows.py --batch --who <agent>` runs every row as the agent that holds the game slot. Rows are grouped
by the dev window resolution they need, so the batch launches the game once per resolution and changes the resolution
only while MO2 is closed. Each row runs in its own process (tools/dev/devbench_rows.py), so a crash, a hang or a load
that never begins ends one row and the batch relaunches the game.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "dev"))
import devbench_rows as bench  # noqa: E402
from devbench_rows import ROOT, Row  # noqa: E402

RUNTIME = ROOT / ".scratch/ui/es-ui-fixes/runtime"
PROFILE = "Dev - Classic"
WINDOW = ROOT / "MO2/mods/Elder Souls Dev Window (dev)/SKSE/Plugins/SSEDisplayTweaks.ini"
PREFS = ROOT / f"MO2/profiles/{PROFILE}/SkyrimPrefs.ini"
SAVES = ROOT / f"MO2/profiles/{PROFILE}/saves"
STARTUP_LOG = ROOT / "MO2/overwrite/SKSE/Plugins/ElderSoulsUI-startup-notifications.log"
DEFAULT_RESOLUTION = "1280x720"
NORMAL_SAVE = "ESUIInputSmoke"
BEAST_SAVE = "ES228_Werewolf"
BASE_SAVE = "ES228_Base"
PLAYER = {"form": "0x14"}
HUD = "_root.HUDMovieBaseInstance."
STEALTH = HUD + "StealthMeterInstance"
CAP_MS = 60000
QUIET_MS = 3000
FADE_MS = 400
MENU_HOLD_SECONDS = 60
SPRINT_KEY = 0x38  # Sprint in the list's control map (Left Alt)
ACTIVATE_KEY = 0x12  # Activate in the list's control map (E)
HORSE = "Skyrim.esm:068D6D"  # EncHorseGrey
NAZEEM = "Skyrim.esm:013BBF"  # owner of the stolen horse
UNDERWATER = (14253.0, 114219.0)  # above a clam on the seabed at Z -14479, Tamriel cell (3, 27), Skyrim.esm 0EB5D9
WATER = -14000.0  # Tamriel's default water height, which that cell uses
COAST = (int(UNDERWATER[0] // 4096), int(UNDERWATER[1] // 4096))  # that cell, (3, 27)


def visible(peak: float) -> bool:
    return peak >= 99.5


# Game state helpers. Each takes the row so every call lands in the row's runtime.jsonl.

def load(row: Row, save: str) -> None:
    """Load a named save from the menu or from in game, then wait until the HUD's startup filter has seen the load end.
    A player that an earlier row left on a horse is dismounted first, so every row starts on foot."""
    if row.loaded() and mounted(row):
        row.samples.append({"step": "dismount before load", "trigger": leave_mount(row)})
    requested = time.monotonic()
    row.load_save(save)
    # The player alias starts the HUD's startup phase just after Papyrus thaws, which a load into the player's own cell
    # reaches after load_save returns; until then the metrics describe the previous load.
    row.until("The HUD did not see the load end", lambda: (lambda state: state["elapsed"] <= (time.monotonic() - requested) * 1000
                                                           and not state["loading"])(startup(row)), timeout=30)


def startup(row: Row) -> dict:
    return row.gfx("call", HUD + "GetESUIStartupMetrics")


def startup_done(row: Row) -> dict:
    return row.until("Startup filtering did not end", lambda: (lambda state: state if not state["active"] else None)(startup(row)),
                     timeout=CAP_MS / 1000 + 15, interval=0.25)


def read(row: Row, op: str, path: str | None, **fields) -> dict:
    """A HUD Scaleform response whose failure is evidence, not an error: {"value": ...}, {"results": [...]} or {"error": ...}."""
    request = {"op": op, "menu": "HUD Menu", **({"path": path} if path else {}), **fields}
    try:
        return row.invoke("gfx", request, f"gfx-{op} {path or ''}")
    except RuntimeError as error:
        return {"error": str(error)[:300]}


def message_clips(row: Row) -> list[str]:
    """Paths of the notification clips that may be on screen, newest first.

    The queue names each clip MessagesBlock.Text<n> from the class counter; without the counter, index the shown array."""
    counter = read(row, "get", "_global.Messages.InstanceCounter").get("value")
    if isinstance(counter, (int, float)):
        return [f"{HUD}MessagesBlock.Text{index}" for index in range(int(counter) - 1, max(-1, int(counter) - 5), -1)]
    length = read(row, "get", HUD + "MessagesInstance.ShownMessageArray.length").get("value") or 0
    return [f"{HUD}MessagesInstance.ShownMessageArray.{index}" for index in range(int(length))]


def watch_messages(row: Row, texts: list[str], seconds: float, capture: str | None = None) -> dict:
    """Peak visible alpha of each notification text while it is on screen: MessageText alpha times its TextFieldClip alpha."""
    peaks = {text: 0.0 for text in texts}
    samples = []
    captured = None
    started = time.monotonic()
    while time.monotonic() - started < seconds and not all(visible(peak) for peak in peaks.values()):
        for path in message_clips(row):
            # One clip per batch: a clip removed mid-read fails only its own batch.
            fields = read(row, "batch", None, ops=[{"op": "get", "path": f"{path}.{field}"}
                                                 for field in ("_alpha", "TextFieldClip._alpha", "TextFieldClip.tf1.text")])
            if "error" in fields or fields.get("failedIndex") is not None or len(fields.get("results", [])) != 3:
                continue
            clip, line, text = (result.get("value") for result in fields["results"])
            if text in peaks and isinstance(clip, (int, float)) and isinstance(line, (int, float)):
                alpha = clip * line / 100
                samples.append({"ms": round((time.monotonic() - started) * 1000), "clip": path, "text": text,
                                "messageTextAlpha": clip, "textFieldClipAlpha": line})
                peaks[text] = max(peaks[text], alpha)
                if capture and captured is None and visible(alpha):
                    captured = str(row.capture(capture))
        time.sleep(0.05)
    return {"peaks": peaks, "samples": samples, "capture": captured}


def queue_lengths(row: Row) -> list:
    return [read(row, "get", HUD + "MessagesInstance." + name + ".length").get("value") for name in ("MessageArray", "ShownMessageArray")]


def stealth_state(row: Row, label: str) -> dict:
    """The stealth meter as the engine and our layout see it, plus the GFx facts that tell a dead clip from a hidden one."""
    state = {"step": label,
             "x": read(row, "get", STEALTH + "._x"), "alpha": read(row, "get", STEALTH + "._alpha"),
             "visible": read(row, "get", STEALTH + "._visible"), "frame": read(row, "get", STEALTH + "._currentframe"),
             "shadowingVariable": read(row, "call", HUD + "hasOwnProperty", args=["StealthMeterInstance"]),
             "hudFrame": read(row, "get", HUD + "_currentframe"),
             "native": read(row, "call", HUD + "GetESUINativeMetrics", args=[stealth_row()])}
    row.samples.append(state)
    return state


def stealth_row() -> int:
    rows = json.loads((HERE / "dist/build-audit.json").read_text(encoding="utf-8"))["nativePreset"]["rows"]
    return next(index for index, item in enumerate(rows) if item["path"] == STEALTH)


def live_stealth(row: Row, label: str) -> dict:
    state = stealth_state(row, label)
    row.check(f"stealth meter resolves to a live clip ({label})", isinstance(state["x"].get("value"), (int, float)), True)
    return state


def mounted(row: Row) -> bool:
    return row.papyrus("Actor", "IsOnMount", target=PLAYER) is True


# Rows. Each returns optional result fields; a failed check raises.

def first_load_single_startup(row: Row) -> dict:
    """D7: the first load after launch shows one startup phase and one "initialization complete".

    Run it first in a batch, at the main menu of a fresh launch. Startup state is sampled from the load request until it
    has stayed finished for 10 s with the player alias ready."""
    row.check("the row starts at the main menu of a fresh launch", "Main Menu" in row.menus(), True)
    complete = "Elder Souls initialization complete"
    row.invoke("game", {"action": "load", "name": NORMAL_SAVE}, "load " + NORMAL_SAVE)
    started = time.monotonic()
    trace, phases, previous, clips, settled = [], 0, False, set(), None
    while settled is None or time.monotonic() - settled < 10:
        if time.monotonic() - started > 240:
            raise bench.RowTimeout("Startup did not settle after the first load")
        state = read(row, "call", HUD + "GetESUIStartupMetrics").get("value")
        if isinstance(state, dict):
            if state["active"] and not previous:
                phases += 1
                settled = None
            previous = state["active"]
            trace.append({"ms": round((time.monotonic() - started) * 1000), **state})
            if not state["active"] and state["loggerReady"] and settled is None:
                settled = time.monotonic()
            for path in message_clips(row):
                text = read(row, "get", path + ".TextFieldClip.tf1.text").get("value")
                if text == complete:
                    clips.add(path)
        time.sleep(0.1)
    (row.out / "first-load-trace.json").write_text(json.dumps(trace, indent=2), encoding="utf-8")
    row.check("one startup phase after the first load", phases, 1)
    row.check("one initialization-complete notification", len(clips), 1)
    return {"phases": phases, "completion_clips": sorted(clips)}


def startup_cap(row: Row) -> dict:
    """S5 cap, S3 allow-list visibility, D4 log times, and the completion notice.

    A held probe every second keeps quiet time short, so only the 60 s cap can end startup."""
    # Probing starts the moment the HUD sees the load end; a slower start can let the 3 s quiet period end startup first.
    row.invoke("game", {"action": "load", "name": NORMAL_SAVE}, "load " + NORMAL_SAVE)
    row.until("The load did not begin", lambda: "Loading Menu" in row.menus(), timeout=60, interval=0.1)
    # Ready means the player alias has (re)armed startup after the load: on the first load after launch the HUD's own
    # startup phase can end before Papyrus runs, and the alias then starts a new one.
    row.until("The HUD did not see the load end", lambda: (lambda state: isinstance(state, dict) and state["active"]
              and not state["loading"] and state["loggerReady"])(read(row, "call", HUD + "GetESUIStartupMetrics").get("value")),
              timeout=180, interval=0.05)
    allowed = "Elder Souls - runtime row allowed message"
    trace, peak, index = [], 0.0, 0
    while True:
        tick = time.monotonic()
        state = startup(row)
        trace.append(state)
        if not state["active"]:
            break
        if len(trace) > 90:
            raise bench.RowTimeout("Startup filtering outlived the cap")
        index += 1
        row.papyrus("Debug", "Notification", [f"ESUI cap probe {index}"])
        if index == 2:
            row.papyrus("Debug", "Notification", [allowed])
        if index >= 2 and not visible(peak):
            peak = max(peak, watch_messages(row, [allowed], 0.6, "allowed-during-startup")["peaks"][allowed])
        time.sleep(max(0.0, 1.0 - (time.monotonic() - tick)))
    (row.out / "cap-trace.json").write_text(json.dumps(trace, indent=2), encoding="utf-8")
    row.check("allowed message is fully visible during startup", visible(peak), True)
    active = [state for state in trace if state["active"]]
    row.check("startup was still filtering when the probes began", len(active) > 1, True)
    row.check("held probes kept quiet time below 3 s", max(state["quiet"] for state in active[1:]) < QUIET_MS, True)
    row.check("startup ended at the 60 s cap", CAP_MS <= trace[-1]["elapsed"] < CAP_MS + 2500, True)
    done = watch_messages(row, ["Elder Souls initialization complete"], 5, "initialization-complete")
    row.check("initialization complete is fully visible", visible(done["peaks"]["Elder Souls initialization complete"]), True)
    lines = STARTUP_LOG.read_text(encoding="utf-8").splitlines()
    probes = [match for line in lines if (match := re.fullmatch(r"\[(-?\d+) ms\] ESUI cap probe (\d+)", line))]
    numbers = [int(match[2]) for match in probes]
    # The probe that crossed the cap may or may not have been held.
    row.check("every held probe was logged once with a time", sorted(numbers)[:index - 1] == list(range(1, index)) and len(set(numbers)) == len(numbers), True)
    times = [int(match[1]) for match in probes]
    row.check("logged times increase", times == sorted(times) and times[-1] - times[0] >= 50000, True)
    return {"cap_elapsed_ms": trace[-1]["elapsed"], "log_head": lines[:3]}


def notifications_after_startup(row: Row) -> dict:
    """D3: ordinary notifications are drawn after startup and the queue drains."""
    load(row, NORMAL_SAVE)
    startup_done(row)
    first = "ESUI ordinary notification"
    row.papyrus("Debug", "Notification", [first])
    shown = watch_messages(row, [first], 4, "ordinary-notification")
    row.check("an ordinary notification is fully visible", visible(shown["peaks"][first]), True)
    burst = [f"ESUI burst {index}" for index in range(1, 5)]
    for text in burst:
        row.papyrus("Debug", "Notification", [text])
    queue = watch_messages(row, burst, 15)
    row.check("every notification in a burst becomes fully visible", {text: visible(peak) for text, peak in queue["peaks"].items()},
              {text: True for text in burst})
    row.until("The notification queue did not drain", lambda: queue_lengths(row) == [0, 0], timeout=15)
    (row.out / "notifications.json").write_text(json.dumps({"single": shown, "burst": queue}, indent=2), encoding="utf-8")


def stealth_after_beast_reload(row: Row) -> dict:
    """D5: the stealth meter stays a live clip after menus, a beast-form load and an ordinary reload.

    Every step is recorded before any check, so a failing run still shows where the meter was lost. Sneaking is not
    driven: on 2026-12-04 neither Actor.StartSneaking nor holding the Sneak key through DevBench made the player sneak."""
    load(row, NORMAL_SAVE)
    states = [stealth_state(row, "normal load")]
    for menu in ("InventoryMenu", "TweenMenu"):
        row.invoke("menu", {"action": "open", "name": menu}, "open " + menu)
        row.until(f"{menu} did not open", lambda: menu in row.menus(), timeout=10)
        time.sleep(0.5)
        row.invoke("menu", {"action": "close", "name": menu}, "close " + menu)
        row.until(f"{menu} did not close", lambda: menu not in row.menus(), timeout=10)
        time.sleep(0.5)
        states.append(stealth_state(row, "after " + menu))
    load(row, BEAST_SAVE)
    states.append(stealth_state(row, "beast-form load"))
    load(row, NORMAL_SAVE)
    states.append(stealth_state(row, "ordinary reload after beast form"))
    for state in states:
        row.check(f"stealth meter resolves to a live clip ({state['step']})", isinstance(state["x"].get("value"), (int, float)), True)
    row.capture("after-reload")


def bar_width(maximum: float) -> float:
    return 24 + 640 * min(1, max(0, maximum / 950))


def stamina_bar(row: Row) -> dict:
    """The stamina row as drawn, the maximum the HUD sized it from, the percent the engine last pushed, and health's alpha."""
    results = row.invoke("gfx", {"op": "batch", "menu": "HUD Menu", "ops": [
        {"op": "call", "path": HUD + "GetESUIMetrics", "args": [3]},
        {"op": "call", "path": HUD + "GetESUIMetrics"},
        {"op": "get", "path": HUD + "StaminaMeter.TargetPercent"},
        {"op": "call", "path": HUD + "GetESUIMetrics", "args": [1]}]}, "stamina bar")["results"]
    bar, hud, percent, health = (result.get("value") for result in results)
    return {"ms": round(time.monotonic() * 1000), "alpha": bar["alpha"], "visible": bar["visible"], "width": bar["canonicalWidth"],
            "mounted": hud["mounted"], "maximum": hud["staminaMaximum"], "percent": percent, "health": health["alpha"]}


def stamina_percent(row: Row, actor: dict) -> float:
    return row.papyrus("Actor", "GetActorValuePercentage", ["Stamina"], actor) * 100


def ride(row: Row, owner: dict) -> dict:
    """A fresh horse beside the player, owned by `owner`, with the player on it."""
    horse = bench.reference(row.papyrus("ObjectReference", "PlaceAtMe", [row.resolve(HORSE), 1, False, False], PLAYER))
    row.papyrus("ObjectReference", "SetActorOwner", [owner], horse)
    time.sleep(2)
    row.papyrus("ObjectReference", "Activate", [PLAYER, False], horse)
    row.until("The player did not mount", lambda: mounted(row), timeout=20, interval=0.25)
    return horse


def shows_mount(row: Row, horse: dict, label: str) -> dict:
    """The stamina bar is visible, sized from the mount's maximum, and filled at the mount's percent."""
    maximum = row.papyrus("Actor", "GetActorValueMax", ["Stamina"], horse)
    state = row.until(f"The stamina bar did not settle on the mount ({label})",
                      lambda: (lambda bar: bar if bar["mounted"] and abs(bar["width"] - bar_width(maximum)) < 0.01 else None)(stamina_bar(row)),
                      timeout=5, interval=0.1)
    horse_percent, player_percent = stamina_percent(row, horse), stamina_percent(row, PLAYER)
    row.samples.append({"step": label, "bar": state, "horseMaximum": maximum, "horsePercent": horse_percent, "playerPercent": player_percent})
    row.check(f"stamina and health are fully visible while mounted ({label})",
              state["alpha"] == 100 and state["visible"] is True and state["health"] == 100, True)
    row.check(f"the HUD sizes stamina from the mount's maximum ({label})", abs(state["maximum"] - maximum) < 0.01, True)
    row.check(f"the fill is the mount's stamina percent ({label})", abs(state["percent"] - horse_percent) < 3, True)
    return {"bar": state, "horse_maximum": maximum, "horse_percent": horse_percent, "player_percent": player_percent}


def dismount_triggers(row: Row, horse: dict) -> dict:
    """Ways to get the player off `horse`, in the order to try them."""
    return {"Actor.Dismount": lambda: row.papyrus("Actor", "Dismount", target=PLAYER),
            "activate key": lambda: row.invoke("input", {"action": "tap", "device": "keyboard", "key": ACTIVATE_KEY, "durationMs": 150}, "tap Activate"),
            "horse Activate": lambda: row.papyrus("ObjectReference", "Activate", [PLAYER, False], horse)}


def leave_mount(row: Row) -> str:
    """Dismount the player from the horse it last rode; returns the trigger that worked."""
    horse = bench.reference(row.papyrus("Game", "GetPlayersLastRiddenHorse"))
    for trigger, send in dismount_triggers(row, horse).items():
        send()
        try:
            row.until(f"{trigger} did not dismount the player", lambda: not mounted(row), timeout=4, interval=0.25)
            return trigger
        except bench.RowTimeout:
            pass
    raise RuntimeError("The player is still mounted after every dismount trigger, so the next load would not start on foot")


def dismount_restores_player(row: Row, horse: dict) -> dict:
    """Stamina never fades, its width moves to the player's maximum over 0.4 s, and the fill returns to the player's
    percent. Tries each of dismount_triggers until one works."""
    player_maximum = row.papyrus("Actor", "GetActorValueMax", ["Stamina"], PLAYER)
    samples = [stamina_bar(row)]
    for trigger, send in dismount_triggers(row, horse).items():
        send()
        started = time.monotonic()
        while time.monotonic() - started < 4 and (samples[-1]["mounted"] or abs(samples[-1]["width"] - bar_width(player_maximum)) > 0.01):
            samples.append(stamina_bar(row))
        if not samples[-1]["mounted"]:
            break
    (row.out / "dismount.json").write_text(json.dumps(samples, indent=2), encoding="utf-8")
    final = samples[-1]
    row.check("the player dismounted", mounted(row), False)
    row.check("stamina and health stayed fully visible through the dismount", all(s["alpha"] == 100 and s["health"] == 100 for s in samples), True)
    row.check("the width settled on the player's maximum", abs(final["width"] - bar_width(player_maximum)) < 0.01, True)
    switch = next((index for index, sample in enumerate(samples) if not sample["mounted"]), None)
    moving = [sample for sample in samples[switch:] if abs(sample["width"] - final["width"]) > 0.01] if switch is not None else []
    if abs(samples[0]["width"] - final["width"]) > 1:
        row.check("the width passed through intermediate values", bool(moving), True)
    duration = (moving[-1]["ms"] - samples[switch]["ms"]) if moving else 0
    row.check("the width change took at most about 0.4 s", duration <= FADE_MS + 100, True)
    player_percent = stamina_percent(row, PLAYER)
    row.until("The fill did not return to the player's percent",
              lambda: abs((stamina_bar(row)["percent"] or 0) - player_percent) < 3, timeout=5)
    return {"trigger": trigger, "width_change_ms": duration, "player_maximum": player_maximum}


def horse_stamina(row: Row) -> dict:
    """Riding shows the horse's stamina in our stamina bar; sprinting drains it and the bar follows; dismounting restores
    the player's stamina. The player's own stamina stays full, so a bar that drops shows the horse, not the player."""
    load(row, BASE_SAVE)
    startup_done(row)
    horse = ride(row, {"form": "0x00000007"})
    mounted_state = shows_mount(row, horse, "mounted")
    before = row.papyrus("Actor", "GetActorValue", ["Stamina"], horse)
    keys = ["w", SPRINT_KEY]
    for key in keys:
        row.invoke("input", {"action": "down", "device": "keyboard", "key": key, "maxHoldMs": 8000}, f"hold {key}")
    try:
        time.sleep(6)
    finally:
        for key in keys:
            row.invoke("input", {"action": "up", "device": "keyboard", "key": key}, f"release {key}")
    drained = row.papyrus("Actor", "GetActorValue", ["Stamina"], horse) < before - 10
    if not drained:
        row.papyrus("Actor", "DamageActorValue", ["Stamina", before * 0.6], horse)
    drain = shows_mount(row, horse, "after sprint" if drained else "after damage")
    row.check("the bar shows the drained horse, not the player", drain["player_percent"] - drain["bar"]["percent"] > 10, True)
    row.capture("horse-stamina-drained")
    dismount = dismount_restores_player(row, horse)
    return {"drain": "sprint" if drained else "DamageActorValue (sprint input did not drain the horse)",
            "mounted": mounted_state, "drained": drain, "dismount": dismount}


def horse_stamina_stolen_no_ai(row: Row) -> dict:
    """A stolen horse (owned by Nazeem) feeds the bar the same way, and so does a mount whose AI is disabled."""
    load(row, BASE_SAVE)
    startup_done(row)
    horse = ride(row, row.resolve(NAZEEM))
    stolen = shows_mount(row, horse, "stolen")
    row.papyrus("Actor", "EnableAI", [False], horse)
    try:
        row.papyrus("Actor", "DamageActorValue", ["Stamina", row.papyrus("Actor", "GetActorValue", ["Stamina"], horse) * 0.5], horse)
        no_ai = shows_mount(row, horse, "AI disabled")
        row.check("the bar shows the damaged horse, not the player", no_ai["player_percent"] - no_ai["bar"]["percent"] > 10, True)
    finally:
        row.papyrus("Actor", "EnableAI", [True], horse)
    return {"stolen": stolen, "no_ai": no_ai, "dismount": dismount_restores_player(row, horse)}


def breath(row: Row) -> dict:
    results = row.invoke("gfx", {"op": "batch", "menu": "HUD Menu", "ops": [
        {"op": "call", "path": HUD + "GetESUIMetrics"}, {"op": "call", "path": HUD + "GetESUIMetrics", "args": [5]}]}, "breath")["results"]
    hud, bar = (result.get("value") for result in results)
    return {"ms": round(time.monotonic() * 1000), "shown": hud["breathShown"], "fraction": hud["breathFraction"],
            "alpha": bar["alpha"], "visible": bar["visible"]}


def cell_of(row: Row) -> tuple[int, int]:
    x, y, _ = row.invoke("inspect", {"kind": "scene"}, "scene")["position"]
    return int(x // 4096), int(y // 4096)


def place(row: Row, z: float) -> None:
    row.papyrus("ObjectReference", "SetPosition", [UNDERWATER[0], UNDERWATER[1], z], PLAYER)


def dive(row: Row, seconds: float) -> list[dict]:
    """Hold the player 250 units under the Sea of Ghosts, re-placing them each second so they cannot surface."""
    samples = []
    started = time.monotonic()
    while time.monotonic() - started < seconds:
        place(row, WATER - 250)
        for _ in range(5):
            samples.append(breath(row))
            time.sleep(0.2)
    return samples


def breath_meter(row: Row) -> dict:
    """Submerged, air drains and the breath bar shows it; surfacing hides it over 0.4 s; Waterbreathing keeps air full,
    so the bar stays hidden."""
    load(row, BASE_SAVE)
    startup_done(row)
    pool = row.papyrus("Game", "GetGameSettingFloat", ["fActorSwimBreathBase"]) + 50 * row.papyrus("Game", "GetGameSettingFloat", ["fActorSwimBreathMult"])
    land = breath(row)
    row.check("the breath bar is hidden on land", not land["shown"] and land["alpha"] == 0, True)
    # The seabed reference is not persistent, so GetFormFromFile cannot return it; load its cell, then place the player.
    row.invoke("console", {"command": f"cow tamriel {COAST[0]} {COAST[1]}"}, "cow to the coast cell")
    # cow can load the cell while the main thread is busy, with no loading menu, so arrival is the player's position.
    row.until("The player did not arrive in the coast cell", lambda: row.loaded() and cell_of(row) == COAST, timeout=120, interval=0.5)
    under = dive(row, 6)
    (row.out / "dive.json").write_text(json.dumps(under, indent=2), encoding="utf-8")
    shown = [sample for sample in under if sample["shown"]]
    row.check("the bar shows underwater", bool(shown), True)
    row.check("the bar reached full alpha", max(sample["alpha"] for sample in shown) == 100, True)
    row.check("air drained while submerged", shown[0]["fraction"] - shown[-1]["fraction"] > 2 / pool, True)
    row.capture("breath-underwater")
    place(row, WATER + 40)
    surfacing = [breath(row)]
    started = time.monotonic()
    while time.monotonic() - started < 3 and (surfacing[-1]["alpha"] > 0 or surfacing[-1]["visible"]):
        surfacing.append(breath(row))
    (row.out / "surface.json").write_text(json.dumps(surfacing, indent=2), encoding="utf-8")
    row.check("surfacing hides the bar", not surfacing[-1]["shown"] and surfacing[-1]["alpha"] == 0 and surfacing[-1]["visible"] is False, True)
    row.check("the bar faded through intermediate alpha", any(0 < sample["alpha"] < 100 for sample in surfacing), True)
    row.papyrus("Actor", "ModActorValue", ["WaterBreathing", 1.0], PLAYER)
    try:
        protected = dive(row, 4)
    finally:
        row.papyrus("Actor", "ModActorValue", ["WaterBreathing", -1.0], PLAYER)
    (row.out / "waterbreathing.json").write_text(json.dumps(protected, indent=2), encoding="utf-8")
    row.check("Waterbreathing keeps the bar hidden underwater", all(not s["shown"] and s["alpha"] == 0 for s in protected), True)
    return {"breath_pool_seconds": pool, "first_fraction": shown[0]["fraction"], "last_fraction": shown[-1]["fraction"]}


def composition(resolution: str):
    def run(row: Row) -> dict:
        load(row, NORMAL_SAVE)
        startup_done(row)
        live_stealth(row, "before composition")
        # Right after a fresh launch the first capture can be black while the frame fades in; retry only that case.
        for attempt in range(3):
            process = subprocess.run([sys.executable, str(HERE / "verify_composition.py"), "--resolution", resolution,
                                      "--output", str(row.out / f"composition-{attempt}"), "--label", "composition"],
                                     capture_output=True, text=True, cwd=HERE, timeout=300)
            (row.out / f"composition-{attempt}.log").write_text(process.stdout + process.stderr, encoding="utf-8")
            if "The capture is black" not in process.stderr:
                break
            time.sleep(3)
        row.check(f"verify_composition at {resolution}", process.returncode, 0)
        return {"report": str(row.out / f"composition-{attempt}/composition.json")}
    return run


def main_menu_return(row: Row) -> dict:
    """The main menu does not crash after a return from a loaded game."""
    load(row, NORMAL_SAVE)
    row.papyrus("Game", "QuitToMainMenu")
    row.until("The main menu did not open", lambda: "Main Menu" in row.menus(), timeout=60, interval=0.5)
    # DevBench refuses captures at the main menu, so the hold is checked through the menu list alone.
    held = time.monotonic()
    while time.monotonic() - held < MENU_HOLD_SECONDS:
        if "Main Menu" not in row.menus():
            row.check("the main menu stays open", False, True)
        time.sleep(2)
    row.until("The game stopped answering at the main menu", lambda: "Main Menu" in row.menus(), timeout=5)
    return {"held_seconds": MENU_HOLD_SECONDS}


ROWS = {
    "first-load-single-startup": (DEFAULT_RESOLUTION, first_load_single_startup),
    "startup-cap": (DEFAULT_RESOLUTION, startup_cap),
    "notifications-after-startup": (DEFAULT_RESOLUTION, notifications_after_startup),
    "stealth-after-beast-reload": (DEFAULT_RESOLUTION, stealth_after_beast_reload),
    "horse-stamina": (DEFAULT_RESOLUTION, horse_stamina),
    "horse-stamina-stolen-no-ai": (DEFAULT_RESOLUTION, horse_stamina_stolen_no_ai),
    "breath-meter": (DEFAULT_RESOLUTION, breath_meter),
    "composition@1280x720": (DEFAULT_RESOLUTION, composition(DEFAULT_RESOLUTION)),
    "main-menu-return": (DEFAULT_RESOLUTION, main_menu_return),
    **{f"composition@{size}": (size, composition(size)) for size in ("1920x540", "1680x720", "1280x800")},
}
SAVES_USED = (NORMAL_SAVE, BEAST_SAVE, BASE_SAVE)


def resolution() -> str:
    return re.search(r"^Resolution=(\S+)", WINDOW.read_text(encoding="utf-8"), re.M)[1]


def set_resolution(size: str) -> None:
    """The dev window and the profile's render size; MO2 must be closed because it rewrites the profile INI."""
    width, height = size.split("x")
    for path, edits in ((WINDOW, [(r"^Resolution=.*$", f"Resolution={size}"), (r"^BorderlessUpscale=.*$", "BorderlessUpscale=false")]),
                        (PREFS, [(r"^iSize W =.*$", f"iSize W ={width}"), (r"^iSize H =.*$", f"iSize H ={height}")])):
        text = path.read_bytes().decode("utf-8")
        for pattern, value in edits:
            text, count = re.subn(pattern, value, text, flags=re.M)
            if count != 1:
                raise RuntimeError(f"{path}: {pattern} matched {count} times")
        path.write_bytes(text.encode("utf-8"))


def game_running() -> bool:
    return any(process["Name"].casefold() == "skyrimse.exe" for process in bench.instance_processes(ROOT / "MO2"))


def prepare(item: str, profile: str, who: str) -> None:
    """Put the game at the item's resolution, relaunching only when the resolution changes or the game is gone."""
    wanted = ROWS[item][0]
    if resolution() != wanted:
        bench.close_game()
        set_resolution(wanted)
    if not game_running():
        bench.close_game()  # A crashed game can leave MO2 open, and lane.py refuses to launch beside it.
        bench.launch(profile, who, "Elder Souls UI rows")


def check(items: list[str]) -> list[str]:
    """Offline: what the batch would need and lacks."""
    problems = [f"missing save {name}" for name in SAVES_USED if not (SAVES / f"{name}.ess").is_file()]
    if not (HERE / "dist/build-audit.json").is_file():
        problems.append("no UI build: run build.py --verify first")
    for path in (WINDOW, PREFS):
        if not path.is_file():
            problems.append(f"missing {path}")
    return problems


def run_one(name: str, args) -> dict:
    out = args.out / name.replace("@", "-") / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    return bench.run_row(Row(name, out, args.port, native=True), ROWS[name][1], args.failures)  # Dev - Classic has no capture provider.


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("rows", nargs="*", metavar="row", help=f"one row, or with --batch any of: {', '.join(ROWS)} (default: all)")
    parser.add_argument("--batch", action="store_true", help="launch per resolution, run the rows in order, then close the game")
    parser.add_argument("--from", dest="resume", metavar="ROW", help="batch: start at this row")
    parser.add_argument("--keep-open", action="store_true", help="batch: leave the game running at the end")
    parser.add_argument("--check", action="store_true", help="offline: report missing saves or build output; exit 1 if any")
    parser.add_argument("--out", type=Path, default=RUNTIME / "rows")
    parser.add_argument("--failures", type=Path, default=RUNTIME / "failures")
    parser.add_argument("--batches", type=Path, default=RUNTIME / "batches")
    parser.add_argument("--port", type=int, default=bench.PORT)
    parser.add_argument("--row-timeout", type=float, default=900)
    parser.add_argument("--profile", default=PROFILE)
    parser.add_argument("--who", help="batch: the agent holding the game slot (lane.py claim main --who WHO --wait); "
                                      "launches and relaunches run as WHO")
    args = parser.parse_args()
    unknown = [name for name in args.rows if name not in ROWS]
    if unknown:
        parser.error(f"unknown rows: {', '.join(unknown)}")
    items = args.rows or list(ROWS)
    if args.check:
        problems = check(items)
        print("\n".join(problems) or "ready")
        raise SystemExit(1 if problems else 0)
    if args.batch:
        if not args.who:
            parser.error("--batch launches the game, so it needs --who: the agent that holds the game slot")
        items = sorted(items, key=lambda name: list(dict.fromkeys(size for size, _ in ROWS.values())).index(ROWS[name][0]))
        if args.resume:
            if args.resume not in items:
                parser.error(f"--from {args.resume} is not in the batch")
            items = items[items.index(args.resume):]
        command = lambda item: [sys.executable, str(Path(__file__).resolve()), item, "--out", str(args.out),
                                "--failures", str(args.failures), "--port", str(args.port)]
        folder = args.batches / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        try:
            passed = bench.run_batch(items, command, folder, args.row_timeout, lambda: bench.relaunch(args.profile, args.who),
                                     lambda item: prepare(item, args.profile, args.who))
        finally:
            changed = resolution() != DEFAULT_RESOLUTION
            try:
                if changed or not args.keep_open:
                    bench.close_game()
            finally:
                # Restore the dev window even when closing failed; the window INI is a mod file MO2 does not rewrite.
                if changed:
                    set_resolution(DEFAULT_RESOLUTION)
        raise SystemExit(0 if passed else 1)
    if len(items) != 1 or not args.rows:
        parser.error("give exactly one row, or use --batch")
    result = run_one(items[0], args)
    print(json.dumps({key: result.get(key) for key in ("row", "status", "result", "bundle")}, indent=2))
    raise SystemExit(0 if result["status"] in bench.PASSING else 1)


if __name__ == "__main__":
    main()
