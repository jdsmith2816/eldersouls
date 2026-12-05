"""Offline inventory and resumable, idle-only qasmoke batches. `run` is the only live command."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import sys
import time
import traceback

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/dev"))
import devbench_rows as rows
import lane
import monster_inventory as inventory
import monster_sweep_build as observer
import monster_stage
from tools.reconstruct.paths import skse_log

OUT = ROOT / ".scratch/monster-sweep"
PLAYER = {"form": "0x14"}
SAVE = "ESMonsterSweepClean"
SCRIPT = "ESMonsterSweep"
BONES = re.compile(r"head|hand|foot|tail|spine|leg|wing|jaw|arm|tentacle", re.I)
CONTROLS = ("skyrim.esm:023abe", "skyrim.esm:023ab7", "skyrim.esm:038921", "skyrim.esm:0e4011")


def control_monsters(data, target):
    """Unchanged vanilla records come from the pinned flat master, never the live MO2 profile."""
    path = target / "Game/Data/Skyrim.esm"
    table = {}
    plugin = dict(path=str(path), mod="vanilla control")
    for tag, raw, _, _ in inventory.walk(path.read_bytes()):
        if tag in inventory.TYPES:
            value = inventory.decode_record(raw, plugin, ["Skyrim.esm"])
            table[value["id"]] = value
    prepared = {monster["id"]: monster for monster in data["monsters"]}
    controls = []
    for key in CONTROLS:
        if key in prepared:
            controls.append(prepared[key])
            continue
        value = table[key]
        races = inventory.inherit(key, "race", 1, table)
        roots = inventory.inherit(key, "SPLO", 8, table) + [spell for race in races for spell in table[race].get("SPLO", [])]
        spells = sorted({spell for root in roots for spell in inventory.leaves(root, table)})
        sources = inventory.inherit(key, "id", 0x200, table)
        reached, todo = {}, [*sources, *races, *spells]
        while todo:
            identity = todo.pop()
            if identity in reached or identity not in table:
                continue
            record = table[identity]
            reached[identity] = record
            todo.extend(record["links"])
        controls.append(dict(id=key, name=value["name"], edid=value["edid"], provider_plugin="Skyrim.esm",
            static_failures=[], inventory=inventory.inherit(key, "inventory", 0x100, table),
            death_items=inventory.inherit(key, "INAM", 0x100, table),
            scripts=[dict(record=record["id"], script=script) for record in reached.values() for script in record["scripts"]],
            spells=[dict(id=spell, kind=table[spell]["type"], type=table[spell].get("spell_type")) for spell in spells]))
    return controls


def control_signature(out):
    return dict(driver=sha(Path(__file__)), observer=sha(out / "observer/build.json"),
                stage=sha(Path(monster_stage.__file__)), judge=sha(Path(__file__).with_name("monster_judge.py")))


def require_controls(out):
    path = out / "control-progress.json"
    state = load(path) if path.is_file() else {}
    if state.get("signature") != control_signature(out) or state.get("pending") or state.get("inflight"):
        raise RuntimeError("Run --control with this driver and observer before admitting added-creature verdicts")
    results = state.get("results", {})
    if set(results) != set(CONTROLS) or any(result["status"] != "pass" for result in results.values()):
        raise RuntimeError("A vanilla control failed; fix the observation method before testing added creatures")
    output = Path(next(iter(results.values()))["evidence"])
    judge = load(output / "judge.json") if (output / "judge.json").is_file() else {}
    if judge.get("status") != "pass" or not judge.get("calibrated"):
        raise RuntimeError("Vanilla frames require a calibrated passing judge.json before added creatures")


def render_report(data, out, state):
    inventory.render(data, out, state)
    results = state.get("results", {})
    control = load(out / "control-progress.json") if (out / "control-progress.json").is_file() else {}
    summary = [
        "## Runtime summary", "",
        "The first four-creature run is superseded. Its missing subjects, static off-screen bones and load-time errors cannot certify a creature.",
        "The rejected premise was that an unframed actor still provides reliable visual and animation evidence. Every old capture showed the room without its subject.",
        f"Added bases with current observations: {len(results)}. Remaining: {len(data['monsters']) - len(results)}.",
        f"Vanilla mechanical verdicts: {json.dumps({key: value['status'] for key, value in control.get('results', {}).items()}, sort_keys=True)}.",
        "A passing mechanical result requires the row's judge.json for its separate visual verdict. Low-confidence visual answers require review.",
        "Crashes and their isolation state appear below. No crash culprit is inferred from a non-crashing batch.", "",
    ]
    if state.get("stopped"):
        summary += [state["stopped"], ""]
    report = out / "report.md"
    text = report.read_text(encoding="utf-8")
    report.write_text(text.replace("# Monster sweep\n", "# Monster sweep\n\n" + "\n".join(summary), 1), encoding="utf-8")


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def milestone(out, phase, **details):
    item = dict(at=datetime.now(timezone.utc).isoformat(), phase=phase, driver_pid=os.getpid(), **details)
    out.mkdir(parents=True, exist_ok=True)
    with (out / "runtime-milestones.jsonl").open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(item) + "\n")
    print(json.dumps(item), flush=True)


def fresh_progress(data, batch_size):
    keys = [row["id"] for row in data["monsters"]]
    return dict(schema=1, fingerprint=data["fingerprint"], batch_size=batch_size,
                pending=[dict(members=keys[start:start + batch_size], parent=None, node=None) for start in range(0, len(keys), batch_size)],
                results={}, inflight=None, bisection=[], attempts=0)


def finish_attempt(state, task, status, evidence):
    """Only a confirmed process crash subdivides a batch. Both halves remain in the queue."""
    if status == "incomplete":
        state["pending"].insert(0, task)
        state["inflight"] = None
        return
    if status == "crash":
        node = task["node"] or f"crash-{state['attempts']}"
        item = dict(node=node, parent=task["parent"], members=task["members"], status="isolated-crash" if len(task["members"]) == 1 else "split", evidence=evidence)
        state["bisection"] = [entry for entry in state["bisection"] if entry["node"] != node] + [item]
        if len(task["members"]) > 1:
            half = len(task["members"]) // 2
            children = [dict(members=members, parent=node, node=node + suffix)
                        for members, suffix in ((task["members"][:half], "-a"), (task["members"][half:], "-b"))]
            item["children"] = [child["node"] for child in children]
            state["pending"][:0] = children
        else:
            state["results"][task["members"][0]] = dict(status="fail", failures=["Isolated process crash"], evidence=evidence)
    elif task["node"]:
        state["bisection"].append(dict(node=task["node"], parent=task["parent"], members=task["members"], status="no-crash", evidence=evidence))
    for item in state["bisection"]:
        children = [entry for entry in state["bisection"] if entry["node"] in item.get("children", [])]
        if len(children) == 2 and all(child["status"] == "no-crash" for child in children):
            item["status"] = "interaction-or-not-reproduced"
    state["inflight"] = None


def interrupted(state, recorded):
    current = state["inflight"]
    if not current:
        return
    if recorded.get("status") == "crash":
        finish_attempt(state, current["task"], "crash", recorded["evidence"])
    else:
        state["pending"].insert(0, current["task"])
        state["inflight"] = None


def crash_files(logs, since):
    folder = logs / "SKSE"
    return sorted(path for path in folder.glob("crash-*.log") if path.stat().st_mtime >= since) if folder.is_dir() else []


def papyrus_errors(lines, monster, reference):
    """Count error headers once, using the complete stack for attribution rather than a loose script-name match."""
    blocks, current = [], []
    header = re.compile(r"^\[[^]]+\]")
    for line in lines:
        if header.match(line):
            if current:
                blocks.append(current)
            current = [line]
        elif current:
            current.append(line)
    if current:
        blocks.append(current)
    ref = reference.lower().removeprefix("0x").lstrip("0") or "0"
    base = monster["id"].rsplit(":", 1)[1].lstrip("0") or "0"
    names = {binding["script"]["name"].casefold() for binding in monster["scripts"]}
    attributed, unassigned, external = [], [], []
    for block in blocks:
        if not re.search(r"\berror\b", block[0], re.I):
            continue
        text = "\n".join(block)
        ids = [match.lstrip("0").casefold() or "0" for match in re.findall(r"\b[0-9A-Fa-f]{8}\b", text)]
        script_match = any(re.search(r"\b" + re.escape(name) + r"\b", text, re.I) for name in names)
        if script_match and (ref in ids or any(value.endswith(base) for value in ids)):
            attributed.append(text)
        elif ref in ids:
            external.append(text)
        else:
            unassigned.append(text)
    return dict(count=len(attributed), attributed=attributed, external_actor_errors=external, unattributed=unassigned)


def pose_changed(before, after, tolerance=0.002):
    return any(abs(a - b) > tolerance for first, second in zip(before, after) for a, b in zip(first, second))


class SweepRow(rows.Row):
    def __init__(self, output, target, port):
        self.target = target
        self.logs = rows.game_logs(None)
        super().__init__("monster-sweep", output, port=port, native=True,
                         logs=((self.logs / "Logs/Script/Papyrus.0.log", True),))
        self.controller = None
        self.spawned = []

    def game_running(self):
        return any(process["Name"].casefold() == "skyrimse.exe" for process in rows.instance_processes(self.target))

    def vm(self, script, function, target=None, *args):
        return self.papyrus(script, function, args, target)

    def control(self, function, *args):
        return self.vm(SCRIPT, function, self.controller, *args)

    def console(self, command):
        return self.invoke("console", dict(command=command, capture=True), command).get("lines", [])

    def scene(self):
        return self.invoke("inspect", dict(kind="scene"), "scene")

    def ref(self, reference):
        result = self.invoke("inspect", dict(kind="refs", formId=reference["form"]), "reference " + reference["form"])
        refs = result.get("refs", [result])
        return refs[0] if refs else {}

    def refs(self):
        result = self.invoke("inspect", dict(kind="refs", radius=0, limit=20000), "loaded references")
        if result.get("truncated"):
            raise RuntimeError("Loaded-reference enumeration truncated; cleanup cannot be proved")
        return result.get("refs", [])

    def items(self, reference):
        result = self.invoke("inspect", dict(kind="inventory", formId=reference["form"], limit=20000), "inventory")
        if result.get("truncated") or result.get("count", 0) > len(result.get("items", [])):
            raise RuntimeError("Inventory enumeration truncated")
        return result.get("items", [])

    def ready(self):
        return self.loaded() and (self.scene().get("cell") or {}).get("editorId", "").casefold() == "qasmoke"

    def god_mode(self):
        for _ in range(2):
            text = " ".join(self.console("tgm")).casefold()
            if re.search(r"god mode\W+(on|enabled)", text):
                return
            if not re.search(r"god mode\W+(off|disabled)", text):
                raise RuntimeError("God-mode state was not reported: " + text)
        raise RuntimeError("God mode is not enabled")

    def observer_ready(self):
        self.controller = self.resolve(observer.NAME + ":000800")
        if not self.vm("Quest", "IsRunning", self.controller):
            self.check("event-observer quest starts", self.vm("Quest", "Start", self.controller), True)
        self.control("BeginBatch")

    def pose(self, slot, bones, world=False):
        samples = [self.control("Pose", slot, bone, world) for bone in bones]
        if any(not isinstance(sample, list) or len(sample) != 12 or not all(isinstance(value, (float, int)) and math.isfinite(value) for value in sample) for sample in samples):
            raise RuntimeError("NetImmerse did not return complete bone transforms")
        self.samples.append(dict(kind="bone-pose", slot=slot, bones=bones, world=world, values=samples))
        return samples

    def skeleton(self, ref, slot):
        result = self.invoke("inspect", dict(kind="nodes", formId=ref["form"], limit=50000), "skeleton nodes")
        if result.get("truncated"):
            raise RuntimeError("Skeleton enumeration truncated")
        nodes = result.get("nodes", [])
        names = list(dict.fromkeys(node["name"] for node in nodes if node.get("type") == "NiNode" and node.get("name")
            and BONES.search(node["name"]) and not re.search(r"magic|proxy|box|attach", node["name"], re.I)))
        if len(names) < 2:
            raise RuntimeError("No two named skeleton bones were found")
        bones = [names[index] for index in sorted({round(i * (len(names) - 1) / min(11, len(names) - 1)) for i in range(min(12, len(names)))})]
        self.pose(slot, bones)
        return bones

    def frame_actor(self, ref):
        return self.staging.view()

    def stage_actor(self, ref, minimum_distance=0):
        return self.staging.place(ref, actor=True, minimum_distance=minimum_distance)

    def capture_actor(self, monster, ref, check):
        actor = bool(self.ref(ref).get("actor"))
        with self.staging.visual(ref, actor=actor) as camera:
            with self.staging.hidden_hud():
                path = self.staging.capture(self.capture, monster["edid"] + "-" + check)
        manifest = self.out / "frames.json"
        frames = load(manifest) if manifest.is_file() else []
        frames.append(dict(creature=monster["id"], name=monster["name"], check=check, reference=ref,
                           frame=str(path), camera=camera))
        inventory.save(manifest, frames)
        return str(path)

    def batch_reset(self, fixture, before_refs):
        self.load_save(fixture["save"], self.target, timeout=180)
        self.until("clean qasmoke save", self.ready, timeout=60)
        after = {item["formId"].casefold() for item in self.refs()}
        baseline = set(fixture["references"])
        survivors = sorted((set(before_refs) - baseline) & after)
        new_refs = sorted(after - baseline)
        self.check("spawned actors, summons and dropped references removed by reload", survivors, [])
        self.check("no batch-created references survive", new_refs, [])
        self.check("player inventory reset", inventory_counts(self.items(PLAYER)), fixture["inventory"])
        self.spawned.clear()

    def fallback_delete(self):
        errors = []
        for ref in self.spawned:
            try:
                self.vm("ObjectReference", "Disable", ref, False)
                self.vm("ObjectReference", "Delete", ref)
            except Exception as exc:
                errors.append(str(exc))
        return errors


def inventory_counts(items):
    return {item["formId"].casefold(): item["count"] for item in items if item["count"] > 0}


def make_fixture(row, data, args):
    path = args.out / "fixture.json"
    expected = dict(inventory=data["fingerprint"], observer=sha(args.out / "observer/build.json"), lane=args.lane, base_save=args.base_save)
    if path.is_file():
        fixture = load(path)
        if fixture["inputs"] == expected:
            return fixture
        raise RuntimeError("Clean save inputs changed. Use a separate --out or --reset-fixture after finishing this sweep.")
    row.load_save(args.base_save, row.target, timeout=180)
    row.console("coc qasmoke")
    row.until("qasmoke loaded", row.ready, timeout=180)
    stage = monster_stage.Stage.from_fixture(row, monster_stage.CAGE)
    stage.view()
    row.observer_ready()
    row.check("clean fixture has no actors", [item["formId"] for item in row.refs() if item.get("formType") == "Actor" and item["formId"].casefold() not in {"0x00000014", "00000014"}], [])
    if not row.cursors[0].path.is_file():
        raise RuntimeError("Papyrus logging is not enabled; error deltas cannot be measured")
    name = SAVE + "_" + hashlib.sha256((str(args.out) + json.dumps(expected, sort_keys=True)).encode()).hexdigest()[:12]
    before = time.time()
    blocked = row.vm("ESDeathNative", "IsSavingBlocked")
    row.vm("ESDeathNative", "SetSavingBlocked", None, False)
    try:
        row.invoke("game", dict(action="save", name=name), "save clean qasmoke")
        row.until("clean save written", lambda: any(item["name"] == name and item.get("mtimeUnix", 0) >= before - 1
            for item in row.invoke("game", dict(action="list", filter=name), "find clean save").get("saves", [])), timeout=60)
    finally:
        row.vm("ESDeathNative", "SetSavingBlocked", None, blocked)
    fixture = dict(save=name, inputs=expected, position=row.ref(PLAYER)["position"],
                   rotation=monster_stage.CAGE["rotation"], marker=monster_stage.CAGE["marker"],
                   references=sorted(item["formId"].casefold() for item in row.refs()), inventory=inventory_counts(row.items(PLAYER)))
    inventory.save(path, fixture)
    return fixture


def check_monster(row, monster, ref, slot, args):
    result = dict(status="fail", failures=list(monster["static_failures"]), checks={}, reference=ref["form"], evidence=str(row.out))
    checks = result["checks"]
    row.poll_logs()
    start = len(row.cursors[0].lines)

    def check(name, action):
        try:
            checks[name] = dict(status="pass", evidence=action())
        except rows.GameLost:
            raise
        except Exception as exc:
            checks[name] = dict(status="fail", reason=str(exc))
            result["failures"].append(name + ": " + str(exc))

    bones = []

    def loaded():
        row.until("actor 3D loaded", lambda: row.ref(ref).get("actor", {}).get("loaded3D") is True, timeout=args.load_timeout)
        bones[:] = row.skeleton(ref, slot)
        return dict(bones=list(bones), ref=row.ref(ref))

    check("3D and skeleton", loaded)
    result["placement"] = row.stage_actor(ref)
    check("steady living frame", lambda: row.capture_actor(monster, ref, "alive"))
    row.vm("Actor", "EnableAI", ref, True)
    row.vm("Actor", "SetActorValue", ref, "Aggression", 3.0)
    row.vm("Actor", "SetActorValue", ref, "Confidence", 4.0)
    row.vm("Actor", "StartCombat", ref, PLAYER)
    row.vm("Actor", "DrawWeapon", ref)
    row.vm("Actor", "EvaluatePackage", ref)

    def animation():
        if not bones:
            raise RuntimeError("No skeleton was loaded")
        before = row.pose(slot, bones)
        samples = [dict(at=time.monotonic(), values=before)]
        def changed():
            row.frame_actor(ref)
            current = row.pose(slot, bones)
            samples.append(dict(at=time.monotonic(), values=current, actor=row.ref(ref).get("actor", {})))
            return len(samples) >= 3 and pose_changed(before, current)
        row.until("no changing articulated bone transforms during combat", changed, timeout=args.combat_timeout, interval=0.3)
        return dict(bones=list(bones), samples=samples)

    check("active animation graph and changing bone transforms", animation)

    def hits():
        try:
            row.until("no hit event from this actor against the god-mode player", lambda: row.control("GetHits", slot) > 0, timeout=args.combat_timeout, interval=0.3)
        finally:
            checks["engagement observations"] = dict(hit_events=row.control("GetHits", slot),
                actor=row.ref(ref), player=row.ref(PLAYER))
        return dict(**checks["engagement observations"], frame=row.capture_actor(monster, ref, "combat"))

    check("attack hit events", hits)
    checks["spells"] = []
    for entry in monster["spells"]:
        if entry["type"] not in (0, 2, 3, 11) and entry.get("kind") != "SHOU":
            checks["spells"].append(dict(spell=entry["id"], status="not-applicable", reason="Passive ability, disease, poison or other non-cast spell type", type=entry["type"]))
            continue
        spell = row.resolve(entry["id"])

        def cast():
            row.vm("Actor", "EnableAI", ref, False)
            row.vm("ObjectReference", "InterruptCast", ref)
            row.vm("Actor", "StopCombat", ref)
            row.stage_actor(ref, minimum_distance=350)
            row.control("WatchSpell", slot, spell)
            row.vm("Actor", "RestoreActorValue", ref, "Magicka", 100000.0)
            if entry.get("kind") == "SHOU":
                row.vm("Actor", "EquipShout", ref, spell)
            else:
                row.vm("Actor", "EquipSpell", ref, spell, 2 if entry["type"] in (2, 3, 11) else 1)
            row.vm("Actor", "EnableAI", ref, True)
            row.vm("Actor", "DrawWeapon", ref)
            row.vm("Actor", "StartCombat", ref, PLAYER)
            row.until("no OnSpellCast event for " + entry["id"], lambda: row.control("GetCasts", slot) > 0, timeout=args.combat_timeout, interval=0.3)
            return dict(spell=entry["id"], cast_events=row.control("GetCasts", slot))

        try:
            checks["spells"].append(dict(status="pass", **cast()))
        except rows.GameLost:
            raise
        except Exception as exc:
            checks["spells"].append(dict(spell=entry["id"], status="fail", reason=str(exc)))
            result["failures"].append("spell " + entry["id"] + ": " + str(exc))

    def death():
        row.vm("Actor", "SetDontMove", ref, True)
        row.vm("Actor", "EnableAI", ref, True)
        row.stage_actor(ref)
        alive_pose = row.pose(slot, bones, world=True) if bones else None
        base = rows.reference(row.vm("Actor", "GetActorBase", ref))
        essential = row.vm("ActorBase", "IsEssential", base)
        try:
            if essential:
                row.vm("ActorBase", "SetEssential", base, False)
            row.vm("Actor", "Kill", ref, PLAYER)
            row.until("actor did not die", lambda: row.vm("Actor", "IsDead", ref) is True, timeout=15)
        finally:
            if essential:
                row.vm("ActorBase", "SetEssential", base, True)
        if not bones:
            raise RuntimeError("No skeleton to observe ragdoll settling")
        previous, stable_since, moved = None, None, False
        knock_states = []

        def settled():
            nonlocal previous, stable_since, moved
            if row.ref(ref).get("actor", {}).get("loaded3D") is not True:
                raise RuntimeError("Corpse 3D unloaded")
            now = row.pose(slot, bones, world=True)
            moved = moved or pose_changed(alive_pose, now, tolerance=0.05)
            knock = row.vm("PO3_SKSEFunctions", "GetActorKnockState", None, ref)
            if not isinstance(knock, int) or isinstance(knock, bool) or not 0 <= knock <= 8:
                raise RuntimeError("No valid actor knock-state observation")
            knock_states.append(knock)
            unchanged = previous is not None and not pose_changed(previous, now, tolerance=0.05)
            stable_since = stable_since if unchanged and stable_since is not None else time.monotonic()
            previous = now
            return moved and time.monotonic() - stable_since >= 1.0

        row.until("ragdoll did not settle", settled, timeout=args.death_timeout, interval=0.25)
        return dict(dead=True, loaded3D=True, moved_from_alive_pose=moved, settled_seconds=1.0, knock_states=knock_states)

    check("corpse and settled ragdoll", death)
    check("corpse frame", lambda: row.capture_actor(monster, ref, "corpse"))

    def loot():
        if not row.vm("Actor", "IsDead", ref):
            raise RuntimeError("Loot check requires a dead actor")
        row.check("engine corpse activation accepted", row.vm("ObjectReference", "Activate", ref, PLAYER, True), True)
        row.until("corpse loot menu did not open", lambda: "ContainerMenu" in row.menus(), timeout=10)
        try:
            items = [item for item in row.items(ref) if item["count"] > 0]
        finally:
            row.invoke("menu", dict(action="close", name="ContainerMenu"), "close corpse loot menu")
            row.until("corpse loot menu did not close", lambda: "ContainerMenu" not in row.menus(), timeout=10)
        declared = monster["inventory"] or monster["death_items"]
        if not items:
            if declared:
                raise RuntimeError("Declared inventory/death item produced no loot")
            return dict(status="not-applicable", reason="No declared loot and no runtime inventory", inventory=[])
        picked, excluded = [], []
        for item in items:
            form = rows.reference(item["formId"])
            if item.get("formType") == "LVLI":
                excluded.append(dict(item=item, reason="Runtime leveled-list bookkeeping, not a transferable item"))
                continue
            if item.get("formType") in ("ARMO", "WEAP", "AMMO") and row.vm("PO3_SKSEFunctions", "IsRecordFlagSet", None, form, 4):
                excluded.append(dict(item=item, reason="NonPlayable equipment is not corpse loot"))
                continue
            before = row.vm("ObjectReference", "GetItemCount", PLAYER, form)
            corpse_before = row.vm("ObjectReference", "GetItemCount", ref, form)
            dropped = rows.reference(row.vm("ObjectReference", "DropObject", ref, form, 1))
            row.spawned.append(dropped)
            row.until("dropped loot has no loaded 3D", lambda: row.vm("ObjectReference", "Is3DLoaded", dropped) is True, timeout=args.load_timeout)
            frame = row.capture_actor(monster, dropped, "dropped-item")
            activated = row.vm("ObjectReference", "Activate", dropped, PLAYER, True)
            row.check("engine default loot activation accepted", activated, True)
            row.until("loot pickup failed", lambda: row.vm("ObjectReference", "GetItemCount", PLAYER, form) == before + 1, timeout=10)
            row.check("corpse loses the picked item", row.vm("ObjectReference", "GetItemCount", ref, form), corpse_before - 1)
            picked.append(dict(item=item, dropped=dropped, frame=frame, default_processing_only=True,
                               player_before=before, player_after=before + 1))
        return dict(inventory=items, pickups=picked, excluded=excluded)

    check("loot resolution and pickup", loot)
    row.poll_logs()
    errors = papyrus_errors(row.cursors[0].lines[start:], monster, ref["form"])
    checks["Papyrus error delta"] = errors
    if errors["count"]:
        result["failures"].append(f"{errors['count']} Papyrus errors attributed to this actor")
    row.vm("Actor", "EnableAI", ref, False)
    result["status"] = "fail" if result["failures"] else "pass"
    return result


def run_attempt(row, task, data, fixture, args, state):
    row.load_save(fixture["save"], row.target, timeout=180)
    row.until("clean qasmoke loaded", row.ready, timeout=60)
    row.god_mode()
    row.observer_ready()
    time.sleep(3.0)
    row.staging = monster_stage.Stage.from_fixture(row, fixture)
    marker = row.staging.marker
    gate = row.resolve("Dragonborn.esm:02A1C2")
    row.vm("ObjectReference", "SetOpen", gate, True)
    row.until("cage gate did not open for combat", lambda: row.vm("ObjectReference", "GetOpenState", gate) == 1, timeout=10)
    row.poll_logs()
    batch_start = len(row.cursors[0].lines)
    table = {monster["id"]: monster for monster in data["monsters"]}
    actors = []
    results = {}
    lost = False
    try:
        for slot, key in enumerate(task["members"]):
            try:
                base = row.resolve(key)
                ref = rows.reference(row.vm("ObjectReference", "PlaceAtMe", marker, base, 1, False, False))
                row.spawned.append(ref)
                state["inflight"].setdefault("spawned", []).append(dict(monster=key, ref=ref))
                inventory.save(args.progress_path, state)
                row.control("Bind", slot, ref)
                row.check("observer alias attached to actor", row.control("Bound", slot, ref), True)
                row.vm("Actor", "SetDontMove", ref, True)
                actors.append((slot, key, ref))
            except rows.GameLost:
                raise
            except Exception as exc:
                results[key] = dict(status="fail", failures=["Spawn/binding failed: " + str(exc)], evidence=str(row.out), checks={})
                inventory.save(row.out / (str(slot) + "-monster.json"), results[key])
                continue
            try:
                if getattr(args, "frame_probe", False):
                    result = dict(status="pass", failures=[], purpose="Frame geometry only; mechanics not tested",
                        reference=ref["form"], evidence=str(row.out),
                        checks={"frame": dict(status="pass", evidence=row.capture_actor(table[key], ref, "alive"))})
                else:
                    result = check_monster(row, table[key], ref, slot, args)
            except rows.GameLost:
                raise
            except Exception as exc:
                result = dict(status="fail", failures=["Actor check failed: " + str(exc)], reference=ref["form"], evidence=str(row.out), checks={})
            results[key] = result
            inventory.save(row.out / (str(slot) + "-monster.json"), result)
            row.vm("ObjectReference", "Disable", ref, False)
        row.poll_logs()
        for slot, key, ref in actors:
            errors = papyrus_errors(row.cursors[0].lines[batch_start:], table[key], ref["form"])
            results[key]["checks"]["Papyrus error delta"] = errors
            results[key]["failures"] = [reason for reason in results[key]["failures"] if not re.fullmatch(r"\d+ Papyrus errors attributed to this actor", reason)]
            if errors["count"]:
                results[key]["failures"].append(f"{errors['count']} Papyrus errors attributed to this actor")
            results[key]["status"] = "fail" if results[key]["failures"] else "pass"
            inventory.save(row.out / (str(slot) + "-monster.json"), results[key])
        return results
    except rows.GameLost:
        lost = True
        raise
    finally:
        if not lost and row.game_running():
            before_refs = [item["formId"].casefold() for item in row.refs()]
            row.invoke("camera", dict(action="freecam", on=False), "freecam off before reload")
            try:
                row.batch_reset(fixture, before_refs)
            except rows.GameLost:
                raise
            except Exception as exc:
                fallback = row.fallback_delete()
                inventory.save(row.out / "cleanup-failure.json", dict(reload_error=str(exc), delete_fallback_errors=fallback))
                raise RuntimeError("Clean-save reload failed; Delete fallback attempted. Stop this session: " + str(exc)) from exc


def require_crash_logger(target, since, out):
    path = skse_log(target / "Game", since)
    if path is None:
        raise RuntimeError("This launch has no fresh SKSE log owned by the flat game")
    lines = [line for line in path.read_text(encoding="utf-8", errors="replace").splitlines()
             if re.search(r"plugin .*crashlogger\S*\.dll.*loaded correctly", line, re.I)]
    if not lines:
        raise RuntimeError("The flat game's SKSE session did not report Crash Logger loaded correctly")
    inventory.save(out / "crash-logger-session.json", dict(log=str(path), game=str(target / "Game"),
        lines=lines, launch_started=since))


def install_observer(target, out):
    """Only replace copied profile lists and this runner's own files in a closed flat lane."""
    if not lane.flat.is_flat(target):
        raise RuntimeError("Monster sweep requires an existing flat lane")
    if lane.instance_processes(target):
        raise RuntimeError("Cannot install observer while the lane is running")
    marker = out / "deployment.json"
    if marker.is_file():
        restore_observer(target, out)
    rows_ = []
    for source in sorted((out / "observer/Data").rglob("*")):
        if not source.is_file():
            continue
        destination = target / "Game/Data" / source.relative_to(out / "observer/Data")
        if destination.exists():
            raise RuntimeError("Refuse to overwrite unowned observer path: " + str(destination))
        rows_.append(dict(destination=str(destination), source=str(source), before=None, after=sha(source)))
    backups = out / "deployment-backup"
    backups.mkdir(exist_ok=True)
    for name in ("plugins.txt", "loadorder.txt"):
        path = target / "Profile" / name
        if path.stat().st_nlink != 1:
            raise RuntimeError("Refuse to edit a hardlinked plugin list: " + str(path))
        backup = backups / name
        shutil.copyfile(path, backup)
        original = path.read_text(encoding="utf-8-sig")
        if observer.NAME.casefold() in original.casefold():
            raise RuntimeError("Observer already exists in an unowned plugin list")
        text = original.rstrip() + "\n" + ("*" if name == "plugins.txt" else "") + observer.NAME + "\n"
        temporary = out / (name + ".installed")
        temporary.write_text(text, encoding="utf-8")
        rows_.append(dict(destination=str(path), source=str(temporary), before=str(backup), before_sha=sha(backup), after=sha(temporary)))
    inventory.save(marker, dict(target=str(target), files=rows_))
    for item in rows_:
        destination = Path(item["destination"])
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(item["source"], destination)


def restore_observer(target, out):
    marker = out / "deployment.json"
    if not marker.is_file():
        return
    deployment = load(marker)
    if Path(deployment["target"]).resolve() != target.resolve():
        raise RuntimeError("Observer deployment belongs to another lane")
    if lane.instance_processes(target):
        raise RuntimeError("Cannot remove observer from a running lane")
    for item in deployment["files"]:
        path = Path(item["destination"])
        if not path.exists():
            if item["before"]:
                raise RuntimeError("Plugin list disappeared while observer was installed: " + str(path))
            continue
        current = sha(path)
        if current == item.get("before_sha"):
            continue
        if current != item["after"]:
            raise RuntimeError("Flat file changed outside the sweep; preserved: " + str(path))
        if item["before"]:
            shutil.copyfile(item["before"], path)
        else:
            path.unlink()
    marker.unlink()


def validate_inputs(data, args, target):
    build = load(args.out / "observer/build.json")
    for rel, expected in build["hashes"].items():
        path = observer.SOURCES / rel if not rel.startswith("Data/") else args.out / "observer" / rel
        if sha(path) != expected:
            raise RuntimeError("Observer build is stale: " + str(path))
    smoke = load(args.smoke_plan) if getattr(args, "smoke_plan", None) else load(args.out / "smoke-plan.json") if (args.out / "smoke-plan.json").is_file() else None
    release_hashes = smoke.get("release_hashes", {}) if smoke else {}
    selected = [monster for monster in data["monsters"] if smoke and monster["id"] in smoke["members"]]
    pinned = {name for monster in selected for name in (monster["id"].split(":")[0], monster["provider_plugin"].casefold())}
    verified = []
    for plugin in data["plugins"]:
        name = Path(plugin["path"]).name
        path = target / "Game/Data" / name
        expected = release_hashes.get(name.casefold(), plugin["sha256"])
        actual = sha(path) if path.is_file() else None
        verified.append(dict(plugin=name, inventory_sha256=plugin["sha256"], release_sha256=expected, flat_sha256=actual))
        if actual != expected:
            inventory.save(args.out / "release-verification.json", verified)
            raise RuntimeError("Flat plugin differs from restored release: " + str(path))
        if name.casefold() in pinned and expected != plugin["sha256"]:
            inventory.save(args.out / "release-verification.json", verified)
            raise RuntimeError("A selected creature's record provider changed since the prepared inventory: " + name)
    inventory.save(args.out / "release-verification.json", verified)
    plugins = target / "Game/Data/SKSE/Plugins"
    if not any(path.name.casefold().startswith("crashlogger") and path.suffix.casefold() == ".dll" for path in plugins.iterdir()):
        raise RuntimeError("Crash Logger is missing from the flat lane")
    if "priority" not in __import__("inspect").signature(lane.claim).parameters or not hasattr(lane, "should_yield"):
        raise RuntimeError("lane.py does not yet expose idle claims and should_yield; refusing a normal-priority claim")


def run(args):
    target = ROOT / "lanes" / args.lane
    milestone(args.out, "driver-start", lane=args.lane)
    data = load(args.out / "inventory.json")
    plan = load(args.smoke_plan) if getattr(args, "smoke_plan", None) else None
    is_probe = getattr(args, "frame_probe", False)
    is_control = getattr(args, "control", False) or is_probe
    progress_path = args.out / ("probe-progress.json" if is_probe else "control-progress.json" if is_control else "smoke-progress.json" if plan else "progress.json")
    args.progress_path = progress_path
    if is_control:
        keys = CONTROLS[:1] if is_probe else CONTROLS
        initial = fresh_progress(dict(fingerprint=data["fingerprint"], monsters=[dict(id=key) for key in keys]), 4)
        initial["signature"] = control_signature(args.out)
        args.max_batches = 1
    elif plan:
        members = plan["members"]
        if not 1 <= len(members) <= 4 or len(set(members)) != len(members):
            raise ValueError("A first-smoke plan must contain one through four distinct bases")
        selected = [monster for monster in data["monsters"] if monster["id"] in members]
        if {monster["id"] for monster in selected} != set(members):
            raise ValueError("The smoke plan names a base absent from the prepared inventory")
        initial = fresh_progress(dict(fingerprint=data["fingerprint"], monsters=selected), args.batch_size)
        args.max_batches = 1
    else:
        initial = fresh_progress(data, args.batch_size)
    state = load(progress_path) if progress_path.is_file() and not is_control else initial
    if state["fingerprint"] != data["fingerprint"] or state["batch_size"] != args.batch_size:
        raise RuntimeError("Inventory or batch size changed. Use a separate --out to start a new sweep.")
    if not is_control:
        require_controls(args.out)
    if state["inflight"]:
        if lane.instance_processes(target):
            raise RuntimeError("Previous sweep game still runs; close it through lane.py before resuming")
        recorded = Path(state["inflight"]["output"]) / "result.json"
        interrupted(state, load(recorded) if recorded.is_file() else {})
        inventory.save(progress_path, state)
    if args.reset_fixture:
        (args.out / "fixture.json").unlink(missing_ok=True)
    port = lane.devbench_port(target)
    completed, held, launched = 0, False, False
    last_queue = None
    try:
        while state["pending"]:
            held, message = lane.claim(target, args.who, priority="idle", owner_pid=os.getpid())
            if not held:
                if message != last_queue:
                    milestone(args.out, "queued", held=False, message=message)
                    last_queue = message
                if not args.wait_idle:
                    break
                time.sleep(args.idle_poll)
                continue
            if lane.should_yield(target, args.who):
                break
            milestone(args.out, "admitted", held=True, slot=lane.game_slot(target))
            validate_inputs(data, args, target)
            milestone(args.out, "verified-release-inputs")
            runtime_data = dict(data, monsters=control_monsters(data, target)) if is_control else data
            if is_control:
                inventory.save(args.out / "control-plan.json", runtime_data["monsters"])
            install_observer(target, args.out)
            launched = True
            session_started = time.time()
            rows.lane("launch", args.lane, "--flat", "--fast-load", "--who", args.who,
                      "--doing", "idle monster sweep in qasmoke", "--wait", "menu", "--timeout", "600", timeout=720)
            milestone(args.out, "launched", processes=lane.instance_processes(target), port=port)
            require_crash_logger(target, session_started, args.out)
            while state["pending"]:
                if lane.should_yield(target, args.who):
                    return
                lane.require_claim(target, args.who)
                task = state["pending"].pop(0)
                state["attempts"] += 1
                output = args.out / "rows" / f"{'probe-' if is_probe else 'control-' if is_control else ''}{state['attempts']:06d}-{datetime.now(timezone.utc):%Y%m%dT%H%M%S%fZ}"
                state["inflight"] = dict(task=task, started=time.time(), output=str(output))
                inventory.save(progress_path, state)
                row = SweepRow(output, target, port)
                status, evidence = "fail", {"output": str(output)}
                try:
                    fixture = make_fixture(row, data, args)
                    results = run_attempt(row, task, runtime_data, fixture, args, state)
                    state["results"].update(results)
                    status = "pass" if all(result["status"] == "pass" for result in results.values()) else "fail"
                except rows.GameLost as exc:
                    status = exc.verdict
                    evidence.update(error=str(exc), probe=exc.probe)
                except Exception as exc:
                    status = "incomplete"
                    evidence.update(error=str(exc), traceback=traceback.format_exc())
                row.poll_logs()
                crashes = crash_files(row.logs, row.started)
                evidence["crash_logs"] = []
                for path in crashes:
                    destination = row.out / "crash" / path.name
                    destination.parent.mkdir(exist_ok=True)
                    shutil.copyfile(path, destination)
                    evidence["crash_logs"].append(str(destination))
                # A lost process is evidence of a crash even when Crash Logger itself could not finish writing.
                if not row.game_running():
                    status = "crash"
                    if not crashes:
                        evidence["crash_logger_warning"] = "Process exited but Crash Logger produced no new log"
                if status in ("crash", "hang"):
                    for key in task["members"]:
                        if key not in state["results"]:
                            state["results"][key] = dict(status="pending-bisection" if status == "crash" else "fail", failures=["Batch " + status], evidence=str(output))
                elif "error" in evidence:
                    for key in task["members"]:
                        state["results"][key] = dict(status="pending-live", failures=["Batch setup/cleanup failure: " + evidence["error"]], evidence=str(output))
                inventory.save(row.out / "result.json", dict(status=status, evidence=evidence, assertions=row.assertions, samples=row.samples, logs=[cursor.report() for cursor in row.cursors]))
                finish_attempt(state, task, status, evidence)
                inventory.save(progress_path, state)
                if not is_control:
                    render_report(data, args.out, state)
                completed += 1
                milestone(args.out, "batch-finished", status=status, evidence=str(row.out), members=task["members"])
                all_failed = status == "fail" and all(state["results"].get(key, {}).get("status") == "fail" for key in task["members"])
                if all_failed:
                    state["stopped"] = "Stopped because every creature in the batch failed. No automatic retry was admitted."
                if all_failed or status in ("crash", "hang") or "error" in evidence or args.max_batches and completed >= args.max_batches:
                    return
            return
    finally:
        try:
            if launched:
                lane.require_claim(target, args.who)
                requested = time.time()
                lane.launch_flat(target, close=True)
                lane.record(target, "close", requested, seconds=round(time.time() - requested, 1))
                lane.set_status(target.name, None)
                milestone(args.out, "closed", processes=lane.instance_processes(target))
        finally:
            if not lane.instance_processes(target):
                restore_observer(target, args.out)
                milestone(args.out, "restored", deployment_pending=(args.out / "deployment.json").exists(), documents_owner=str(lane.flat.owner()))
                if held:
                    lane.release(target, args.who)
                    milestone(args.out, "released", held=False)
            inventory.save(progress_path, state)
            if not is_control:
                render_report(data, args.out, state)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("prepare", "run", "report"))
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--lane", default="flat")
    parser.add_argument("--base-save", default="ES228_Base")
    parser.add_argument("--who", default="MonsterSweep")
    parser.add_argument("--batch-size", type=int, choices=range(1, 5), default=4)
    parser.add_argument("--wait-idle", action="store_true", help="wait without occupying a queue position")
    parser.add_argument("--idle-poll", type=float, default=30)
    parser.add_argument("--max-batches", type=int, default=0)
    parser.add_argument("--smoke-plan", type=Path, help="run only the prepared one-to-four-base first-smoke plan")
    parser.add_argument("--control", action="store_true", help="run the four vanilla controls, then stop for visual calibration")
    parser.add_argument("--frame-probe", action="store_true", help="capture one vanilla wolf at the fixed stage, without mechanical certification")
    parser.add_argument("--reset-fixture", action="store_true")
    parser.add_argument("--load-timeout", type=float, default=20)
    parser.add_argument("--combat-timeout", type=float, default=20)
    parser.add_argument("--death-timeout", type=float, default=20)
    args = parser.parse_args()
    args.out = args.out.resolve()
    if not args.out.is_relative_to(ROOT / ".scratch"):
        parser.error("--out must be under .scratch")
    if not re.fullmatch(r"[A-Za-z0-9_-]+", args.lane):
        parser.error("--lane must be a lane name")
    if args.idle_poll <= 0 or args.max_batches < 0 or min(args.load_timeout, args.combat_timeout, args.death_timeout) <= 0:
        parser.error("timeouts must be positive and --max-batches must not be negative")
    args.out.mkdir(parents=True, exist_ok=True)
    if args.command == "prepare":
        observer.build(args.out / "observer")
        data = inventory.build(out=args.out)
        import monster_reference_audit
        monster_reference_audit.audit(data, args.out)
        path = args.out / "progress.json"
        if not path.is_file():
            inventory.save(path, fresh_progress(data, args.batch_size))
        state = load(path)
        if state["fingerprint"] != data["fingerprint"] and not state["attempts"] and not state["results"] and not state["inflight"]:
            state = fresh_progress(data, args.batch_size)
            inventory.save(path, state)
        if state["fingerprint"] == data["fingerprint"]:
            inventory.render(data, args.out, state)
    elif args.command == "report":
        path = args.out / "progress.json"
        data = load(args.out / "inventory.json")
        render_report(data, args.out, load(path) if path.is_file() else fresh_progress(data, args.batch_size))
    else:
        # A second invocation may not touch progress, a deployment, or a queue entry owned by the first.
        with lane.file_lock(args.out / "runner.lock"):
            run(args)


if __name__ == "__main__":
    main()
