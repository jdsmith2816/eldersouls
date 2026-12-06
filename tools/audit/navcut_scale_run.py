"""Run alternating disposable MO2 NAVCUT trials and retain raw timings and frame CSVs."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

import numpy as np
import psutil

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/dev"))
import lane
from devbench_rows import call, Row, reference

OUT = ROOT / ".scratch/navcut-scale"
WHO = "NavcutScale2"
PORT = 8921
PRESENTMON = OUT / "PresentMon-2.3.0-x64.exe"
METHOD = 4
RUNS = OUT / f"runs-v{METHOD}"


def dump(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


class SaveRow(Row):
    def loaded(self):
        if "MessageBoxMenu" in self.menus():
            message = self.invoke("menu", {"action": "describe"}, "load-dialog")
            text = message.get("bodyText", "").casefold()
            if not ("content" in text and ("not present" in text or "missing" in text) and "continue loading" in text):
                raise RuntimeError(f"Unexpected load dialog: {message}")
            buttons = message.get("buttons", [])
            choices = [index for index, button in enumerate(buttons)
                       if str(button.get("text", button.get("label", "")) if isinstance(button, dict) else button).casefold() == "yes"]
            if len(choices) != 1:
                raise RuntimeError(f"Load dialog has no unique Yes button: {message}")
            self.invoke("menu", {"action": "accept", "index": choices[0]}, "accept-content-mismatch")
        return super().loaded()


class Trial:
    def __init__(self, arm, repetition, path_pilot=False, *, output=None, port=PORT, save_directory=None, log_directory=None, instance=None):
        self.arm, self.repetition = arm, repetition
        self.out = Path(output) if output is not None else RUNS / f"{repetition:02d}-{arm}"
        self.path_pilot = path_pilot
        if path_pilot:
            self.out = OUT / "path-pilots" / time.strftime("%H%M%S")
        if (self.out / "metrics.json").exists() and json.loads((self.out / "metrics.json").read_text()).get("status") != "completed":
            self.out = self.out.with_name(self.out.name+"-"+time.strftime("%H%M%S"))
        self.out.mkdir(parents=True, exist_ok=True)
        self.metrics = {"method_version": METHOD, "arm": arm, "repetition": repetition, "status": "running", "cells": [], "pathing": [], "loads": []}
        self.profile = ROOT / "MO2/profiles" / f"Dev - Navcut {arm}"
        self.instance = Path(instance) if instance is not None else ROOT / "MO2"
        self.port = port
        self.save_directory = Path(save_directory) if save_directory is not None else self.profile / "saves"
        self.log_directory = Path(log_directory) if log_directory is not None else self.profile / "logs"
        self.started = time.time()

    def invoke(self, tool, args, timeout=180):
        result = call(tool, args, self.out, tool, self.port, timeout)
        if result.get("ok") is False or result.get("error"):
            raise RuntimeError(result)
        return result

    def console(self, command):
        result = self.invoke("console", {"command": command, "capture": True})
        if any(re.search(r"not found|error|invalid", line, re.I) for line in result.get("lines", [])):
            raise RuntimeError(f"Console command failed: {result}")
        return result

    def papyrus(self, script, function, args=(), target=None, timeout=10000):
        request = {"action": "call", "script": script, "function": function,
                   "args": list(args), "timeoutMs": timeout}
        if target is not None:
            request["self"] = target
        result = self.invoke("papyrus", request)
        if not result.get("called") or "returned" not in result:
            raise RuntimeError(result)
        return result["returned"]

    def until(self, predicate, seconds=120):
        deadline = time.monotonic()+seconds
        while time.monotonic() < deadline:
            value = predicate()
            if value:
                return value
            time.sleep(.1)
        raise TimeoutError("Condition not reached")

    def ready(self):
        menus = self.invoke("menu", {"action": "list"})["openMenus"]
        names = {m["name"] if isinstance(m, dict) else m for m in menus}
        if "MessageBoxMenu" in names:
            message = self.invoke("menu", {"action": "describe"})
            buttons = message.get("buttons", [])
            if message.get("bodyText") == "Select a deity to view more information." and "None" in buttons:
                index = buttons.index("None")
            elif len(buttons) == 1:
                index = 0
            else:
                raise RuntimeError(f"Unexpected gameplay choice: {message}")
            self.invoke("menu", {"action": "accept", "index": index})
            return False
        try:
            return not {"Main Menu", "Loading Menu"} & names and self.invoke("inspect", {"kind": "state"}).get("playerLoaded") \
                and self.papyrus("ObjectReference", "Is3DLoaded", target={"form": "0x14"})
        except RuntimeError as error:
            try:
                detail = json.loads(str(error))
            except json.JSONDecodeError:
                raise error
            if detail.get("code") == 504 and "[blocked by Loading Menu:" in detail.get("error", ""):
                self.metrics.setdefault("loading_probe_delays", []).append(detail)
                return False
            raise

    def position(self, target):
        return [self.papyrus("ObjectReference", "GetPosition"+axis, target=target) for axis in "XYZ"]

    def set_position(self, target, position):
        reference_target = {"form": "0x14"} if target == "player" else reference(target)
        self.papyrus("ObjectReference", "SetPosition", [float(v) for v in position], reference_target)

    def load_save(self, name, label):
        event = {"kind": "save", "label": label, "name": name, "status": "requested", "inputs": {}}
        saved = self.out / (label+"-input")
        saved.mkdir(exist_ok=True)
        for suffix in (".ess", ".skse"):
            source = self.save_directory / (name+suffix)
            if source.exists():
                target = saved / source.name
                shutil.copy2(source, target)
                event["inputs"][suffix] = {"file": str(target.relative_to(ROOT)), "sha256": hashlib.sha256(target.read_bytes()).hexdigest()}
        self.metrics["loads"].append(event)
        dump(self.out / "metrics.json", self.metrics)
        elapsed = SaveRow(label, self.out / label, self.port).load_save(name, instance=self.instance)
        event.update(status="completed", seconds=elapsed, scene=self.invoke("inspect", {"kind": "scene"}))
        dump(self.out / "metrics.json", self.metrics)
        return elapsed

    def travel(self, command, label, *, cell=None, world=None, grid=None, stress_kind=None):
        before = self.invoke("inspect", {"kind": "scene"})
        event = {"kind": "cell", "label": label, "command": command, "status": "requested",
                 "stress_kind": stress_kind, "before": before}
        self.metrics["loads"].append(event)
        dump(self.out / "metrics.json", self.metrics)
        began = time.monotonic()
        self.console(command)
        self.until(self.ready)
        if cell:
            self.until(lambda: self.invoke("inspect", {"kind": "scene"}).get("cell", {}).get("formId", "").casefold() == cell.casefold())
        if world:
            self.until(lambda: (self.invoke("inspect", {"kind": "scene"}).get("worldspace") or {}).get("editorId") == world)
        if grid:
            self.until(lambda: [int(v//4096) for v in self.position({"form": "0x14"})[:2]] == grid)
        after = self.invoke("inspect", {"kind": "scene"})
        event.update(status="completed", seconds=time.monotonic()-began, scene=after,
                     changed_cell=before.get("cell") != after.get("cell"))
        dump(self.out / "metrics.json", self.metrics)
        return event

    def mine_stress(self):
        for cycle in range(1, 21):
            exterior = self.travel("player.moveto 000B6F29", f"Embershard exterior {cycle}",
                                   world="Tamriel", grid=[3, -14], stress_kind="exterior")
            self.console("pcb")
            exterior["purge_request_completed"] = True
            mine = self.travel("coc EmbershardMine01", f"Embershard mine {cycle}",
                               cell="0x000B6BE6", stress_kind="mine")
            self.console("pcb")
            mine["purge_request_completed"] = True
            self.travel("player.moveto 000B6E27", f"Embershard workbench {cycle}", cell="0x000B6BE6")
            self.travel("player.moveto 000B6E5D", f"Embershard bedroll {cycle}", cell="0x000B6BE6")
            if cycle == 1:
                dump(self.out / "mine-loaded-refs.json", self.invoke("inspect", {"kind": "refs", "radius": 0, "limit": 50000}))
            dump(self.out / "metrics.json", self.metrics)


    def frame_capture(self, label, action, seconds=12):
        csv_path = self.out / (label+".csv")
        log_path = self.out / (label+"-presentmon.log")
        state = self.invoke("inspect", {"kind": "state"})
        process = psutil.Process(state["pid"])
        before = process.cpu_times()
        io_before = process.io_counters()._asdict()
        start = time.monotonic()
        with log_path.open("w") as stream:
            sampler = subprocess.Popen([str(PRESENTMON), "--process_id", str(state["pid"]),
                "--session_name", "NavcutScale", "--output_file", str(csv_path), "--timed", str(seconds),
                "--terminate_after_timed", "--no_console_stats"], stdout=stream, stderr=subprocess.STDOUT)
            try:
                action(seconds)
                sampler.wait(timeout=seconds+15)
            finally:
                if sampler.poll() is None:
                    sampler.terminate()
        elapsed = time.monotonic()-start
        after = process.cpu_times()
        records = list(csv.DictReader(csv_path.open(newline="", encoding="utf-8-sig"))) if csv_path.exists() else []
        records = [r for r in records if r.get("ProcessID") == str(state["pid"])]
        if not records:
            raise RuntimeError(f"PresentMon captured no frames; see {log_path}")
        chains = {}
        for record in records:
            chains.setdefault(record.get("SwapChainAddress"), []).append(record)
        records = max(chains.values(), key=len)
        result = {"samples": len(records), "swapchains": {k: len(v) for k,v in chains.items()},
                  "elapsed_s": elapsed, "cpu_core_equivalents": (after.user+after.system-before.user-before.system)/elapsed,
                  "io_before": io_before, "io_after": process.io_counters()._asdict(),
                  "memory": process.memory_info()._asdict(), "system_cpu_percent": psutil.cpu_percent(),
                  "other_games": [(p.pid, p.info["name"]) for p in psutil.process_iter(["name"]) if p.info["name"] == "SkyrimSE.exe"]}
        for column in ("FrameTime", "CPUBusy", "CPUWait", "GPUTime", "GPUBusy", "GPUWait"):
            values = [float(r[column]) for r in records if r.get(column) not in (None, "NA", "")]
            if values:
                result[column] = {f"p{p}": float(np.percentile(values, p)) for p in (50, 95, 99)}
        dump(self.out / (label+"-frames.json"), result)
        return result

    def move_route(self, start, finish, seconds):
        began = time.monotonic()
        steps = 20
        for step in range(steps+1):
            due = began+seconds*step/steps
            time.sleep(max(0, due-time.monotonic()))
            self.until(self.ready)
            position = np.asarray(start)+(np.asarray(finish)-start)*step/steps
            self.set_position("player", position)
        self.until(self.ready)

    def path_route(self, label, start, finish, actor_base=None, actor_ref=None, follower=False):
        player = {"form": "0x14"}
        marker = self.papyrus("ObjectReference", "PlaceAtMe", [{"form": "0x3B"}, 1, False, True], player)
        marker_target = reference(marker)
        self.papyrus("ObjectReference", "Enable", [False], marker_target)
        self.set_position(marker_target["form"], finish)
        goal_actual = self.position(marker_target)
        if np.linalg.norm(np.asarray(goal_actual)-finish) > 64:
            raise RuntimeError(f"Goal navmesh snap moved outside fixture: {goal_actual}, expected {finish}")
        actor = {"form": actor_ref} if actor_ref else self.papyrus("ObjectReference", "PlaceAtMe", [{"form": actor_base}, 1, False, False], player)
        actor = reference(actor)
        player_position = self.position(player)
        self.papyrus("ObjectReference", "MoveTo", [player, start[0]-player_position[0], start[1]-player_position[1], start[2]-player_position[2], False], actor)
        self.papyrus("Actor", "SetActorValue", ["Aggression", 0], actor)
        if follower:
            self.papyrus("Actor", "SetPlayerTeammate", [True, False], actor)
        self.papyrus("Actor", "EnableAI", [True], actor)
        self.set_position(actor["form"], start)
        self.until(lambda: self.papyrus("ObjectReference", "Is3DLoaded", target=actor))
        self.until(lambda: actor in [reference(value) for value in self.papyrus("PO3_SKSEFunctions", "GetActorsByProcessingLevel", [0])])
        start_actual = self.position(actor)
        if np.linalg.norm(np.asarray(start_actual)-start) > 96:
            raise RuntimeError(f"Actor navmesh snap moved outside fixture: {start_actual}, expected {start}")
        package_before = self.papyrus("Actor", "GetCurrentPackage", target=actor)
        samples, snags, still = [], 0, 0
        package = None
        if not follower:
            package_info = next(p for p in self.metrics["mods"]["lightPlugins"] if p["name"] == "Navcut Scale Fixture.esp")
            package = {"form": f"0x{0xFE000000 | (package_info['index'] << 12) | 0x800:08X}"}
        self.set_position("player", goal_actual)
        previous = self.position(actor)
        began = time.monotonic()
        pool = ThreadPoolExecutor(max_workers=1) if follower else None
        future = pool.submit(self.papyrus, "Actor", "PathToReference", [marker_target, 1.0], actor, 20000) if pool else None
        if package:
            self.papyrus("ActorUtil", "AddPackageOverride", [actor, package, 100, 0])
            self.papyrus("Actor", "EvaluatePackage", target=actor)
        package_seen = False
        while time.monotonic()-began < 20:
            self.ready()
            position = self.position(actor)
            current_package = self.papyrus("Actor", "GetCurrentPackage", target=actor)
            package_seen = package_seen or (reference(current_package) == package if current_package else False)
            distance = float(np.linalg.norm(np.asarray(position)-previous))
            still = still+1 if distance < 4 else 0
            if still == 4:
                snags += 1
            samples.append({"t": time.monotonic()-began, "position": position, "package": current_package})
            previous = position
            if (future is not None and future.done()) or (package and np.linalg.norm(np.asarray(position)-goal_actual) <= 64):
                break
            time.sleep(.25)
        returned, call_error = None, None
        if future is not None:
            try:
                returned = future.result(timeout=25)
            except Exception as error:
                call_error = repr(error)
            finally:
                pool.shutdown(wait=True)
        final = self.position(actor)
        arrival_s = next((sample["t"] for sample in samples if sample["t"] <= 20
                          and np.linalg.norm(np.asarray(sample["position"])-goal_actual) <= 64), None)
        timed_out = arrival_s is None and time.monotonic()-began >= 20
        result = {"label": label, "actor": actor, "follower": follower, "start": start, "goal": finish,
                  "seconds": time.monotonic()-began, "arrival_s": arrival_s, "returned": returned, "timed_out": timed_out,
                  "final_distance": float(np.linalg.norm(np.asarray(final)-finish)), "snag_episodes": snags, "samples": samples}
        result["actual_start"] = start_actual
        result["actual_goal"] = goal_actual
        result["package_before"] = package_before
        result["package_after"] = self.papyrus("Actor", "GetCurrentPackage", target=actor)
        result["call_error"] = call_error
        result["api"] = "Actor.PathToReference" if follower else "ActorUtil.AddPackageOverride / vanilla follow-player procedure, distances 32/64"
        result["package_seen"] = package_seen
        result["completed"] = arrival_s is not None and result["final_distance"] < 128 and (returned is True if follower else package_seen)
        if package:
            self.papyrus("ActorUtil", "RemovePackageOverride", [actor, package])
            self.papyrus("Actor", "EvaluatePackage", target=actor)
        self.metrics["pathing"].append(result)
        dump(self.out / "metrics.json", self.metrics)
        if not actor_ref:
            self.papyrus("ObjectReference", "Disable", [False], actor)
        self.papyrus("ObjectReference", "Disable", [False], marker_target)
        return result

    def short_paths(self):
        paths = json.loads((OUT / "path-routes.json").read_text())
        self.travel("coc WhiterunOrigin", "town actor source", cell="0x0001A27F")
        town_refs = self.invoke("inspect", {"kind": "refs", "formType": "Actor", "radius": 0, "limit": 500})
        dump(self.out / "town-source-actors.json", town_refs)
        resident_actors = [{"form": "0x0001A66A"}, {"form": "0x0001A699"}]
        for segment in paths:
            world = "DLC2SolstheimWorld" if "dragonborn" in segment["world"] else "Tamriel"
            self.travel(f"cow {world} {segment['grid'][0]} {segment['grid'][1]}", segment["name"], world=world, grid=segment["grid"])
            self.set_position("player", segment["start"])
            self.until(self.ready)
            actors = resident_actors if segment["name"] == "Riverwood town" else [None]
            for actor in actors:
                for repeat in range(2 if self.path_pilot else 1):
                    result = self.path_route(segment["name"]+f" {actor or 'follower'} repeat {repeat+1}", segment["start"], segment["finish"],
                                             actor_base="0x17146", actor_ref=actor["form"] if actor else None, follower=actor is None)
                    result["candidate_tree"] = segment["tree"]
                    result["candidate_box_radius"] = segment["tree_radius"]+16
                    result["min_tree_distance_xy"] = min(float(np.linalg.norm(np.asarray(s["position"][:2])-segment["tree_position"][:2]))
                                                         for s in result["samples"])
                    if self.arm == "A" and not result["completed"]:
                        raise RuntimeError(f"Baseline short route failed: {result}")
        if self.path_pilot:
            self.metrics["status"] = "completed"
        dump(self.out / "metrics.json", self.metrics)

    def run(self):
        self.metrics["state"] = self.invoke("inspect", {"kind": "state"})
        self.metrics["mods"] = self.invoke("inspect", {"kind": "mods"})
        mods = self.metrics["mods"]
        enabled = {m["name"].casefold() for m in mods.get("plugins", [])+mods.get("lightPlugins", [])}
        expected = {"B": "Elder Souls - Tree Navcuts.esp", "C": "Elder Souls - Model Navcuts.esp"}.get(self.arm)
        if expected and expected.casefold() not in enabled:
            raise RuntimeError(f"Measurement arm plugin not loaded: {expected}")
        if self.arm == "A" and any("navcuts.esp" in name for name in enabled):
            raise RuntimeError("Baseline unexpectedly loaded a navcut arm")
        self.metrics["seed_load_s"] = self.load_save("ClassicSmoke", "seed")
        self.metrics["extensions"] = self.invoke("inspect", {"kind": "extensions"})
        if "vmwatch" in json.dumps(self.metrics["extensions"]).casefold():
            raise RuntimeError("VM Watch is still registered in a navcut trial")
        self.console("tgm")
        self.console("tdetect")
        self.console("tcai")
        self.console("set gamehour to 12")
        self.console("set timescale to 0")
        self.console("fw 81a 1")
        startup = time.monotonic()+10
        while time.monotonic() < startup:
            self.ready()
            time.sleep(.1)
        if self.path_pilot:
            self.short_paths()
            return
        route = json.loads((OUT / "route.json").read_text())
        for index, segment in enumerate(route):
            world = "DLC2SolstheimWorld" if "dragonborn" in segment["world"] else "Tamriel"
            began = time.monotonic()
            self.travel(f"cow {world} {segment['grid'][0]} {segment['grid'][1]}", segment["name"], world=world, grid=segment["grid"])
            self.set_position("player", segment["start"])
            self.until(self.ready)
            cell_load_s = time.monotonic()-began
            self.console("player.setangle z 180")
            self.console("player.setangle x 0")
            scene = self.invoke("inspect", {"kind": "scene"})
            refs = self.invoke("inspect", {"kind": "refs", "radius": 0, "limit": 50000})
            dump(self.out / f"route-{index}-loaded-refs.json", refs)
            nodes = self.invoke("inspect", {"kind": "nodes", "formId": "0x14", "limit": 50000})
            dump(self.out / f"route-{index}-player-nodes.json", nodes)
            loaded = refs.get("refs", [])
            markers = [r for r in loaded if r.get("base", {}).get("formId") == "0x00000021"]
            verification = {"loaded_refs": len(loaded), "collision_marker_refs": len(markers)}
            if self.arm == "B":
                plugin = next(m for m in mods["plugins"] if m["name"] == expected)
                verification["arm_box_refs"] = sum(int(r["formId"], 16) >> 24 == plugin["index"] for r in markers)
            if self.arm == "C":
                model_names = {r["model"].replace("/", "\\").casefold()
                               for r in json.loads((OUT / "model-build.json").read_text())["staged"]}
                candidates = [r for r in loaded if r.get("model", "").replace("/", "\\").casefold() in model_names]
                verification["loaded_candidate_models"] = len(candidates)
                for candidate in sorted(candidates, key=lambda r: sum((r["position"][axis]-segment["start"][axis])**2 for axis in range(3))):
                    if not self.papyrus("ObjectReference", "Is3DLoaded", target={"form": candidate["formId"]}):
                        continue
                    cut_nodes = self.invoke("inspect", {"kind": "nodes", "formId": candidate["formId"], "filter": "ES_NAVCUT_", "limit": 100})
                    if not any(node["name"].startswith("ES_NAVCUT_") for node in cut_nodes["nodes"]):
                        raise RuntimeError(f"Loaded C model lacks its prism node: {candidate['formId']}")
                    verification.setdefault("prism_nodes", []).append({"ref": candidate["formId"], "nodes": cut_nodes})
                    if len(verification["prism_nodes"]) == 3:
                        break
                if not verification.get("prism_nodes"):
                    raise RuntimeError(f"No loaded C prism model in {segment['name']}")
            dump(self.out / f"route-{index}-work.json", verification)
            actual = self.position({"form": "0x14"})
            if np.linalg.norm(np.asarray(actual)-segment["start"]) > 64:
                raise RuntimeError(f"Move failed {segment['name']}: {actual}")
            metric = {"name": segment["name"], "cell_load_s": cell_load_s,
                      "scene": scene, "candidate_boxes_cell": segment["candidate_boxes_cell"]}
            metric["frames"] = self.frame_capture(f"route-{index}", lambda seconds: self.move_route(segment["start"], segment["finish"], seconds))
            self.metrics["cells"].append(metric)
            self.console("pcb")
            dump(self.out / "metrics.json", self.metrics)
        began = time.monotonic()
        self.travel("coc WhiterunOrigin", "town frame view", cell="0x0001A27F")
        self.console("player.setangle z 180")
        self.console("player.setangle x 0")
        town_position = self.position({"form": "0x14"})
        self.metrics["town"] = {"cell_load_s": time.monotonic()-began,
            "scene": self.invoke("inspect", {"kind": "scene"}),
            "refs": self.invoke("inspect", {"kind": "refs", "formType": "Actor", "limit": 200})}
        def town_sample(seconds):
            deadline = time.monotonic()+seconds
            while time.monotonic() < deadline:
                self.invoke("inspect", {"kind": "state"})
                time.sleep(.5)
        self.metrics["town"]["frames"] = self.frame_capture("town", town_sample, seconds=20)
        self.short_paths()
        self.mine_stress()
        name = f"NavcutScaleV{METHOD}{self.arm}{self.repetition:02d}"
        began = time.monotonic()
        self.invoke("game", {"action": "save", "name": name})
        self.until(lambda: (self.save_directory / (name+".ess")).exists())
        def save_finished():
            path = self.save_directory / (name+".ess")
            if not path.exists() or path.stat().st_size < 10000:
                return False
            size = path.stat().st_size
            time.sleep(.1)
            return path.stat().st_size == size
        self.until(save_finished)
        self.metrics["save_s"] = time.monotonic()-began
        self.metrics["save_bytes"] = (self.save_directory / (name+".ess")).stat().st_size
        self.metrics["reload_s"] = self.load_save(name, "reload")
        self.metrics["vm"] = self.invoke("inspect", {"kind": "vm"})
        self.metrics["status"] = "completed"
        dump(self.out / "metrics.json", self.metrics)

    def logs(self):
        logs = self.log_directory
        warnings = []
        crashes = []
        crash_details = []
        for source in logs.rglob("*.log"):
            if re.fullmatch(r"skse64\.log[0-4]?", source.name, re.I):
                continue
            if source.stat().st_mtime < self.started:
                continue
            target = self.out / "logs" / source.relative_to(logs)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
            text = source.read_text(encoding="utf-8", errors="replace")
            warnings.extend({"file": str(source.relative_to(logs)), "line": line} for line in text.splitlines() if re.search(r"warning|error|failed|navcut|navmesh", line, re.I))
            if source.name.startswith("crash-"):
                crashes.append(str(target))
                exception = next((line for line in text.splitlines() if line.startswith("Unhandled exception")), "")
                address = re.search(r" at (0x[0-9A-F]+)\s+([^\s]+)", exception, re.I)
                crash_details.append({"file": str(target.relative_to(ROOT)), "exception": exception,
                                      "absolute_address": address[1] if address else None,
                                      "module_offset": address[2] if address else None,
                                      "navmesh_91078_66": bool(re.search(r"SkyrimSE\.exe\+0*11C2F56\b", exception, re.I))})
        dump(self.out / "warnings.json", warnings)
        self.metrics["warning_lines"] = len(warnings)
        self.metrics["crashes"] = crashes
        self.metrics["crash_details"] = crash_details
        dump(self.out / "metrics.json", self.metrics)


def run(args):
    schedule = [(rep, arm) for rep in range(1, args.repetitions+1) for arm in ("ABC" if rep % 2 else "CBA")]
    if args.pilot or args.path_pilot:
        schedule = [(0, "A")]
    for rep, arm in schedule:
        if not (args.pilot or args.path_pilot) and any(
                json.loads(path.read_text()).get("status") in {"completed", "crashed"}
                for path in RUNS.glob(f"{rep:02d}-{arm}*/metrics.json")):
            continue
        trial = Trial(arm, rep, path_pilot=args.path_pilot)
        excluded = {"Debug Menu Harness (dev only)", "Debug Menu (dev only)", "MCM Helper (dev only)", "Elder Souls VM Watch (dev)"}
        while any(line.startswith("+") and line[1:] in excluded
                  for line in (trial.profile / "modlist.txt").read_text(encoding="utf-8-sig").splitlines()):
            time.sleep(1)
        lane.claim_wait(ROOT / "MO2", WHO, None, owner_pid=os.getpid())
        failure = None
        try:
            lane.require_closed(ROOT / "MO2")
            launch_started = time.time()
            subprocess.run([sys.executable, str(ROOT / "tools/dev/lane.py"), "launch", "main", "--profile", f"Dev - Navcut {arm}",
                "--exe", "SKSE", "--who", WHO, "--doing", f"NAVCUT scale {arm} repetition {rep}"], check=True)
            fingerprints = [path for path in (ROOT / ".scratch/launch-fingerprints").glob("MO2-*.json")
                            if path.stat().st_mtime >= launch_started]
            if len(fingerprints) != 1:
                raise RuntimeError(f"Expected one current MO2 launch fingerprint, found {len(fingerprints)}")
            fingerprint = json.loads(fingerprints[0].read_text())
            if fingerprint["profile"] != trial.profile.name or fingerprint["who"] != WHO:
                raise RuntimeError("Launch fingerprint does not belong to this trial")
            if any(plugin["name"].casefold() == "eldersoulsvmwatch.dll" for plugin in fingerprint["skse_plugins"]):
                raise RuntimeError("VM Watch is present in the trial fingerprint")
            shutil.copy2(fingerprints[0], trial.out / "fingerprint.json")
            trial.metrics["fingerprint"] = str(fingerprints[0].relative_to(ROOT))
            trial.metrics["vmwatch_absent"] = True
            subprocess.run([sys.executable, str(ROOT / "tools/dev/lane.py"), "wait", "main",
                            "--for", "menu", "--timeout", "600"], check=True)
            trial.run()
        except Exception as error:
            trial.metrics["status"] = "failed"
            trial.metrics["error"] = repr(error)
            dump(trial.out / "metrics.json", trial.metrics)
            failure = error
        finally:
            subprocess.run([sys.executable, str(ROOT / "tools/dev/lane.py"), "launch", "main", "--close", "--who", WHO, "--keep-claim"], check=True)
            try:
                trial.logs()
                if trial.metrics["crashes"]:
                    trial.metrics["status"] = "crashed"
                    dump(trial.out / "metrics.json", trial.metrics)
            finally:
                message = lane.release(ROOT / "MO2", WHO)
                if message:
                    print(message, flush=True)
        if failure is not None and not trial.metrics.get("crashes"):
            raise failure
        print(f"{trial.metrics['status'].upper()} {arm} repetition {rep}", flush=True)
        if (OUT / "stop-after-launch").exists():
            break


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repetitions", type=int, default=5)
    parser.add_argument("--pilot", action="store_true")
    parser.add_argument("--path-pilot", action="store_true")
    args = parser.parse_args()
    run(args)


if __name__ == "__main__":
    main()
