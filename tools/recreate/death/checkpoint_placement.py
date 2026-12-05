"""Measure a realm checkpoint's brazier spot in game; the three placement flags in realm_policy.json rest on this evidence.

For each enabled checkpoint (or --domain), it loads --save, a fixture inside the domain, moves the player to the
checkpoint's arrival reference, and writes .scratch/death-fix/runtime/placement/<domain>-<time>/placement.json:

- navmesh: how far PO3 MoveToNearestNavmeshLocation moves a probe marker set at the spot, and one set at the arrival;
- entry side: the parent cells of the arrival, the spot and its navmesh point, and whether the player standing at
  the arrival sees the spot (HasLOS after turning to it);
- boss: every loaded live actor with its distance to the arrival and to the spot, its level and hostility, and
  whether the player is in combat after settling;
- frames of the spot with the brazier and its flame enabled for the capture only.

It saves nothing and changes no file the game loads. It decides nothing: read placement.json and the frames, then
set the flags.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import time

from make_fixtures import DEFINITIONS, PLAYER, RUNTIME, Session
from runtime_evidence import capture_args, retain

from domain_slots import checkpoint_ids, evolve, load, slot_of

POLICY = Path(__file__).with_name("realm_policy.json")
XMARKER = "Skyrim.esm:00003B"


def checkpoints(policy):
    """Enabled checkpoints with the brazier and flame identities build_realm_policy.py gives them."""
    table = load()
    domain_slots = evolve(table["domains"], [domain["key"] for domain in policy["domains"]])
    enabled = [domain["key"] for domain in policy["domains"]
               if domain.get("checkpoint") and domain["checkpoint"].get("enabled")]
    assigned = evolve(table["checkpoints"], enabled)
    by_key = {domain["key"]: domain for domain in policy["domains"]}
    found = []
    for cp_slot, entry in enumerate(assigned):
        if not isinstance(entry, str):
            continue
        brazier, flame = checkpoint_ids(cp_slot)
        found.append(dict(by_key[entry]["checkpoint"], key=entry, domain=slot_of(domain_slots, entry),
                          brazier=brazier, flame=flame))
    return found


class Probe:
    def __init__(self, session, out):
        self.session, self.out = session, out

    def position(self, target):
        return [self.session.papyrus("ObjectReference", "GetPosition" + axis, target=target) for axis in "XYZ"]

    def cell(self, target):
        return self.session.papyrus("ObjectReference", "GetParentCell", target=target)

    def marker_at(self, point):
        placed = self.session.papyrus("ObjectReference", "PlaceAtMe", [self.session.form(XMARKER), 1, False, False], PLAYER)
        marker = {"form": placed["formId"]}
        self.session.papyrus("ObjectReference", "SetPosition", point, marker)
        return marker

    def navmesh(self, point):
        """Where the nearest navmesh puts a probe set at the point."""
        marker = self.marker_at(point)
        before = self.position(marker)
        self.session.papyrus("PO3_SKSEFunctions", "MoveToNearestNavmeshLocation", [marker])
        time.sleep(0.5)
        after = self.position(marker)
        result = {"set": before, "navmesh": after, "moved": round(math.dist(before, after), 1),
                  "moved_xy": round(math.dist(before[:2], after[:2]), 1), "moved_z": round(after[2] - before[2], 1),
                  "cell": self.cell(marker)}
        self.session.papyrus("ObjectReference", "Delete", target=marker)
        return result

    def capture(self, label):
        directory = self.out / "screenshots"
        return retain(self.session.call("capture", capture_args(label, directory, True), label), directory).name

    def actors(self, arrival, spot):
        refs = self.session.call("inspect", {"kind": "refs", "formType": "Actor", "radius": 0, "limit": 1000}, "actors")["refs"]
        found = []
        for ref in refs:
            actor = ref.get("actor", {})
            if ref["formId"] == "0x00000014" or not actor.get("alive"):
                continue
            found.append({"formId": ref["formId"], "name": ref.get("name"), "editorId": ref.get("editorId"),
                          "hostile": actor.get("hostileToPlayer"),
                          "level": self.session.papyrus("Actor", "GetLevel", target={"form": ref["formId"]}),
                          "to_arrival": round(math.dist(arrival, ref["position"]), 1),
                          "to_spot": round(math.dist(spot, ref["position"]), 1)})
        return sorted(found, key=lambda item: item["to_spot"])

    def run(self, checkpoint):
        session = self.session
        arrival_ref = session.form(checkpoint["reference"])
        session.papyrus("ObjectReference", "MoveTo", [arrival_ref, 0.0, 0.0, 0.0, True], PLAYER)
        time.sleep(3.0)
        session.wait_loaded()
        session.settle(5)
        policy_spot = [a + b for a, b in zip(checkpoint["position_xyz_radians"][:3], checkpoint["offset_xyz"])]
        brazier, flame = session.form(checkpoint["brazier"]), session.form(checkpoint["flame"])
        arrival = self.position(arrival_ref)
        spot = self.position(brazier)
        result = {"domain": checkpoint["key"], "arrival_reference": checkpoint["reference"], "brazier": checkpoint["brazier"],
                  "arrival": arrival, "arrival_policy": checkpoint["position_xyz_radians"][:3], "spot": spot,
                  "spot_policy": policy_spot, "spot_to_arrival": round(math.dist(spot, arrival), 1),
                  "cells": {"arrival": self.cell(arrival_ref), "spot": self.cell(brazier), "player": self.cell(PLAYER)},
                  "brazier_disabled": session.papyrus("ObjectReference", "IsDisabled", target=brazier),
                  "navmesh_spot": self.navmesh(spot), "navmesh_arrival": self.navmesh(arrival)}
        heading = session.papyrus("ObjectReference", "GetHeadingAngle", [brazier], PLAYER)
        session.papyrus("ObjectReference", "SetAngle", [0.0, 0.0, session.papyrus("ObjectReference", "GetAngleZ", target=PLAYER) + heading], PLAYER)
        time.sleep(1.0)
        target = self.marker_at(spot)
        result["player_sees_spot"] = session.papyrus("Actor", "HasLOS", [target], PLAYER)
        session.papyrus("ObjectReference", "Delete", target=target)
        result["player_in_combat"] = session.papyrus("Actor", "IsInCombat", target=PLAYER)
        result["actors"] = self.actors(arrival, spot)
        frames = [self.capture("arrival-facing-spot")]
        for reference in (brazier, flame):
            session.papyrus("ObjectReference", "Enable", [False], reference)
        session.until("Brazier 3D did not load", lambda: session.papyrus("ObjectReference", "Is3DLoaded", target=brazier) is True, 30)
        frames.append(self.capture("brazier-lit-player-view"))
        camera = session.call("camera", {"action": "get"}, "camera-before")
        try:
            for side in ("front", "left", "right"):
                session.call("camera", {"action": "frame", "formId": brazier["form"], "side": side, "distanceScale": 2.0}, "frame-" + side)
                time.sleep(1.0)
                frames.append(self.capture("brazier-lit-" + side))
        finally:
            session.call("camera", {"action": "freecam", "on": False}, "restore-camera")
            if camera.get("pov") in {"first", "third"}:
                session.call("camera", {"action": "setPov", "pov": camera["pov"]}, "restore-pov")
            for reference in (flame, brazier):
                session.papyrus("ObjectReference", "Disable", [False], reference)
        result["frames"] = frames
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--save", default="ES228_Coldharbour", help="a fixture save inside the checkpoint's domain")
    parser.add_argument("--domain", help="policy key (default: every enabled checkpoint)")
    parser.add_argument("--port", type=int, default=8921)
    args = parser.parse_args()
    selected = [item for item in checkpoints(json.loads(POLICY.read_text(encoding="utf-8")))
                if not args.domain or item["key"] == args.domain]
    if not selected:
        parser.error("no enabled checkpoint matches")
    for checkpoint in selected:
        out = RUNTIME / "placement" / f"{checkpoint['key']}-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}"
        session = Session(json.loads(DEFINITIONS.read_text(encoding="utf-8")), None, out, args.port)
        session.load(args.save)
        result = Probe(session, out).run(checkpoint)
        (out / "placement.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        print(json.dumps({key: result[key] for key in ("domain", "spot_to_arrival", "cells", "player_sees_spot", "player_in_combat")}
                         | {"navmesh_spot_moved": result["navmesh_spot"]["moved"], "placement": str(out / "placement.json")}, indent=2))


if __name__ == "__main__":
    main()
