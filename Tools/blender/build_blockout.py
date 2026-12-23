"""Build the Overture exterior blockout in the open .blend file.

Run:
    blender -b <file.blend> --python Tools/blender/build_blockout.py

Only overall length, wingspan and height are public (Data/aircraft-profile.json).
Every station, planform and size ratio below is an estimate to be refined
against reference imagery.
"""
import json
import math
from pathlib import Path

import bmesh
import bpy
from mathutils import Matrix, Vector

FT = 0.3048
PROFILE = Path(__file__).resolve().parents[2] / "Data" / "aircraft-profile.json"
COLLECTION = "Overture_Blockout"

targets = json.loads(PROFILE.read_text(encoding="utf-8"))["targets"]
L = targets["length_ft"]["value"] * FT
SPAN = targets["wingspan_ft"]["value"] * FT
H = targets["height_ft"]["value"] * FT
HALF = SPAN / 2

# Estimated shape parameters. Stations are fractions of L from the nose tip.
R = 10 * FT / 2  # matches fuselage_diameter in flight_model.cfg
NOSE_FRACTION = 0.28
TAIL_FRACTION = 0.20
WING_Z = -0.5 * R
WING_LE = [(0.0, 0.40), (0.45, 0.62), (1.0, 0.78)]  # (fraction of semispan, station)
WING_TE = [(0.0, 0.88), (1.0, 0.86)]
WING_THICKNESS = 0.03  # thickness/chord
NACELLE_SPAN = (0.52, 0.30)  # outboard, inboard as fraction of semispan
NACELLE_LEN, NACELLE_R = 8.5, 1.15
GROUND_CLEARANCE = 1.2
WHEEL_R = 0.6


def station_y(t):
    # Nose points to -Y so the glTF exporter's Y-up conversion gives MSFS +Z forward.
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


def reset_collection():
    old = bpy.data.collections.get(COLLECTION)
    if old:
        for obj in list(old.objects):
            bpy.data.objects.remove(obj, do_unlink=True)
        bpy.data.collections.remove(old)
    cube = bpy.data.objects.get("Cube")
    if cube and cube.type == "MESH" and len(cube.data.vertices) == 8:
        bpy.data.objects.remove(cube, do_unlink=True)
    coll = bpy.data.collections.new(COLLECTION)
    bpy.context.scene.collection.children.link(coll)
    return coll


def to_object(coll, name, bm):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    coll.objects.link(obj)
    return obj


def cylinder(coll, name, r, depth, loc, axis):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=24, radius1=r, radius2=r, depth=depth)
    if axis == "Y":
        bmesh.ops.rotate(bm, verts=bm.verts, matrix=Matrix.Rotation(math.pi / 2, 3, "X"))
    elif axis == "X":
        bmesh.ops.rotate(bm, verts=bm.verts, matrix=Matrix.Rotation(math.pi / 2, 3, "Y"))
    bmesh.ops.translate(bm, verts=bm.verts, vec=Vector(loc))
    return to_object(coll, name, bm)


def build_fuselage(coll, segments=24, rings=48):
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
    return to_object(coll, "fuselage", bm)


def build_wing(coll, name, side):
    """side: +1 = left wing (+X), -1 = right wing (-X)."""
    bm = bmesh.new()
    sections = []
    for f in (0.0, 0.2, 0.45, 0.7, 1.0):
        x = side * f * HALF
        le, te, th = wing_section(f)
        mid = le + 0.45 * (te - le)
        sections.append([
            bm.verts.new(v)
            for v in ((x, le, WING_Z), (x, mid, WING_Z + th), (x, te, WING_Z), (x, mid, WING_Z - th))
        ])
    for a, b in zip(sections, sections[1:]):
        for k in range(4):
            n = (k + 1) % 4
            bm.faces.new((a[k], a[n], b[n], b[k]))
    bm.faces.new(sections[0])
    bm.faces.new(list(reversed(sections[-1])))
    return to_object(coll, name, bm)


def build_nacelles(coll):
    """Engines numbered left outboard to right outboard. Returns lowest nacelle z."""
    placements = [(+1, NACELLE_SPAN[0]), (+1, NACELLE_SPAN[1]), (-1, NACELLE_SPAN[1]), (-1, NACELLE_SPAN[0])]
    lowest = 0.0
    for number, (side, f) in enumerate(placements, start=1):
        _, te, th = wing_section(f)
        z = WING_Z - th - NACELLE_R * 0.9
        y = te + 1.0 - NACELLE_LEN / 2
        cylinder(coll, f"engine_{number}", NACELLE_R, NACELLE_LEN, (side * f * HALF, y, z), "Y")
        lowest = min(lowest, z - NACELLE_R)
    return lowest


def build_fin(coll, ground_z):
    bm = bmesh.new()
    z_root = center_z(0.85) + radius(0.85) * 0.8
    z_tip = ground_z + H
    sections = []
    for z, le_t, te_t, half_th in ((z_root, 0.76, 0.99, 0.175), (z_tip, 0.94, 1.0, 0.06)):
        le, te = station_y(le_t), station_y(te_t)
        mid = le + 0.45 * (te - le)
        sections.append([
            bm.verts.new(v)
            for v in ((0, le, z), (half_th, mid, z), (0, te, z), (-half_th, mid, z))
        ])
    a, b = sections
    for k in range(4):
        n = (k + 1) % 4
        bm.faces.new((a[k], a[n], b[n], b[k]))
    bm.faces.new(a)
    bm.faces.new(list(reversed(b)))
    return to_object(coll, "fin", bm)


def place_strut(coll, name, x, y, wheel_z, top_z, pair=False):
    length = top_z - wheel_z
    cylinder(coll, f"{name}_strut", 0.15, length, (x, y, wheel_z + length / 2), "Z")
    offsets = (-0.35, 0.35) if pair else (0.0,)
    for i, dx in enumerate(offsets, start=1):
        cylinder(coll, f"{name}_wheel_{i}", WHEEL_R, 0.4, (x + dx, y, wheel_z), "X")


def build_gear(coll, ground_z):
    wheel_z = ground_z + WHEEL_R
    t_nose = 0.14
    place_strut(coll, "gear_nose", 0.0, station_y(t_nose), wheel_z, center_z(t_nose) - radius(t_nose))

    main_x = 2.8
    _, _, th = wing_section(main_x / HALF)
    for side, label in ((+1, "L"), (-1, "R")):
        place_strut(coll, f"gear_main_{label}", side * main_x, station_y(0.60), wheel_z, WING_Z - th, pair=True)


def report(coll):
    pts = [o.matrix_world @ Vector(c) for o in coll.objects for c in o.bound_box]
    size = [max(p[i] for p in pts) - min(p[i] for p in pts) for i in range(3)]
    print(
        f"BLOCKOUT length={size[1] / FT:.1f}ft span={size[0] / FT:.1f}ft "
        f"height={size[2] / FT:.1f}ft objects={len(coll.objects)}"
    )


def main():
    units = bpy.context.scene.unit_settings
    units.system = "METRIC"
    units.length_unit = "METERS"
    units.scale_length = 1.0

    coll = reset_collection()
    build_fuselage(coll)
    build_wing(coll, "wing_L", +1)
    build_wing(coll, "wing_R", -1)
    lowest = build_nacelles(coll)
    ground_z = min(lowest, -R) - GROUND_CLEARANCE
    build_fin(coll, ground_z)
    build_gear(coll, ground_z)
    report(coll)

    if bpy.data.filepath:
        bpy.ops.wm.save_mainfile()


if __name__ == "__main__":
    main()