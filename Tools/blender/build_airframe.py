"""Build the Overture exterior airframe in the open .blend file.

Run inside Blender (live):
    bpy.ops.script.python_file_run(filepath=r"<repo>\\Tools\\blender\\build_airframe.py")
or headless:
    blender -b <file.blend> --python Tools/blender/build_airframe.py

Only overall length, wingspan and height are public (Data/aircraft-profile.json).
Every station, planform, mechanism and size ratio below is an estimate to be
refined against reference imagery. Object names are the node names used by the
model behaviors and animations, so keep them stable.

Conventions: nose points to -Y, +X is the left wing, +Z is up. Moving parts have
their origin on their pivot/hinge and store their rest rotation in
obj["rest_quat"] for build_animations.py.
"""
import json
import math
from pathlib import Path

import bmesh
import bpy
from mathutils import Matrix, Quaternion, Vector

FT = 0.3048
PROFILE = Path(__file__).resolve().parents[2] / "Data" / "aircraft-profile.json"
COLLECTION = "Overture_Exterior"
LEGACY_COLLECTIONS = ("Overture_Blockout",)

targets = json.loads(PROFILE.read_text(encoding="utf-8"))["targets"]
L = targets["length_ft"]["value"] * FT
SPAN = targets["wingspan_ft"]["value"] * FT
H = targets["height_ft"]["value"] * FT
HALF = SPAN / 2

# --- Estimated shape parameters (stations are fractions of L from the nose) ---
R = 10 * FT / 2  # matches fuselage_diameter in flight_model.cfg
NOSE_FRACTION = 0.28
TAIL_FRACTION = 0.20
WING_Z = -0.5 * R
WING_LE = [(0.0, 0.40), (0.45, 0.62), (1.0, 0.78)]  # (fraction of semispan, station)
WING_TE = [(0.0, 0.88), (1.0, 0.86)]
WING_THICKNESS = 0.03  # thickness/chord
HINGE_FROM_TE = 1.6  # metres
# Trailing-edge surfaces per side, as fractions of semispan. Gaps sit over the nacelles.
SURFACES = (("flap", 0.0, 0.29), ("elevon_in", 0.31, 0.51), ("elevon_out", 0.53, 1.0))
WING_STATIONS = (0.0, 0.2, 0.29, 0.31, 0.45, 0.51, 0.53, 0.7, 1.0)

FIN_ROOT = (0.76, 0.99, 0.175)  # LE station, TE station, half thickness
FIN_TIP = (0.94, 1.0, 0.06)
FIN_HINGE = 0.78  # fraction of fin chord

NACELLE_SPAN = (0.52, 0.30)  # outboard, inboard as fraction of semispan
NACELLE_LEN, NACELLE_R = 8.5, 1.15
# Lathe profile (axial distance from inlet, radius) and the material slot of each segment:
# 0 = outer paint, 1 = internal duct, 2 = bare metal.
NACELLE_PROFILE = (
    (1.40, 0.92), (0.30, 0.90), (0.00, 0.93), (0.05, 1.00), (0.60, 1.10),
    (3.50, 1.15), (6.50, 1.10), (8.50, 0.92), (8.50, 0.86), (7.60, 0.80),
)
NACELLE_SEGMENT_SLOTS = (1, 1, 2, 2, 0, 0, 0, 2, 1)
FAN_STATION, FAN_BLADES = 1.42, 18

GROUND_CLEARANCE = 1.2
WHEEL_R, WHEEL_W = 0.60, 0.40
NOSE_WHEEL_R, NOSE_WHEEL_W = 0.50, 0.30
NOSE_GEAR_T = 0.17
MAIN_GEAR_T, MAIN_GEAR_X = 0.60, 3.4
FAIRING_CENTER_Z, FAIRING_RADII = -1.25, (2.0, 4.0, 0.6)  # belly fairing over the stowed mains


# --- Shape functions ----------------------------------------------------------

def station_y(t):
    return t * L - L / 2


def radius(t):
    if t < NOSE_FRACTION:
        u = t / NOSE_FRACTION
        return R * (1 - (1 - u) ** 2)
    if t > 1 - TAIL_FRACTION:
        u = (t - (1 - TAIL_FRACTION)) / TAIL_FRACTION
        return R * (1 - 0.65 * u ** 1.5)
    return R


def center_z(t):
    if t > 1 - TAIL_FRACTION:
        return 0.6 * R * (t - (1 - TAIL_FRACTION)) / TAIL_FRACTION
    return 0.0


def interp(table, f):
    for (f0, s0), (f1, s1) in zip(table, table[1:]):
        if f0 <= f <= f1:
            return s0 + (s1 - s0) * (f - f0) / (f1 - f0)
    return table[-1][1]


def wing_section(f):
    le = station_y(interp(WING_LE, f))
    te = station_y(interp(WING_TE, f))
    return le, te, (te - le) * WING_THICKNESS / 2


def wing_profile(f):
    """Diamond section split at the hinge line: le, mid, hinge, te, half-thickness, hinge half-thickness."""
    le, te, th = wing_section(f)
    mid = le + 0.45 * (te - le)
    hinge = te - HINGE_FROM_TE
    return le, mid, hinge, te, th, th * (te - hinge) / (te - mid)


# --- Mesh helpers ---------------------------------------------------------------

def frame(origin, x_axis, aft=Vector((0.0, 1.0, 0.0))):
    """Right-handed frame with X along a hinge axis and Y pointing aft."""
    x = Vector(x_axis).normalized()
    y = (aft - x * aft.dot(x)).normalized()
    m = Matrix((x, y, x.cross(y))).transposed().to_4x4()
    m.translation = Vector(origin)
    return m


def finish(coll, name, bm, origin=None, matrix=None, parent=None, recalc=True):
    if recalc:
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    if matrix is None:
        matrix = Matrix.Translation(Vector(origin or (0, 0, 0)))
    bmesh.ops.transform(bm, matrix=matrix.inverted(), verts=bm.verts)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    # Smooth curved skins; keep edges sharper than 35 degrees (wing edges, tire sidewalls, caps).
    mesh.shade_smooth()
    mesh.set_sharp_from_angle(angle=math.radians(35))
    obj = bpy.data.objects.new(name, mesh)
    coll.objects.link(obj)
    obj.rotation_mode = "QUATERNION"
    obj.matrix_world = matrix
    if parent is not None:
        obj.parent = parent
        obj.matrix_world = matrix
    obj["rest_quat"] = list(obj.matrix_basis.to_quaternion())
    return obj


def loft(bm, sections):
    n = len(sections[0])
    for a, b in zip(sections, sections[1:]):
        for k in range(n):
            m = (k + 1) % n
            bm.faces.new((a[k], a[m], b[m], b[k]))
    bm.faces.new(sections[0])
    bm.faces.new(list(reversed(sections[-1])))


def lathe(bm, profile, center, segments=32, slots=None):
    """Revolve (axial, radius) points around an axis parallel to Y. Faces point outward
    where the profile runs aft and inward where it runs forward."""
    angles = [2 * math.pi * k / segments for k in range(segments)]
    rings = [
        [bm.verts.new((center.x + r * math.cos(a), center.y + s, center.z + r * math.sin(a))) for a in angles]
        for s, r in profile
    ]
    for i, (a, b) in enumerate(zip(rings, rings[1:])):
        for k in range(segments):
            m = (k + 1) % segments
            face = bm.faces.new((a[k], b[k], b[m], a[m]))
            if slots:
                face.material_index = slots[i]


def add_cylinder(bm, p0, p1, r, segments=16):
    p0, p1 = Vector(p0), Vector(p1)
    d = p1 - p0
    verts = bmesh.ops.create_cone(
        bm, cap_ends=True, segments=segments, radius1=r, radius2=r, depth=d.length
    )["verts"]
    rot = Vector((0, 0, 1)).rotation_difference(d.normalized()).to_matrix()
    bmesh.ops.rotate(bm, verts=verts, matrix=rot)
    bmesh.ops.translate(bm, verts=verts, vec=(p0 + p1) / 2)


def add_box(bm, center, size):
    verts = bmesh.ops.create_cube(bm, size=1.0)["verts"]
    bmesh.ops.scale(bm, vec=Vector(size), verts=verts)
    bmesh.ops.translate(bm, vec=Vector(center), verts=verts)


# --- Collection -----------------------------------------------------------------

def reset_collection():
    for name in (COLLECTION, *LEGACY_COLLECTIONS):
        old = bpy.data.collections.get(name)
        if old:
            for obj in list(old.all_objects):
                bpy.data.objects.remove(obj, do_unlink=True)
            bpy.data.collections.remove(old)
    cube = bpy.data.objects.get("Cube")
    if cube and cube.type == "MESH" and len(cube.data.vertices) == 8:
        bpy.data.objects.remove(cube, do_unlink=True)
    for mesh in [m for m in bpy.data.meshes if m.users == 0]:
        bpy.data.meshes.remove(mesh)
    coll = bpy.data.collections.new(COLLECTION)
    bpy.context.scene.collection.children.link(coll)
    return coll


# --- Fuselage, wing, fin ----------------------------------------------------------

def build_fuselage(coll, segments=32, rings=48):
    bm = bmesh.new()
    tip = bm.verts.new((0, station_y(0), center_z(0)))
    prev = None
    for i in range(1, rings + 1):
        t = i / rings
        r, zc, y = radius(t), center_z(t), station_y(t)
        ring = [
            bm.verts.new((r * math.cos(a), y, zc + r * math.sin(a)))
            for a in (2 * math.pi * k / segments for k in range(segments))
        ]
        for k in range(segments):
            n = (k + 1) % segments
            if prev is None:
                bm.faces.new((tip, ring[k], ring[n]))
            else:
                bm.faces.new((prev[k], ring[k], ring[n], prev[n]))
        prev = ring
    bm.faces.new(list(reversed(prev)))
    return finish(coll, "fuselage", bm)


def build_wing(coll, side, label):
    bm = bmesh.new()
    sections = []
    for f in WING_STATIONS:
        x = side * f * HALF
        le, mid, hinge, _, th, th_h = wing_profile(f)
        sections.append([
            bm.verts.new(v)
            for v in ((x, le, WING_Z), (x, mid, WING_Z + th), (x, hinge, WING_Z + th_h),
                      (x, hinge, WING_Z - th_h), (x, mid, WING_Z - th))
        ])
    loft(bm, sections)
    finish(coll, f"wing_{label}", bm)

    for name, f0, f1 in SURFACES:
        bm = bmesh.new()
        sections, hinge_points = [], []
        for f in (f0, f1):
            x = side * f * HALF
            _, _, hinge, te, _, th_h = wing_profile(f)
            sections.append([
                bm.verts.new(v)
                for v in ((x, hinge, WING_Z + th_h), (x, te, WING_Z), (x, hinge, WING_Z - th_h))
            ])
            hinge_points.append(Vector((x, hinge, WING_Z)))
        loft(bm, sections)
        # Hinge axis always points to +X, so a positive rotation raises the trailing edge on both wings.
        axis = (hinge_points[1] - hinge_points[0]) * side
        finish(coll, f"{name}_{label}", bm, matrix=frame((hinge_points[0] + hinge_points[1]) / 2, axis))


def build_fin(coll, ground_z):
    z_root = center_z(0.85) + radius(0.85) * 0.8
    z_tip = ground_z + H
    fin_bm, rudder_bm = bmesh.new(), bmesh.new()
    fin_sections, rudder_sections, hinge_points = [], [], []
    for z, (le_t, te_t, th) in ((z_root, FIN_ROOT), (z_tip, FIN_TIP)):
        le, te = station_y(le_t), station_y(te_t)
        mid = le + 0.45 * (te - le)
        hinge = le + FIN_HINGE * (te - le)
        th_h = th * (te - hinge) / (te - mid)
        fin_sections.append([
            fin_bm.verts.new(v)
            for v in ((0, le, z), (th, mid, z), (th_h, hinge, z), (-th_h, hinge, z), (-th, mid, z))
        ])
        rudder_sections.append([
            rudder_bm.verts.new(v) for v in ((th_h, hinge, z), (0, te, z), (-th_h, hinge, z))
        ])
        hinge_points.append(Vector((0, hinge, z)))
    loft(fin_bm, fin_sections)
    loft(rudder_bm, rudder_sections)
    finish(coll, "fin", fin_bm)
    axis = hinge_points[1] - hinge_points[0]
    finish(coll, "rudder", rudder_bm, matrix=frame((hinge_points[0] + hinge_points[1]) / 2, axis))
    return z_tip


# --- Engines ----------------------------------------------------------------------

def build_engines(coll):
    """Engines numbered 1-4 from left outboard to right outboard. Returns lowest nacelle z."""
    placements = [(+1, NACELLE_SPAN[0]), (+1, NACELLE_SPAN[1]), (-1, NACELLE_SPAN[1]), (-1, NACELLE_SPAN[0])]
    lowest = 0.0
    for number, (side, f) in enumerate(placements, start=1):
        _, te, th = wing_section(f)
        front = Vector((side * f * HALF, te + 1.0 - NACELLE_LEN, WING_Z - th - NACELLE_R * 0.9))
        lowest = min(lowest, front.z - NACELLE_R)

        bm = bmesh.new()
        lathe(bm, NACELLE_PROFILE, front, slots=NACELLE_SEGMENT_SLOTS)
        nacelle = finish(coll, f"nacelle_{number}", bm, origin=front, recalc=False)

        bm = bmesh.new()
        add_box(bm, (front.x, front.y + 4.5, (front.z + NACELLE_R + WING_Z) / 2),
                (0.3, 6.0, WING_Z - front.z - NACELLE_R + 0.15))
        finish(coll, f"pylon_{number}", bm, origin=front)

        fan_center = front + Vector((0, FAN_STATION, 0))
        bm = bmesh.new()
        lathe(bm, ((-0.67, 0.0), (-0.42, 0.20), (0.0, 0.32)), fan_center, segments=24)
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
        for i in range(FAN_BLADES):
            blade = []
            for r, twist in ((0.30, math.radians(30)), (0.89, math.radians(60))):
                c = Vector((math.sin(twist), math.cos(twist), 0)) * 0.14
                t = Vector((math.cos(twist), -math.sin(twist), 0)) * 0.015
                blade.append([bm.verts.new(c * sx + t * st + Vector((0, 0, r)))
                              for sx, st in ((1, 1), (-1, 1), (-1, -1), (1, -1))])
            loft(bm, blade)
            verts = [v for ring in blade for v in ring]
            bmesh.ops.rotate(bm, verts=verts, matrix=Matrix.Rotation(2 * math.pi * i / FAN_BLADES, 3, "Y"))
            bmesh.ops.translate(bm, verts=verts, vec=fan_center)
        finish(coll, f"ENGINE_Turbine_{number}", bm, origin=fan_center, parent=nacelle, recalc=False)

        bm = bmesh.new()
        lathe(bm, ((7.3, 0.55), (8.0, 0.45), (9.0, 0.0)), front, segments=24)
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
        finish(coll, f"exhaust_cone_{number}", bm, origin=front, parent=nacelle, recalc=False)
    return lowest


# --- Landing gear -------------------------------------------------------------------

def actuator(coll, name, p0, p1, parent):
    """Hydraulic jack: barrel from p0, chrome rod to p1."""
    p0, p1 = Vector(p0), Vector(p1)
    mid = p0.lerp(p1, 0.55)
    bm = bmesh.new()
    add_cylinder(bm, p0, mid, 0.07)
    finish(coll, name, bm, origin=p0, parent=parent)
    bm = bmesh.new()
    add_cylinder(bm, mid, p1, 0.035)
    finish(coll, f"{name}_rod", bm, origin=mid, parent=parent)


def wheel(coll, name, center, r, width, parent):
    c = Vector(center)
    half = Vector((width / 2, 0, 0))
    bm = bmesh.new()
    add_cylinder(bm, c - half, c + half, r, segments=32)
    tire = finish(coll, name, bm, origin=c, parent=parent)
    bm = bmesh.new()
    rim = Vector((width / 2 + 0.01, 0, 0))
    add_cylinder(bm, c - rim, c + rim, r * 0.55, segments=24)
    finish(coll, f"{name}_hub", bm, origin=c, parent=tire)


def door(coll, name, hinge, x_range, y_range, z):
    bm = bmesh.new()
    add_box(bm, (sum(x_range) / 2, sum(y_range) / 2, z),
            (abs(x_range[1] - x_range[0]), abs(y_range[1] - y_range[0]), 0.04))
    return finish(coll, name, bm, origin=hinge)


def build_nose_gear(coll, ground_z):
    y = station_y(NOSE_GEAR_T)
    bottom = center_z(NOSE_GEAR_T) - radius(NOSE_GEAR_T)
    pivot = Vector((0, y, bottom + 0.75))
    axle_z = ground_z + NOSE_WHEEL_R
    joint_z = axle_z + 1.0

    bm = bmesh.new()
    add_cylinder(bm, pivot, (0, y, joint_z - 0.2), 0.14)
    add_cylinder(bm, (-0.3, y, pivot.z), (0.3, y, pivot.z), 0.08)  # trunnion
    add_cylinder(bm, (0, y, pivot.z - 1.2), (0, y + 1.3, pivot.z + 0.1), 0.06)  # drag brace
    strut = finish(coll, "gear_nose", bm, origin=pivot)
    # Anchor kept close to the pivot so the jack stays inside the fuselage when stowed.
    actuator(coll, "gear_nose_actuator", (0, y - 0.05, pivot.z - 0.8), (0, y - 0.5, pivot.z + 0.35), strut)

    bm = bmesh.new()
    add_cylinder(bm, (0, y, joint_z), (0, y, axle_z), 0.11)
    add_cylinder(bm, (-0.42, y, axle_z), (0.42, y, axle_z), 0.06)
    add_box(bm, (0, y - 0.18, joint_z - 0.35), (0.06, 0.3, 0.5))  # torque link
    steer = finish(coll, "gear_nose_steer", bm, origin=(0, y, joint_z), parent=strut)
    for side, label in ((+1, "L"), (-1, "R")):
        wheel(coll, f"gear_nose_wheel_{label}", (side * 0.3, y, axle_z), NOSE_WHEEL_R, NOSE_WHEEL_W, steer)

    # The strut folds aft, so the bay doors run aft of the pivot.
    for side, label in ((+1, "L"), (-1, "R")):
        door(coll, f"gear_nose_door_{label}", (side * 0.55, y + 1.6, bottom - 0.02),
             (0, side * 0.55), (y - 0.4, y + 3.6), bottom - 0.02)


def build_main_gear(coll, ground_z, side, label):
    x = side * MAIN_GEAR_X
    y = station_y(MAIN_GEAR_T)
    _, _, th = wing_section(MAIN_GEAR_X / HALF)
    pivot = Vector((x, y, WING_Z - th))
    axle_z = ground_z + WHEEL_R

    bm = bmesh.new()
    add_cylinder(bm, pivot, (x, y, axle_z + 0.1), 0.18)
    add_cylinder(bm, (x, y - 0.45, pivot.z), (x, y + 0.45, pivot.z), 0.10)  # trunnion
    add_cylinder(bm, (x - 0.55, y, axle_z), (x + 0.55, y, axle_z), 0.08)  # axle
    # Braces and jack run fore-aft (along the hinge axis) so they stay inside the wing when stowed.
    add_cylinder(bm, (x, y, pivot.z - 1.0), (x, y + 1.3, pivot.z), 0.07)  # drag brace
    strut = finish(coll, f"gear_main_{label}", bm, origin=pivot)
    actuator(coll, f"gear_main_{label}_actuator", (x, y - 0.12, pivot.z - 0.9),
             (x, y - 1.1, pivot.z + 0.05), strut)
    for i, dx in enumerate((-side * 0.35, side * 0.35), start=1):
        wheel(coll, f"gear_main_{label}_wheel_{i}", (x + dx, y, axle_z), WHEEL_R, WHEEL_W, strut)

    # Strut-mounted door closes the strut channel; the bay door on the belly fairing covers the stowed wheels.
    bm = bmesh.new()
    add_box(bm, (x + side * 0.22, y, pivot.z - 1.2), (0.04, 0.7, 2.2))
    finish(coll, f"gear_main_{label}_strut_door", bm, origin=pivot, parent=strut)
    door_z = FAIRING_CENTER_Z - FAIRING_RADII[2] - 0.02
    door(coll, f"gear_main_{label}_door", (side * 1.4, y, door_z),
         (side * 0.1, side * 1.4), (y - 0.75, y + 0.75), door_z)


def build_belly_fairing(coll):
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=32, v_segments=16, radius=1.0)
    bmesh.ops.scale(bm, vec=Vector(FAIRING_RADII), verts=bm.verts)
    center = Vector((0, station_y(MAIN_GEAR_T), FAIRING_CENTER_Z))
    bmesh.ops.translate(bm, vec=center, verts=bm.verts)
    finish(coll, "belly_fairing", bm, origin=center)


# --- Light attach points --------------------------------------------------------------

def build_light_nodes(coll, fin_top):
    tip_y = station_y(interp(WING_LE, 1.0)) + 0.6
    nodes = {
        "LIGHT_NAV_L": (HALF, tip_y, WING_Z),
        "LIGHT_NAV_R": (-HALF, tip_y, WING_Z),
        "LIGHT_STROBE_L": (HALF, tip_y + 2.5, WING_Z),
        "LIGHT_STROBE_R": (-HALF, tip_y + 2.5, WING_Z),
        "LIGHT_TAIL": (0, station_y(1.0), fin_top - 0.3),
        "LIGHT_BEACON": (0, station_y(0.50), R + 0.05),
        "LIGHT_BEACON_BELLY": (0, station_y(0.45), -R - 0.05),
        "LIGHT_LANDING_L": (2.2, station_y(0.45), WING_Z - 0.3),
        "LIGHT_LANDING_R": (-2.2, station_y(0.45), WING_Z - 0.3),
        "LIGHT_TAXI": (0, station_y(NOSE_GEAR_T) - 0.2, -radius(NOSE_GEAR_T) - 0.6),
    }
    for name, loc in nodes.items():
        empty = bpy.data.objects.new(name, None)
        empty.empty_display_size = 0.3
        empty.location = loc
        coll.objects.link(empty)


def report(coll):
    bpy.context.view_layer.update()
    meshes = [o for o in coll.all_objects if o.type == "MESH"]
    # Vertex positions, not bound_box: bound boxes of rotated hinge parts overstate world extents.
    pts = [o.matrix_world @ v.co for o in meshes for v in o.data.vertices]
    size = [max(p[i] for p in pts) - min(p[i] for p in pts) for i in range(3)]
    print(
        f"AIRFRAME length={size[1] / FT:.1f}ft span={size[0] / FT:.1f}ft "
        f"height={size[2] / FT:.1f}ft meshes={len(meshes)} objects={len(coll.all_objects)}"
    )


def main():
    units = bpy.context.scene.unit_settings
    units.system = "METRIC"
    units.length_unit = "METERS"
    units.scale_length = 1.0

    coll = reset_collection()
    build_fuselage(coll)
    for side, label in ((+1, "L"), (-1, "R")):
        build_wing(coll, side, label)
    lowest = build_engines(coll)
    ground_z = min(lowest, -R) - GROUND_CLEARANCE
    fin_top = build_fin(coll, ground_z)
    build_nose_gear(coll, ground_z)
    build_belly_fairing(coll)
    for side, label in ((+1, "L"), (-1, "R")):
        build_main_gear(coll, ground_z, side, label)
    build_light_nodes(coll, fin_top)
    report(coll)

    if bpy.data.filepath:
        bpy.ops.wm.save_mainfile()


if __name__ == "__main__":
    main()
