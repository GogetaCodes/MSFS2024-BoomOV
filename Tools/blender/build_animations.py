"""Keyframe the exterior animations onto MSFS-named NLA tracks.

Run after build_airframe.py (live or headless, same as the other scripts).

The MSFS 2024 glTF exporter writes one animation per NLA track name, so every
object that takes part in e.g. the nose gear cycle gets a strip on a track named
GEAR_Center. Frame conventions follow the Asobo model behavior templates
(ModelBehaviorDefs/Asobo/Exterior.xml):
  gear              0 = retracted, 100 = extended
  flaps             0 = up, 100 = full
  elevator/aileron/rudder  0..100 with 50 = neutral
  tires, fans, steering    0..360 frames = 0..360 degrees, wrapping
Deflection directions for frames 0/100 are assumptions to verify in the sim.
"""
import math

import bpy
from mathutils import Quaternion

COLLECTION = "Overture_Exterior"

FLAP_DOWN = 30
ELEVON_TRAVEL = 25
RUDDER_TRAVEL = 25
GEAR_RETRACT = 90
DOOR_OPEN = 90
DOOR_OPEN_FRAME = 25  # doors open before the strut moves


def rest(obj):
    return Quaternion(obj["rest_quat"])


def keys(obj, track, axis, frames):
    """frames: [(frame, degrees about the object's local axis relative to rest)]."""
    base = rest(obj)
    obj.rotation_mode = "QUATERNION"
    action = bpy.data.actions.new(f"{track}__{obj.name}")
    for frame, degrees in frames:
        q = base @ Quaternion(axis, math.radians(degrees))
        for i, value in enumerate(q):
            fcurve = action.fcurves.find("rotation_quaternion", index=i) or action.fcurves.new(
                "rotation_quaternion", index=i, action_group="Object Transforms")
            fcurve.keyframe_points.insert(frame, value, options={"FAST"}).interpolation = "LINEAR"
    data = obj.animation_data or obj.animation_data_create()
    nla = data.nla_tracks.new()
    nla.name = track
    nla.strips.new(track, int(frames[0][0]), action)


def spin(obj, track, axis, sign=1):
    # Key every 45 degrees so quaternion interpolation stays uniform over a full turn.
    keys(obj, track, axis, [(f, sign * f) for f in range(0, 361, 45)])


def slide(obj, track, distance, axis):
    base = tuple(obj.location)
    action = bpy.data.actions.new(f"{track}__{obj.name}")
    for frame, factor in ((0, 0.0), (100, 1.0)):
        for index, value in enumerate(base):
            end = base[index] + axis[index] * distance
            curve = action.fcurves.find("location", index=index) or action.fcurves.new(
                "location", index=index, action_group="Object Transforms")
            curve.keyframe_points.insert(
                frame, value if factor == 0 else end, options={"FAST"}
            ).interpolation = "LINEAR"
    data = obj.animation_data or obj.animation_data_create()
    nla = data.nla_tracks.new()
    nla.name = track
    nla.strips.new(track, 0, action)

def reset(objects):
    for obj in objects:
        if obj.animation_data:
            obj.animation_data_clear()
        if "rest_quat" in obj:
            obj.rotation_mode = "QUATERNION"
            obj.rotation_quaternion = rest(obj)
    for action in [a for a in bpy.data.actions if "__" in a.name and a.users == 0]:
        bpy.data.actions.remove(action)


def gear_cycle(angle):
    """Retracted at 0, doors open by DOOR_OPEN_FRAME, extended at 100."""
    return [(0, angle), (DOOR_OPEN_FRAME, angle), (100, 0)]


def door_cycle(angle):
    return [(0, 0), (DOOR_OPEN_FRAME, angle), (100, angle)]


def main():
    coll = bpy.data.collections.get(COLLECTION)
    if coll is None:
        raise SystemExit(f"Collection '{COLLECTION}' not found; run build_airframe.py first.")
    o = {obj.name: obj for obj in coll.all_objects}
    reset(o.values())

    x, y, z = (1, 0, 0), (0, 1, 0), (0, 0, 1)
    for side in ("L", "R"):
        # Hinge frames point +X on both wings: positive rotation raises the trailing edge.
        keys(o[f"flap_{side}"], f"HANDLING_Flaps_{side}", x, [(0, 0), (100, -FLAP_DOWN)])
        keys(o[f"elevon_in_{side}"], "HANDLING_Elevator", x,
             [(0, -ELEVON_TRAVEL), (50, 0), (100, ELEVON_TRAVEL)])
        keys(o[f"elevon_out_{side}"], f"HANDLING_Aileron_{side}", x,
             [(0, -ELEVON_TRAVEL), (50, 0), (100, ELEVON_TRAVEL)])
    keys(o["rudder"], "HANDLING_Rudder", x, [(0, -RUDDER_TRAVEL), (50, 0), (100, RUDDER_TRAVEL)])
    for side in ("L", "R"):
        keys(o[f"spoiler_{side}"], "HANDLING_Spoilers", x,
             [(0, 0), (100, 45)])
        slide(o[f"slat_{side}"], f"HANDLING_Slat_{side}", -0.45, y)

    for name in (
        "door_passenger_L_1", "door_passenger_L_2", "door_service_L",
    ):
        keys(o[name], f"DOOR_{name}", z, [(0, 0), (100, -90)])
    for name in ("door_cargo_R_1", "door_cargo_R_2"):
        keys(o[name], f"DOOR_{name}", z, [(0, 0), (100, 90)])
    for number in range(1, 5):
        slide(o[f"reverser_{number}"], f"ENGINE_Reverser_{number}", 0.75, y)

    # Nose gear folds aft (+X); mains fold forward (-X) from the wing-root pivot.
    keys(o["gear_nose"], "GEAR_Center", x, gear_cycle(GEAR_RETRACT))
    keys(o["gear_nose_door_L"], "GEAR_Center", y, door_cycle(-DOOR_OPEN))
    keys(o["gear_nose_door_R"], "GEAR_Center", y, door_cycle(DOOR_OPEN))
    spin(o["gear_nose_steer"], "GEAR_Steering", z)
    for side, sign, track in (("L", 1, "GEAR_Left"), ("R", -1, "GEAR_Right")):
        keys(o[f"gear_main_{side}"], track, x, gear_cycle(-GEAR_RETRACT))
        keys(
            o[f"gear_main_{side}_bogie"],
            track,
            x,
            [(0, GEAR_RETRACT), (DOOR_OPEN_FRAME, GEAR_RETRACT), (100, 0)],
        )
        keys(o[f"gear_main_{side}_door"], track, y, door_cycle(-sign * DOOR_OPEN))

    for name, obj in o.items():
        if name.startswith("gear_nose_wheel_") and not name.endswith(("_hub", "_tread", "_brake")):
            spin(obj, "GEAR_Center_Tire", x)
        elif name.startswith("gear_main_L_wheel_") and not name.endswith(("_hub", "_tread", "_brake")):
            spin(obj, "GEAR_Left_Tire", x)
        elif name.startswith("gear_main_R_wheel_") and not name.endswith(("_hub", "_tread", "_brake")):
            spin(obj, "GEAR_Right_Tire", x)
        elif name.startswith("ENGINE_Turbine_"):
            spin(obj, name, y)

    tracks = sorted({t.name for obj in o.values() if obj.animation_data for t in obj.animation_data.nla_tracks})
    print(f"ANIMATIONS {len(tracks)} tracks: {', '.join(tracks)}")

    scene = bpy.context.scene
    scene.frame_start, scene.frame_end = 0, 360
    scene.frame_set(100)  # gear down for viewing; every track plays on the same timeline in Blender
    if bpy.data.filepath:
        bpy.ops.wm.save_mainfile()


if __name__ == "__main__":
    main()
