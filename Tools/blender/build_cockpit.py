"""Build a starter flight deck (interior model) for the Overture.

Run after build_airframe.py (live or headless, same as the other scripts).

This is a first-pass cockpit: correct volume, seating, eye point and named
display/lever nodes for later avionics work. Boom has not published the flight
deck layout; sidestick controllers are a confirmed project design decision and
the four large displays are a creative choice.
Screen objects are named SCREEN_* so panel.cfg/instrument work can target them.
"""
import importlib
import math
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils import Quaternion, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_airframe as af  # noqa: E402

af = importlib.reload(af)

COLLECTION = "Overture_Cockpit"
SHELL_FROM, SHELL_TO = 6.6, 11.5  # metres from the nose
EYE_X, EYE_FROM_NOSE, EYE_Z = 0.55, 9.3, 0.25  # captain eye point (+X = left seat)
FLOOR_Z = -0.75


def y_at(metres_from_nose):
    return metres_from_nose - af.L / 2


def reset():
    old = bpy.data.collections.get(COLLECTION)
    if old:
        for obj in list(old.all_objects):
            bpy.data.objects.remove(obj, do_unlink=True)
        bpy.data.collections.remove(old)
    coll = bpy.data.collections.new(COLLECTION)
    bpy.context.scene.collection.children.link(coll)
    return coll


def material(name, color, rough=0.6, metallic=0.0, emissive=None, alpha=None, kind="msfs_standard"):
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    mat.use_nodes = True
    mat.msfs_material_type = kind
    mat.msfs_base_color_factor = (*color, 1.0 if alpha is None else alpha)
    mat.msfs_roughness_factor = rough
    mat.msfs_metallic_factor = metallic
    if emissive:
        mat.msfs_emissive_factor = emissive
        mat.msfs_emissive_scale = 1.0
    if alpha is not None:
        mat.msfs_alpha_mode = "BLEND"
    return mat


def box(coll, name, center, size, mat, parent=None, tilt=0.0):
    bm = bmesh.new()
    af.add_box(bm, (0, 0, 0), size)
    if tilt:
        bmesh.ops.rotate(bm, verts=bm.verts, matrix=Quaternion((1, 0, 0), math.radians(tilt)).to_matrix())
    bmesh.ops.translate(bm, verts=bm.verts, vec=Vector(center))
    obj = af.finish(coll, name, bm, origin=center, parent=parent)
    obj.data.materials.append(mat)
    return obj


def build_shell(coll, paint, glass, rings=26, segments=48):
    """Inward-facing skin so the one-sided exterior is not see-through from inside."""
    bm = bmesh.new()
    stations = [SHELL_FROM + (SHELL_TO - SHELL_FROM) * i / (rings - 1) for i in range(rings)]
    grid = []
    for s in stations:
        t = s / af.L
        r = af.radius(t) - 0.05
        zc = af.center_z(t)
        grid.append([bm.verts.new((r * math.cos(a), y_at(s), zc + r * math.sin(a)))
                     for a in (2 * math.pi * k / segments for k in range(segments))])
    for i, (a, b) in enumerate(zip(grid, grid[1:])):
        s_mid = (stations[i] + stations[i + 1]) / 2
        for k in range(segments):
            n = (k + 1) % segments
            face = bm.faces.new((a[k], a[n], b[n], b[k]))  # wound to face inward
            centre = face.calc_center_median()
            ang = abs(math.atan2(-centre.x, centre.z - af.center_z(s_mid / af.L)))
            windshield = 7.0 < s_mid < 8.6 and 0.25 < ang < 1.0 and not 0.60 < ang < 0.64
            face.material_index = 1 if windshield else 0
    bm.faces.new(list(reversed(grid[0])))  # forward bulkhead, facing aft into the flight deck
    bm.faces.new(grid[-1])  # aft bulkhead, facing forward into the flight deck
    shell = af.finish(coll, "cockpit_shell", bm, recalc=False)
    shell.data.materials.append(paint)
    shell.data.materials.append(glass)


def build_lever(coll, name, pivot, mat):
    bm = bmesh.new()
    af.add_cylinder(bm, pivot, pivot + Vector((0, 0, 0.22)), 0.012)
    af.add_box(bm, pivot + Vector((0, 0, 0.24)), (0.03, 0.05, 0.04))
    lever = af.finish(coll, name, bm, origin=pivot)
    lever.data.materials.append(mat)
    return lever


def animate_lever(obj, track):
    """0 = idle (lever aft), 100 = full (lever forward); positive X rotation tips the top forward."""
    base = Quaternion(obj["rest_quat"])
    action = bpy.data.actions.new(f"{track}__{obj.name}")
    for frame, deg in ((0, -20), (100, 25)):
        q = base @ Quaternion((1, 0, 0), math.radians(deg))
        for i, value in enumerate(q):
            fc = action.fcurves.find("rotation_quaternion", index=i) or action.fcurves.new(
                "rotation_quaternion", index=i, action_group="Object Transforms")
            fc.keyframe_points.insert(frame, value, options={"FAST"}).interpolation = "LINEAR"
    data = obj.animation_data or obj.animation_data_create()
    nla = data.nla_tracks.new()
    nla.name = track
    nla.strips.new(track, 0, action)


def main():
    coll = reset()
    trim = material("OVT_CockpitTrim", (0.22, 0.23, 0.25), rough=0.7)
    panel = material("OVT_CockpitPanel", (0.08, 0.08, 0.09), rough=0.55)
    fabric = material("OVT_SeatFabric", (0.12, 0.14, 0.20), rough=0.9)
    metal = material("OVT_CockpitMetal", (0.55, 0.56, 0.58), rough=0.35, metallic=1.0)
    screen = material("OVT_Screen", (0.02, 0.03, 0.05), rough=0.1, emissive=(0.05, 0.12, 0.22))
    glass = material("OVT_Windshield", (0.6, 0.7, 0.75), rough=0.05, alpha=0.15, kind="msfs_glass")

    build_shell(coll, trim, glass)
    eye_y = y_at(EYE_FROM_NOSE)

    box(coll, "cockpit_floor", (0, eye_y + 0.4, FLOOR_Z), (1.8, 3.8, 0.05), trim)
    box(coll, "glareshield", (0, eye_y - 1.0, EYE_Z - 0.18), (1.9, 0.45, 0.08), panel)
    box(coll, "main_panel", (0, eye_y - 0.95, EYE_Z - 0.55), (1.8, 0.06, 0.7), panel, tilt=-12)
    box(coll, "autopilot_panel", (0, eye_y - 0.80, EYE_Z - 0.24), (0.9, 0.08, 0.07), panel)
    # Display layout follows Boom's published flight-deck render: wide outboard displays,
    # a tall engine display left of centre, a centre MFD, and a touchscreen on the pedestal.
    screens = (
        ("SCREEN_PFD_L", 0.64, 0.40, 0.26),
        ("SCREEN_EICAS", 0.20, 0.20, 0.30),
        ("SCREEN_MFD", -0.14, 0.34, 0.26),
        ("SCREEN_PFD_R", -0.64, 0.40, 0.26),
    )
    for name, x, w, h in screens:
        # Sits proud of the tilted panel face (panel front is ~4 cm aft of its centre at screen height).
        box(coll, name, (x, eye_y - 0.89, EYE_Z - 0.50), (w, 0.01, h), screen, tilt=-12)
    box(coll, "SCREEN_TOUCH_C", (0, eye_y - 0.68, FLOOR_Z + 0.78), (0.28, 0.01, 0.22), screen, tilt=-50)
    box(coll, "pedestal", (0, eye_y - 0.2, FLOOR_Z + 0.35), (0.36, 1.0, 0.7), panel)
    box(coll, "overhead_panel", (0, eye_y - 0.1, 0.95), (1.0, 0.9, 0.05), panel, tilt=8)

    for n, x in enumerate((0.09, 0.03, -0.03, -0.09), start=1):
        lever = build_lever(coll, f"LEVER_THROTTLE_{n}", Vector((x, eye_y - 0.25, FLOOR_Z + 0.71)), metal)
        animate_lever(lever, f"LEVER_THROTTLE_{n}")

    for side, label in ((+1, "L"), (-1, "R")):
        x = side * EYE_X
        seat = box(coll, f"seat_{label}", (x, eye_y + 0.25, FLOOR_Z + 0.45), (0.5, 0.5, 0.12), fabric)
        box(coll, f"seat_{label}_back", (x, eye_y + 0.52, FLOOR_Z + 0.85), (0.5, 0.1, 0.75), fabric,
            parent=seat, tilt=-12)
        box(coll, f"seat_{label}_headrest", (x, eye_y + 0.6, FLOOR_Z + 1.32), (0.3, 0.1, 0.2), fabric, parent=seat)
        for arm in (-1, 1):
            box(coll, f"seat_{label}_armrest_{'in' if arm == -side else 'out'}",
                (x + arm * 0.27, eye_y + 0.2, FLOOR_Z + 0.68), (0.06, 0.4, 0.06), fabric, parent=seat)
        console = box(coll, f"side_console_{label}", (side * 0.82, eye_y - 0.1, FLOOR_Z + 0.35),
                      (0.18, 0.9, 0.7), panel)
        bm = bmesh.new()
        base = Vector((side * 0.82, eye_y - 0.25, FLOOR_Z + 0.70))
        af.add_cylinder(bm, base, base + Vector((0, 0, 0.14)), 0.015)
        af.add_box(bm, base + Vector((0, 0, 0.17)), (0.04, 0.05, 0.09))
        stick = af.finish(coll, f"SIDESTICK_{label}", bm, origin=base, parent=console)
        stick.data.materials.append(panel)
        for i, dx in enumerate((-0.1, 0.1), start=1):
            box(coll, f"rudder_pedal_{label}_{i}", (x + dx, eye_y - 0.9, FLOOR_Z + 0.15), (0.08, 0.04, 0.22), metal)

    eye = bpy.data.objects.new("EYEPOINT_CAPTAIN", None)
    eye.empty_display_size = 0.1
    eye.location = (EYE_X, eye_y, EYE_Z)
    coll.objects.link(eye)

    meshes = [o for o in coll.all_objects if o.type == "MESH"]
    print(f"COCKPIT meshes={len(meshes)} eye={tuple(round(v, 2) for v in eye.location)}")
    if bpy.data.filepath:
        bpy.ops.wm.save_mainfile()


if __name__ == "__main__":
    main()
