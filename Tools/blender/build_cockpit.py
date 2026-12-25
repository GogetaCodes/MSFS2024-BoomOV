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
EYE_X, EYE_FROM_NOSE, EYE_Z = 0.55, 9.3, 0.60  # captain eye point (+X = left seat), just below the visor edge
FLOOR_Z = -0.40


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


def screen_material(name):
    mat = material(
        f"OVT_{name}_Panel",
        (0.005, 0.01, 0.02),
        rough=0.08,
        emissive=(0.05, 0.16, 0.24),
    )
    image_name = f"${name}"
    stale = [image for image in bpy.data.images
             if image.name == image_name or image.name.startswith(f"{image_name}.")]
    for image in stale:
        image.user_clear()
        bpy.data.images.remove(image)
    image = bpy.data.images.new(image_name, 1024, 768, alpha=True)
    image.colorspace_settings.name = "sRGB"
    image.alpha_mode = "STRAIGHT"
    image.generated_color = (0.004, 0.009, 0.014, 1.0)
    texture_root = Path(bpy.path.abspath("//textures"))
    texture_root.mkdir(parents=True, exist_ok=True)
    image.filepath_raw = str(texture_root / f"{name}.png")
    image.file_format = "PNG"
    image.save()
    mat.msfs_base_color_texture = image
    if hasattr(mat, "msfs_emissive_texture"):
        mat.msfs_emissive_texture = image
    return mat


def box(coll, name, center, size, mat, parent=None, tilt=0.0):
    bm = bmesh.new()
    af.add_box(bm, (0, 0, 0), size)
    bevel = min(min(size) * 0.28, 0.025)
    if bevel > 0.001:
        bmesh.ops.bevel(
            bm, geom=list(bm.edges), offset=bevel, segments=3,
            affect="EDGES", profile=0.5
        )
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
            face.material_index = 1 if af.in_visor(s_mid, ang) else 0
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


def add_cylinder(coll, name, center, radius, depth, mat, vertices=16, parent=None):
    bm = bmesh.new()
    af.add_cylinder(bm, Vector(center) - Vector((0, 0, depth / 2)),
                    Vector(center) + Vector((0, 0, depth / 2)), radius, vertices)
    obj = af.finish(coll, name, bm, origin=center, parent=parent)
    obj.data.materials.append(mat)
    return obj


def add_knob(coll, name, center, radius, mat, pointer_mat, parent=None):
    body = add_cylinder(coll, name, center, radius, 0.035, mat, parent=parent)
    box(coll, f"{name}_index", (center[0], center[1] - radius * 0.55, center[2] + 0.02),
        (radius * 0.18, radius * 0.35, 0.012), pointer_mat, parent=body)
    return body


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


def animate_rotation(obj, track, degrees=90):
    base = Quaternion(obj["rest_quat"])
    action = bpy.data.actions.new(f"{track}__{obj.name}")
    for frame, angle in ((0, 0), (100, degrees)):
        quaternion = base @ Quaternion((0, 0, 1), math.radians(angle))
        for index, value in enumerate(quaternion):
            curve = action.fcurves.find("rotation_quaternion", index=index) or action.fcurves.new(
                "rotation_quaternion", index=index, action_group="Object Transforms")
            curve.keyframe_points.insert(frame, value, options={"FAST"}).interpolation = "LINEAR"
    data = obj.animation_data or obj.animation_data_create()
    nla = data.nla_tracks.new()
    nla.name = track
    nla.strips.new(track, 0, action)


def main():
    coll = reset()
    trim = material("OVT_CockpitTrim", (0.075, 0.085, 0.10), rough=0.58)
    panel = material("OVT_CockpitPanel", (0.025, 0.030, 0.035), rough=0.42)
    fabric = material("OVT_SeatFabric", (0.24, 0.19, 0.15), rough=0.72)
    metal = material("OVT_CockpitMetal", (0.48, 0.40, 0.26), rough=0.28, metallic=0.9)
    screen = material("OVT_Screen", (0.02, 0.03, 0.05), rough=0.1, emissive=(0.05, 0.12, 0.22))
    control = material("OVT_Control", (0.035, 0.040, 0.045), rough=0.38)
    accent = material("OVT_ControlAccent", (0.62, 0.50, 0.28), rough=0.26, metallic=0.70)
    glass = material("OVT_Windshield", (0.6, 0.7, 0.75), rough=0.05, alpha=0.15, kind="msfs_glass")

    build_shell(coll, trim, glass)
    eye_y = y_at(EYE_FROM_NOSE)

    box(coll, "cockpit_floor", (0, eye_y + 0.4, FLOOR_Z), (1.8, 3.8, 0.05), trim)
    for side, label in ((+1, "L"), (-1, "R")):
        box(coll, f"cockpit_sidewall_{label}", (side * 1.08, eye_y + 0.15, 0.20),
            (0.08, 3.15, 1.45), trim, tilt=side * 3)
        box(coll, f"cockpit_sidewall_trim_{label}", (side * 1.01, eye_y + 0.18, 0.27),
            (0.045, 2.70, 0.08), metal)
    box(coll, "glareshield", (0, eye_y - 1.0, EYE_Z + 0.22), (1.9, 0.45, 0.08), panel)
    box(coll, "main_panel", (0, eye_y - 0.95, EYE_Z - 0.55), (1.8, 0.06, 0.7), panel, tilt=-12)
    box(coll, "autopilot_panel", (0, eye_y - 0.80, EYE_Z - 0.24), (1.25, 0.08, 0.11), panel)
    box(coll, "center_annunciator", (0, eye_y - 0.88, EYE_Z - 0.08), (0.34, 0.015, 0.055), screen)
    # Original five-surface display architecture. The layout is projected because the
    # production flight-deck geometry has not been published.
    screens = (
        ("SCREEN_PFD_L", 0.64, 0.40, 0.26),
        ("SCREEN_EICAS", 0.20, 0.20, 0.30),
        ("SCREEN_MFD", -0.14, 0.34, 0.26),
        ("SCREEN_PFD_R", -0.64, 0.40, 0.26),
    )
    for name, x, w, h in screens:
        box(coll, f"{name}_bezel", (x, eye_y - 0.90, EYE_Z - 0.50),
            (w + 0.035, 0.025, h + 0.035), control, tilt=-12)
        box(coll, name, (x, eye_y - 0.89, EYE_Z - 0.50), (w, 0.01, h),
            screen_material(name), tilt=-12)
    box(coll, "SCREEN_FCU", (0, eye_y - 0.875, EYE_Z - 0.21),
        (1.08, 0.012, 0.075), screen_material("SCREEN_FCU"), tilt=-12)
    box(coll, "SCREEN_TOUCH_C", (0, eye_y - 0.68, FLOOR_Z + 0.78),
        (0.28, 0.01, 0.22), screen_material("SCREEN_TOUCH_C"), tilt=-50)
    box(coll, "SCREEN_TAXI_VISION", (0, eye_y - 0.93, EYE_Z - 0.82),
        (0.42, 0.012, 0.18), screen_material("SCREEN_TAXI_VISION"), tilt=-12)
    box(coll, "SCREEN_TOUCH_AUX_L", (0.20, eye_y - 0.66, FLOOR_Z + 0.48),
        (0.16, 0.01, 0.13), screen, tilt=-50)
    box(coll, "SCREEN_TOUCH_AUX_R", (-0.20, eye_y - 0.66, FLOOR_Z + 0.48),
        (0.16, 0.01, 0.13), screen, tilt=-50)
    box(coll, "pedestal", (0, eye_y - 0.2, FLOOR_Z + 0.35), (0.36, 1.0, 0.7), panel)
    box(coll, "pedestal_face", (0, eye_y - 0.35, FLOOR_Z + 0.46), (0.32, 0.72, 0.54), control)
    box(coll, "overhead_panel", (0, eye_y - 0.1, 0.95), (1.25, 1.1, 0.05), panel, tilt=8)

    for n, x in enumerate((0.09, 0.03, -0.03, -0.09), start=1):
        lever = build_lever(coll, f"LEVER_THROTTLE_{n}", Vector((x, eye_y - 0.25, FLOOR_Z + 0.71)), metal)
        animate_lever(lever, f"LEVER_THROTTLE_{n}")
        add_knob(coll, f"FUEL_MASTER_{n}", (x, eye_y - 0.45, FLOOR_Z + 0.55), 0.018, control, accent)

    for name, x, z in (
        ("LEVER_FLAPS", 0.24, FLOOR_Z + 0.50),
        ("LEVER_SPEEDBRAKE", -0.24, FLOOR_Z + 0.50),
        ("LEVER_GEAR", 0.24, FLOOR_Z + 0.78),
        ("LEVER_PARKING_BRAKE", -0.24, FLOOR_Z + 0.78),
    ):
        lever = build_lever(coll, name, Vector((x, eye_y - 0.12, z)), metal)
        animate_lever(lever, name)

    fcu_controls = (
        ("FCU_SPEED", 0.46), ("FCU_HEADING", 0.17),
        ("FCU_ALTITUDE", -0.17), ("FCU_VERTICAL_SPEED", -0.46),
    )
    for name, x in fcu_controls:
        knob = add_knob(coll, name, (x, eye_y - 0.76, EYE_Z - 0.21), 0.035, control, accent)
        animate_rotation(knob, name)
        box(coll, f"{name}_MODE", (x, eye_y - 0.78, EYE_Z - 0.29),
            (0.055, 0.015, 0.018), accent)
    taxi_vision_enable = add_knob(
        coll, "TAXI_VISION_ENABLE", (0.0, eye_y - 0.76, EYE_Z - 0.34),
        0.024, control, accent)
    animate_rotation(taxi_vision_enable, "TAXI_VISION_ENABLE", 20)

    for index, x in enumerate((-0.72, -0.48, -0.24, 0.24, 0.48, 0.72), start=1):
        box(coll, f"glareshield_button_{index:02d}", (x, eye_y - 1.16, EYE_Z - 0.13),
            (0.08, 0.025, 0.026), control)
    for side, label in ((+1, "L"), (-1, "R")):
        box(coll, f"kick_panel_{label}", (side * 0.93, eye_y - 0.55, FLOOR_Z + 0.16),
            (0.11, 0.70, 0.30), panel)
        box(coll, f"console_handle_{label}", (side * 0.91, eye_y + 0.34, FLOOR_Z + 0.72),
            (0.035, 0.50, 0.035), metal)

    overhead_zones = (
        ("SYSTEMS_ELECTRICAL", 0.45, 0.30),
        ("SYSTEMS_FUEL", 0.15, 0.30),
        ("SYSTEMS_HYDRAULIC", -0.15, 0.30),
        ("SYSTEMS_AIR", -0.45, 0.30),
        ("SYSTEMS_ICE", 0.45, -0.05),
        ("SYSTEMS_LIGHTS", 0.15, -0.05),
        ("SYSTEMS_ENGINE", -0.15, -0.05),
        ("SYSTEMS_PRESSURIZATION", -0.45, -0.05),
    )
    for zone, x, y_offset in overhead_zones:
        box(coll, zone, (x, eye_y + y_offset, 0.985), (0.24, 0.18, 0.012), control)
        for index, dx in enumerate((-0.075, 0.0, 0.075), start=1):
            switch = add_cylinder(
                coll, f"{zone}_SWITCH_{index}", (x + dx, eye_y + y_offset, 1.005),
                0.012, 0.025, accent, vertices=12)
            animate_rotation(switch, f"{zone}_SWITCH_{index}", 20)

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
        animate_rotation(stick, f"SIDESTICK_{label}_ROLL", 30)
        for i, dx in enumerate((-0.1, 0.1), start=1):
            pedal = box(coll, f"RUDDER_PEDAL_{label}_{i}",
                        (x + dx, eye_y - 0.9, FLOOR_Z + 0.15), (0.08, 0.04, 0.22), metal)
            animate_lever(pedal, f"RUDDER_PEDAL_{label}_{i}")
        for index, y_offset in enumerate((-0.15, 0.05, 0.25), start=1):
            add_knob(coll, f"CONSOLE_{label}_RADIO_{index}",
                     (side * 0.82, eye_y + y_offset, FLOOR_Z + 0.72), 0.025, control, accent)
        box(coll, f"CONSOLE_{label}_CHART", (side * 0.82, eye_y + 0.48, FLOOR_Z + 0.55),
            (0.13, 0.25, 0.01), screen)
        box(coll, f"CEILING_MAP_LIGHT_{label}", (side * 0.55, eye_y - 0.05, 0.92),
            (0.12, 0.22, 0.05), control)

    for side in (-1, 1):
        box(coll, f"WINDSHIELD_MULLION_{side}", (side * 0.62, eye_y - 1.02, 0.78),
            (0.045, 0.06, 0.95), trim, tilt=-12)
        box(coll, f"COCKPIT_GRAB_HANDLE_{side}", (side * 1.03, eye_y + 0.45, 0.25),
            (0.035, 0.45, 0.035), metal)

    eye = bpy.data.objects.new("EYEPOINT_CAPTAIN", None)
    eye.empty_display_size = 0.1
    eye.location = (EYE_X, eye_y, EYE_Z)
    coll.objects.link(eye)
    taxi_camera = bpy.data.objects.new("CAMERA_TAXI_VISION", None)
    taxi_camera.empty_display_size = 0.15
    taxi_camera.location = (0, -af.L / 2 + 0.75, af.R * 0.35)
    coll.objects.link(taxi_camera)

    import build_cabin
    build_cabin = importlib.reload(build_cabin)
    cabin_seats = build_cabin.build(coll)

    meshes = [o for o in coll.all_objects if o.type == "MESH"]
    print(
        f"COCKPIT meshes={len(meshes)} eye={tuple(round(v, 2) for v in eye.location)} "
        f"taxi_camera={tuple(round(v, 2) for v in taxi_camera.location)} "
        f"cabin_seats={cabin_seats}")
    if bpy.data.filepath:
        bpy.ops.wm.save_mainfile()


if __name__ == "__main__":
    main()
