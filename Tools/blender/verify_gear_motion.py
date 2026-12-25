import bpy
import importlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_airframe as airframe

airframe = importlib.reload(airframe)


COLLECTION = "Overture_Exterior"
TOLERANCE = 0.05
FAIRING_BOTTOM = airframe.FAIRING_Z - airframe.FAIRING_HALF_HEIGHT


def vertices(objects):
    return [obj.matrix_world @ vertex.co for obj in objects for vertex in obj.data.vertices]


def gear_parts(coll, side):
    root = f"gear_main_{side}"
    return [
        obj
        for obj in coll.all_objects
        if obj.type == "MESH"
        and (
            obj.name == root
            or obj.name.startswith(root + "_bogie")
            or obj.name.startswith(root + "_actuator")
            or obj.name.startswith(root + "_torque_link")
            or obj.name.startswith(root + "_bogie_pitch_link")
            or (obj.name.startswith(root + "_wheel_") and not obj.name.endswith(
                ("_hub", "_tread", "_brake")
            ))
        )
    ]


def minimum_z(objects):
    return min(vertex.z for vertex in vertices(objects))


def main():
    scene = bpy.context.scene
    coll = bpy.data.collections.get(COLLECTION)
    if coll is None:
        raise RuntimeError(f"Collection {COLLECTION!r} is missing")

    scene.frame_set(0)
    for side in ("L", "R"):
        parts = gear_parts(coll, side)
        value = minimum_z(parts)
        print(f"GEAR_VERIFY frame=0 side={side} min_z={value:.4f}")
        if value < FAIRING_BOTTOM - TOLERANCE:
            raise RuntimeError(f"{side} main gear protrudes below the stowed fairing by {FAIRING_BOTTOM - value:.4f} m")

    scene.frame_set(100)
    nose = minimum_z(
        [obj for obj in coll.all_objects if obj.name.startswith("gear_nose_wheel_")
         and obj.type == "MESH" and not obj.name.endswith(("_hub", "_tread", "_brake"))]
    )
    print(f"GEAR_VERIFY frame=100 nose_min_z={nose:.4f}")
    for side in ("L", "R"):
        wheels = [
            obj
            for obj in coll.all_objects
            if obj.name.startswith(f"gear_main_{side}_wheel_") and obj.type == "MESH"
            and not obj.name.endswith(("_hub", "_tread", "_brake"))
        ]
        value = minimum_z(wheels)
        print(f"GEAR_VERIFY frame=100 side={side} wheel_min_z={value:.4f} delta={value - nose:.4f}")
        if abs(value - nose) > TOLERANCE:
            raise RuntimeError(f"{side} wheels do not share the nose ground plane")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        traceback.print_exc()
        raise SystemExit(1)
