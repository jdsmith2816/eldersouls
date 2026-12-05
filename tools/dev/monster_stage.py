"""Shared first-person staging for creature and dropped-model evidence."""
from contextlib import contextmanager
import math
import time
import devbench_rows as rows

PLAYER = {"form": "0x14"}
FOV = 75.0
ASPECT = 16 / 9
LIGHT_BASE = "Skyrim.esm:05C677"
LIGHT_BACK, LIGHT_HEIGHT = 180.0, 80.0
CAGE = dict(position=[-1916.990234375, 1523.8516845703125, 6976.44775390625],
            rotation=[0.0, 0.0, 4.743215560913086],
            marker=dict(identity="Dragonborn.esm:02A1B9", position=[-2633.919189453125, 1521.9630126953125, 6976.0]))


class HarnessFault(RuntimeError):
    def __init__(self, message, *, kind="fixture"):
        super().__init__(message)
        self.kind = kind


class Stage:
    def __init__(self, row, position, *, yaw=0, marker=None, marker_position=None, cage_near=0, cage_far=None):
        self.row = row
        self.position = [float(value) for value in position]
        self.view_position = list(self.position)
        self.yaw = float(yaw)
        self.marker = marker
        self.marker_position = marker_position
        self.cage_near, self.cage_far = cage_near, cage_far
        self.pitch, self.fov = 0.0, FOV
        self.huge_subject = False

    @classmethod
    def from_fixture(cls, row, fixture):
        return cls(row, fixture["position"], yaw=fixture["rotation"][2],
                   marker=row.resolve(fixture["marker"]["identity"]), marker_position=fixture["marker"]["position"],
                   cage_near=260, cage_far=960)

    def call(self, script, function, target=None, *args):
        return self.row.papyrus(script, function, args, target)

    def view(self, free=False, *, reset_player=True):
        self.row.invoke("camera", {"action": "freecam", "on": False}, "fixed stage freecam off")
        self.row.invoke("camera", {"action": "setPov", "pov": "first"}, "fixed stage first person")
        def reset_player_position():
            if self.marker is not None:
                offsets = [value - origin for value, origin in zip(self.position, self.marker_position)]
                self.call("ObjectReference", "MoveTo", PLAYER, self.marker, *offsets, False)
            else:
                self.call("ObjectReference", "SetPosition", PLAYER, *self.position)
            self.call("ObjectReference", "SetAngle", PLAYER, 0.0, 0.0, math.degrees(self.yaw) % 360)

        if reset_player:
            reset_player_position()
        self.row.console(f"fov {self.fov:g} {self.fov:g}")
        time.sleep(0.15)
        camera = self.row.invoke("camera", {"action": "get"}, "fixed stage camera")
        if camera.get("pov") != "first" or camera.get("freeCam"):
            raise HarnessFault("The fixed stage did not enter first person with freecam off")
        if reset_player:
            actual = [float(self.call("ObjectReference", "GetPosition" + axis, PLAYER)) for axis in "XYZ"]
            if math.dist(actual, self.position) > 15:
                first = actual
                reset_player_position()
                time.sleep(0.15)
                actual = [float(self.call("ObjectReference", "GetPosition" + axis, PLAYER)) for axis in "XYZ"]
                if math.dist(actual, self.position) > 48 or (math.dist(first, actual) > 8 and math.dist(actual, self.position) > 15):
                    raise HarnessFault(f"The player left the fixed stage: expected {self.position}, got {actual}")
        if free:
            self.row.invoke("camera", dict(action="freecam", on=True), "fixed visual freecam on")
            self.row.invoke("camera", dict(action="drive",
                x=camera["camX"] + self.view_position[0] - self.position[0],
                y=camera["camY"] + self.view_position[1] - self.position[1], z=camera["camZ"],
                pitch=math.radians(self.pitch), yaw=self.yaw), "fixed visual camera pose")
            camera = self.row.invoke("camera", dict(action="get"), "fixed visual camera readback")
            delta = math.remainder(camera["camPitch"] - math.radians(self.pitch), math.tau)
            if not camera.get("freeCam") or not self.huge_subject and abs(delta) > 0.02:
                raise HarnessFault("The visual camera did not reach its computed pitch")
        return camera

    def place(self, target, *, actor=False, minimum_distance=0, visual=False, pose=None, preserve=False):
        self.view_position = list(self.position)
        camera = self.view(reset_player=False)
        eye_z = self.position[2] + float(camera["camZ"]) - float(self.call("ObjectReference", "GetPositionZ", PLAYER))
        preserved = [float(self.call("ObjectReference", "GetPosition" + axis, target)) for axis in "XYZ"] if preserve else None
        bounds_info = dict(source="record")
        bounds = {name: float(self.call("ObjectReference", "Get" + name, target)) for name in ("Height", "Width", "Length")}
        if max(bounds.values()) <= 0 or actor and min(bounds.values()) <= 0:
            from monster_model_bounds import model_bounds
            try:
                bounds, bounds_info = model_bounds(self.row, target)
            except RuntimeError as exc:
                raise HarnessFault(str(exc), kind="bounds") from exc
        if any(not math.isfinite(value) or value < 0 for value in bounds.values()) or max(bounds.values()) <= 0:
            raise HarnessFault("The subject has no usable model bounds", kind="bounds")
        self.huge_subject = max(bounds.values()) > 512
        half_vertical_tan = math.tan(math.radians(FOV / 2)) / ASPECT
        height, width, depth = bounds["Height"], bounds["Width"], bounds["Length"]
        if visual and actor:
            width, depth = depth, width
        eye_offset = eye_z - ((preserved[2] if preserved else self.position[2]) + height / 2)
        distance = max(minimum_distance, ((0 if visual else abs(eye_offset)) + 0.6 * height) / half_vertical_tan + depth / 2,
                       0.6 * width / math.tan(math.radians(FOV / 2)) + depth / 2)
        if visual and not actor and pose:
            distance = max(distance, float(pose.get("distance", 0)))
        near = 0 if visual else self.cage_near
        subject_distance = max(distance, near + depth / 2 + 20) if self.cage_far is not None else distance
        back = 0
        if self.cage_far is not None and not preserve:
            far = self.cage_far - depth / 2 - 20
            if far <= near + depth / 2 + 20:
                subject_distance = (self.cage_near + self.cage_far) / 2
            else:
                subject_distance = min(subject_distance, far)
            back = max(0, distance - subject_distance)
        direction = [math.sin(self.yaw), math.cos(self.yaw)]
        lateral = 0.0
        if preserved is not None:
            delta = [preserved[index] - self.position[index] for index in range(2)]
            subject_distance = sum(value * axis for value, axis in zip(delta, direction))
            lateral = delta[0] * direction[1] - delta[1] * direction[0]
            back = max(0, distance - subject_distance)
        expected = [self.position[0] + direction[0] * subject_distance,
                    self.position[1] + direction[1] * subject_distance,
                    self.marker_position[2] if self.marker_position is not None else self.position[2]]
        if bounds_info["source"] == "base-nif" and not actor:
            expected[2] -= bounds_info["min"][2] * bounds_info["scale"]
        if preserved is not None:
            expected = preserved
        self.view_position = [self.position[0] - direction[0] * back,
                              self.position[1] - direction[1] * back, self.position[2]]
        self.pitch = math.degrees(math.atan2(eye_offset, subject_distance + back))
        if visual:
            pitch = math.radians(self.pitch)
            vertical_extent, horizontal_extent = 0.0, 0.0
            for along in (-depth / 2, depth / 2):
                for across in (lateral - width / 2, lateral + width / 2):
                    for vertical in (-height / 2, height / 2):
                        ahead = (subject_distance + back + along) * math.cos(pitch) - (vertical - eye_offset) * math.sin(pitch)
                        if ahead <= 0:
                            raise HarnessFault("The subject intersects the camera plane")
                        vertical_extent = max(vertical_extent, abs((subject_distance + back + along) * math.sin(pitch) + (vertical - eye_offset) * math.cos(pitch)) / ahead)
                        horizontal_extent = max(horizontal_extent, abs(across) / ahead)
            self.fov = math.degrees(2 * math.atan(1.7 * max(vertical_extent * ASPECT, horizontal_extent)))
        else:
            self.fov = FOV
        def move_subject():
            if actor:
                self.call("Actor", "EnableAI", target, True)
                self.call("Actor", "SetDontMove", target, True)
            if self.marker is not None:
                offsets = [value - origin for value, origin in zip(expected, self.marker_position)]
                self.call("ObjectReference", "MoveTo", target, self.marker, *offsets, False)
            else:
                self.call("ObjectReference", "SetPosition", target, *expected)
            if actor:
                self.call("ObjectReference", "SetAngle", target, 0.0, 0.0, (math.degrees(self.yaw) + (90 if visual else 180)) % 360)
                self.call("Actor", "SetDontMove", target, True)
            elif visual:
                self.call("ObjectReference", "SetAngle", target, 0.0, 0.0, math.degrees(self.yaw) % 360)

        def read_position():
            time.sleep(0.25)
            return [float(self.call("ObjectReference", "GetPosition" + axis, target)) for axis in "XYZ"]

        def missed(point):
            return math.dist(point[:2], expected[:2]) > 5 or abs(point[2] - expected[2]) > 15

        if not preserve:
            move_subject()
            actual = read_position()
            if actor:
                self.call("Actor", "EnableAI", target, False)
                self.call("Actor", "SetDontMove", target, True)
                previous = actual
                settled = False
                for _ in range(8):
                    time.sleep(0.2)
                    current = [float(self.call("ObjectReference", "GetPosition" + axis, target)) for axis in "XYZ"]
                    settled = math.dist(previous[:2], current[:2]) < 3 and abs(previous[2] - current[2]) < 3
                    previous = current
                    actual = current
                    if settled:
                        break
                if not settled:
                    raise HarnessFault(f"Stage placement did not persist: expected {expected}, got {actual}; the actor was still moving")
                if math.dist(actual[:2], expected[:2]) > 48 or abs(actual[2] - expected[2]) > 32:
                    raise HarnessFault(f"Stage placement did not persist: expected {expected}, got {actual}; the move did not land")
                self.call("Actor", "EnableAI", target, True)
                self.call("Actor", "SetDontMove", target, True)
            elif missed(actual):
                raise HarnessFault(f"Stage placement did not persist: expected {expected}, got {actual}")
        else:
            time.sleep(0.25)
            actual = read_position()
        camera = self.view(free=visual)
        return dict(player=list(self.position), camera_anchor=list(self.view_position), fixture_player=list(self.position), yaw=self.yaw, pitch=self.pitch,
                    fov=self.fov, aspect=ASPECT, bounds=bounds, distance=distance, camera_back=back,
                    bounds_source=bounds_info["source"], bounds_info=bounds_info, preserved=preserve, expected=expected, actual=actual, camera=camera)

    @contextmanager
    def visual(self, target, *, actor=False, pose=None):
        motion_type = None
        corpse = bool(actor and self.call("Actor", "IsDead", target))
        if actor and not corpse:
            self.call("Actor", "SetDontMove", target, True)
            self.call("Actor", "EnableAI", target, True)
        elif not actor:
            motion_type = self.call("PO3_SKSEFunctions", "GetMotionType", None, target)
            self.call("ObjectReference", "SetMotionType", target, 4, True)
        lights = []
        try:
            placement = self.place(target, actor=actor, visual=True, pose=pose, preserve=corpse)
            direction = [math.sin(self.yaw), math.cos(self.yaw)]
            light_base = self.row.resolve(LIGHT_BASE)
            light = rows.reference(self.call("ObjectReference", "PlaceAtMe", target, light_base, 1, False, False))
            lights.append(light)
            self.row.spawned.append(light)
            position = [placement["actual"][0] - direction[0] * LIGHT_BACK,
                        placement["actual"][1] - direction[1] * LIGHT_BACK,
                        placement["actual"][2] + placement["bounds"]["Height"] / 2 + LIGHT_HEIGHT]
            self.call("ObjectReference", "SetPosition", light, *position)
            time.sleep(0.3)
            yield placement
        finally:
            for light in lights:
                self.call("ObjectReference", "Disable", light, False)
                self.call("ObjectReference", "Delete", light)
                self.row.spawned.remove(light)
            if actor and not corpse:
                self.call("Actor", "SetDontMove", target, False)
            elif motion_type is not None:
                self.call("ObjectReference", "SetMotionType", target, motion_type, True)
            self.pitch, self.fov = 0.0, FOV
            self.view()

    def capture(self, capture, label):
        from PIL import Image, ImageStat
        self.row.until("screen fade did not close", lambda: "Fader Menu" not in self.row.menus(), timeout=30)
        for attempt in range(2):
            path = capture(label if attempt == 0 else label + "-retry")
            with Image.open(path) as image:
                brightness = ImageStat.Stat(image.convert("L")).mean[0]
            self.row.samples.append(dict(kind="frame-brightness", frame=str(path), mean=brightness, minimum=5.0, attempt=attempt + 1))
            if brightness >= 5.0:
                return path
            if attempt == 0:
                time.sleep(0.5)
        raise HarnessFault(f"Rendered frame remained dark after two captures: {path}, mean={brightness:.3f}")

    @contextmanager
    def hidden_hud(self):
        visible = self.row.gfx("get", "_root._visible", "HUD Menu")
        if not isinstance(visible, bool):
            raise RuntimeError("HUD visibility could not be read")
        self.row.gfx("set", "_root._visible", "HUD Menu", value=False)
        if self.row.gfx("get", "_root._visible", "HUD Menu") is not False:
            self.row.gfx("set", "_root._visible", "HUD Menu", value=visible)
            raise RuntimeError("The capture HUD did not become hidden")
        try:
            yield
        finally:
            self.row.gfx("set", "_root._visible", "HUD Menu", value=visible)
