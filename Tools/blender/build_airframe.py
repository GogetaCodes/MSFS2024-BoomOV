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
import numpy as np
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
R = 10 * FT / 2  # maximum half-width; flight_model.cfg retains the public-envelope estimate
NOSE_FRACTION = 0.24
TAIL_FRACTION = 0.28
FUSELAGE_RADIUS = (
    (0.00, 0.00), (0.015, 0.10), (0.04, 0.30), (0.09, 0.58),
    (0.16, 0.82), (0.24, 1.00), (0.55, 1.00), (0.72, 0.96),
    (0.82, 0.84), (0.90, 0.62), (0.96, 0.34), (1.00, 0.10),
)
WING_Z = -0.5 * R
WING_LE = [
    (0.0, 0.61), (0.06, 0.60), (0.13, 0.55), (0.21, 0.49),
    (0.28, 0.49), (0.34, 0.53), (0.45, 0.59), (0.72, 0.70),
    (0.90, 0.755), (1.0, 0.77),
]
WING_TE = [
    (0.0, 0.80), (0.08, 0.85), (0.16, 0.90), (0.28, 0.91),
    (0.40, 0.90), (0.56, 0.88), (0.76, 0.855), (0.92, 0.835),
    (1.0, 0.82),
]
WING_THICKNESS = 0.055  # maximum half-thickness/chord, with a smooth airfoil section
HINGE_FROM_TE = 1.35  # metres
# Gull wing from the renders: the inboard panel drops away from the fuselage to the inner
# nacelle, then the outboard panel continues with a slight anhedral.
GULL_F, GULL_DROP, TIP_DROP = 0.24, 0.62, 0.82  # kink (fraction of semispan), drop at kink and tip (m)
# Trailing-edge surfaces per side, as fractions of semispan. Gaps sit over the nacelles.
SURFACES = (("flap", 0.0, 0.25), ("elevon_in", 0.27, 0.43), ("elevon_out", 0.45, 1.0))
WING_STATIONS = (
    0.0, 0.03, 0.06, 0.09, 0.12, 0.15, 0.18, 0.22, 0.25, 0.28,
    0.32, 0.36, 0.42, 0.50, 0.60, 0.70, 0.80, 0.88, 0.94, 0.98, 1.0,
)

FIN_ROOT = (0.76, 0.99, 0.175)  # LE station, TE station, half thickness
FIN_TIP = (0.94, 1.0, 0.06)
FIN_HINGE = 0.78  # fraction of fin chord
# Small horizontal stabilizer at the base of the fin (refined 2022 Overture).
HTAIL_ROOT = (0.86, 0.99)  # LE, TE stations at the fuselage side
HTAIL_TIP = (0.955, 0.995)
HTAIL_SEMISPAN = 1.25  # metres; compact fin-root fairing, not a stabilizer plane
HTAIL_STATION_Z = 0.93

# Engines sit in closely spaced pairs under each wing, nacelles reaching well past the trailing edge.
NACELLE_SPAN = (0.46, 0.29)  # outboard, inboard as fraction of semispan
NACELLE_LEN, NACELLE_R = 8.4, 0.96
NACELLE_OVERHANG = 3.0  # metres the nacelle extends aft of the trailing edge
# Lathe profile (axial distance from inlet, radius) and the material slot of each segment:
# 0 = outer paint, 1 = internal duct, 2 = bare metal.
NACELLE_PROFILE = (
    (1.05, 0.79), (0.25, 0.78), (0.00, 0.81), (0.08, 0.87),
    (0.55, 0.94), (2.10, 0.98), (5.60, 0.96), (7.80, 0.88),
    (8.40, 0.76), (8.40, 0.69), (7.60, 0.65),
)
NACELLE_SEGMENT_SLOTS = (1, 1, 2, 2, 0, 0, 0, 0, 2, 1)
EXHAUST_CONE = ((7.20, 0.50), (7.80, 0.43), (8.60, 0.0))
FAN_STATION, FAN_BLADES = 1.12, 22

# Wraparound visor windshield traced from Boom's renders: a dark band over the top of the
# nose that is widest above the flight deck and tapers to points fore and aft.
VISOR_FROM, VISOR_TO = 6.3, 11.8  # metres from the nose tip
VISOR_MAX_ANGLE = 1.05  # radians down each side from the crown at its widest

GROUND_CLEARANCE = 1.2
WHEEL_R, WHEEL_W = 0.60, 0.40
NOSE_WHEEL_R, NOSE_WHEEL_W = 0.50, 0.30
NOSE_GEAR_T = 0.17
# Main gear sits between the fuselage and the inner nacelle, folds forward, and carries a
# four-wheel bogie (two axles, BOGIE_AXLE apart, BOGIE_TRACK between wheels on an axle).
MAIN_GEAR_T, MAIN_GEAR_X = 0.62, 2.25
BOGIE_AXLE, BOGIE_AXLES, BOGIE_TRACK, BOGIE_DROP = 1.55, (-0.775, 0.0, 0.775), 0.78, 0.2
# Flat-bottomed wing-body fairing enclosing the stowed bogies: superellipse cross-section.
FAIRING_Z, FAIRING_HALF_WIDTH, FAIRING_HALF_HEIGHT, FAIRING_HALF_LENGTH = -1.3, 2.65, 1.42, 5.8
FAIRING_EXPONENT = 2.5  # lower exponent creates an aerodynamically blended oval
FAIRING_FWD_SHIFT = 1.5  # fairing centre blended aft of the gear pivot


# --- Shape functions ----------------------------------------------------------

def station_y(t):
    return t * L - L / 2


def radius(t):
    return R * interp(FUSELAGE_RADIUS, max(0.0, min(1.0, t)))


def section_shape(t):
    """Width/height and bottom flattening follow the refined Overture render."""
    width_scale = 1.0 - 0.10 * max(0.0, (t - 0.72) / 0.28)
    height_scale = 1.0 + 0.04 * math.sin(math.pi * min(1.0, max(0.0, t)))
    if t < 0.24:
        height_scale *= 0.72 + 0.28 * math.sin(math.pi * t / (2 * 0.24))
    return width_scale, height_scale


def center_z(t):
    if t <= 1 - TAIL_FRACTION:
        return 0.0
    u = (t - (1 - TAIL_FRACTION)) / TAIL_FRACTION
    return 0.48 * R * u ** 1.35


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


def in_visor(x, angle):
    """True where the windshield is. x: metres from the nose tip; angle: radians from the crown
    (either side). Works on floats and numpy arrays."""
    u = np.clip((x - VISOR_FROM) / (VISOR_TO - VISOR_FROM), 0.0, 1.0)
    envelope = np.maximum(np.sin(np.pi * u), 0.0)
    return np.abs(angle) < VISOR_MAX_ANGLE * envelope ** 0.6


def wing_z(f):
    """Gull-wing chord-plane height at fraction f of the semispan: steep drop inboard, slight anhedral outboard."""
    if f <= GULL_F:
        return WING_Z - GULL_DROP * f / GULL_F
    return WING_Z - GULL_DROP - (TIP_DROP - GULL_DROP) * (f - GULL_F) / (1 - GULL_F)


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


def subdivide_smooth(obj, levels=1, render_levels=None):
    modifier = obj.modifiers.new(name="OVT_Subdivision", type="SUBSURF")
    modifier.subdivision_type = "CATMULL_CLARK"
    modifier.levels = levels
    modifier.render_levels = levels if render_levels is None else render_levels
    modifier.show_only_control_edges = True
    obj.data.shade_smooth()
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

def build_fuselage(coll, segments=96, rings=160):
    bm = bmesh.new()
    tip = bm.verts.new((0, station_y(0), center_z(0)))
    prev = None
    for i in range(1, rings):
        t = i / rings
        r, zc, y = radius(t), center_z(t), station_y(t)
        width_scale, height_scale = section_shape(t)
        ring = [
            bm.verts.new((
                r * width_scale * math.cos(a),
                y,
                zc + r * height_scale * math.sin(a),
            ))
            for a in (2 * math.pi * k / segments for k in range(segments))
        ]
        for k in range(segments):
            n = (k + 1) % segments
            if prev is None:
                bm.faces.new((tip, ring[k], ring[n]))
            else:
                if i > 1:
                    x_mid = ((i - 0.5) / rings) * L
                    crown_angle = ((2 * math.pi * (k + 0.5) / segments - math.pi / 2 + math.pi) % (2 * math.pi)) - math.pi
                    if in_visor(x_mid, crown_angle):
                        continue
                bm.faces.new((prev[k], ring[k], ring[n], prev[n]))
        prev = ring
    tail = bm.verts.new((0, station_y(1), center_z(1)))
    for k in range(segments):
        bm.faces.new((prev[k], tail, prev[(k + 1) % segments]))
    return finish(coll, "fuselage", bm)


def visor_half_angle(x_from_nose):
    u = max(0.0, min(1.0, (x_from_nose - VISOR_FROM) / (VISOR_TO - VISOR_FROM)))
    return VISOR_MAX_ANGLE * math.sin(math.pi * u) ** 0.6 if 0.0 < u < 1.0 else 0.0


def fuselage_surface(x_from_nose, angle, offset=0.0):
    t = x_from_nose / L
    r = radius(t) + offset
    zc = center_z(t)
    width_scale, height_scale = section_shape(t)
    return Vector((
        r * width_scale * math.sin(angle),
        station_y(t),
        zc + r * height_scale * math.cos(angle),
    ))


def build_surface_panel(coll, name, x0, x1, a0, a1, nx=8, na=8, offset=0.025):
    bm = bmesh.new()
    grid = []
    for i in range(nx + 1):
        x = x0 + (x1 - x0) * i / nx
        width = visor_half_angle(x)
        a_lo = a0(x, width) if callable(a0) else a0
        a_hi = a1(x, width) if callable(a1) else a1
        row = [
            bm.verts.new(fuselage_surface(x, a_lo + (a_hi - a_lo) * j / na, offset))
            for j in range(na + 1)
        ]
        grid.append(row)
    for i in range(nx):
        for j in range(na):
            bm.faces.new((grid[i][j], grid[i + 1][j], grid[i + 1][j + 1], grid[i][j + 1]))
    return finish(coll, name, bm, origin=(0, 0, 0))


def build_strip(coll, name, points, radius_value=0.018, sides=8):
    bm = bmesh.new()
    for a, b in zip(points, points[1:]):
        add_cylinder(bm, a, b, radius_value, sides)
    return finish(coll, name, bm, origin=(0, 0, 0))


def build_windshield(coll):
    # The public Overture renders use a broad, continuous visor with multiple swept panes.
    # Pane boundaries are estimates; geometry, seal and frame depth are original.
    x0, x1 = VISOR_FROM + 0.18, VISOR_TO - 0.15
    panes = (
        ("WINDSHIELD_OUTER_R", -1.00, -0.48),
        ("WINDSHIELD_MAIN_R", -0.48, -0.04),
        ("WINDSHIELD_MAIN_L", 0.04, 0.48),
        ("WINDSHIELD_OUTER_L", 0.48, 1.00),
    )
    for name, lo, hi in panes:
        build_surface_panel(
            coll, name, x0, x1,
            lambda x, width, v=lo: width * v,
            lambda x, width, v=hi: width * v,
            nx=18, na=10, offset=0.045,
        )

    # Exterior frame follows the visor outline. Pane dividers cross the fitted surface.
    sample_count = 28
    for value in (1.0, -1.0):
        edge = [
            fuselage_surface(
                x0 + (x1 - x0) * i / sample_count,
                value * visor_half_angle(x0 + (x1 - x0) * i / sample_count),
                0.065,
            )
            for i in range(sample_count + 1)
        ]
        build_strip(coll, f"WINDSHIELD_FRAME_{'L' if value > 0 else 'R'}", edge, 0.025, 10)

    front = [
        fuselage_surface(x0, -visor_half_angle(x0) + 2 * visor_half_angle(x0) * i / 18, 0.065)
        for i in range(19)
    ]
    rear = [
        fuselage_surface(x1, -visor_half_angle(x1) + 2 * visor_half_angle(x1) * i / 18, 0.065)
        for i in range(19)
    ]
    build_strip(coll, "WINDSHIELD_FRAME_FRONT", front, 0.027, 10)
    build_strip(coll, "WINDSHIELD_FRAME_REAR", rear, 0.027, 10)

    for index, fraction in enumerate((-0.48, -0.04, 0.04, 0.48), start=1):
        seam = [
            fuselage_surface(
                x0 + (x1 - x0) * i / sample_count,
                fraction * visor_half_angle(x0 + (x1 - x0) * i / sample_count),
                0.07,
            )
            for i in range(sample_count + 1)
        ]
        build_strip(coll, f"WINDSHIELD_MULLION_{index}", seam, 0.018, 8)


def build_nose_details(coll):
    # Radome joint, nose service hatch, pitot/temperature probes and AoA vanes.
    seam_t = 0.075
    y = station_y(seam_t)
    zc = center_z(seam_t)
    r = radius(seam_t) + 0.02
    seam = [
        Vector((r * math.sin(a), y, zc + r * math.cos(a)))
        for a in [2 * math.pi * i / 64 for i in range(65)]
    ]
    build_strip(coll, "nose_radome_seam", seam, 0.008, 6)

    for side, label in ((+1, "L"), (-1, "R")):
        bm = bmesh.new()
        p0 = Vector((side * 0.58, station_y(0.105), center_z(0.105) - 0.20))
        p1 = p0 + Vector((side * 0.35, -0.85, 0.02))
        add_cylinder(bm, p0, p1, 0.024, 12)
        finish(coll, f"pitot_{label}", bm, origin=p0)

        bm = bmesh.new()
        vane_base = Vector((side * 0.93, station_y(0.17), -0.08))
        verts = bmesh.ops.create_cube(bm, size=1.0)["verts"]
        bmesh.ops.scale(bm, vec=(0.025, 0.34, 0.12), verts=verts)
        bmesh.ops.translate(bm, vec=vane_base, verts=verts)
        finish(coll, f"aoa_vane_{label}", bm, origin=vane_base)


def build_external_details(coll):
    """Original projected antenna, temperature-probe and static-port geometry."""
    stations = (
        ("antenna_vhf_1", 0.34, 0.0, 0.0),
        ("antenna_vhf_2", 0.64, 0.0, 0.0),
        ("antenna_satcom", 0.51, 0.0, 0.0),
    )
    for name, station, x, radial in stations:
        y = station_y(station)
        z = center_z(station) + radius(station) + (0.08 if "satcom" in name else 0.03)
        bm = bmesh.new()
        if "satcom" in name:
            add_box(bm, (x, y, z), (0.55, 0.75, 0.18))
        else:
            add_box(bm, (x, y, z), (0.04, 0.65, 0.32))
        finish(coll, name, bm, origin=(x, y, z))

    for side, label in ((+1, "L"), (-1, "R")):
        station = 0.23
        base = Vector((side * radius(station) * 0.84, station_y(station),
                       center_z(station) + radius(station) * 0.18))
        bm = bmesh.new()
        add_cylinder(bm, base, base + Vector((side * 0.5, -0.12, 0.0)), 0.025, 12)
        finish(coll, f"probe_tat_{label}", bm, origin=base)


def build_wing(coll, side, label):
    bm = bmesh.new()
    sections = []
    for f in WING_STATIONS:
        x = side * f * HALF
        z = wing_z(f)
        le, te, half_thickness = wing_section(f)
        chord = te - le
        section = []
        samples = (0.0, 0.04, 0.12, 0.28, 0.50, 0.72, 0.90, 1.0)
        for u in samples:
            thickness = half_thickness * math.sin(math.pi * u) ** 0.55
            camber = 0.018 * chord * math.sin(math.pi * u)
            section.append(bm.verts.new((x, le + chord * u, z + camber + thickness)))
        for u in reversed(samples[1:-1]):
            thickness = half_thickness * math.sin(math.pi * u) ** 0.55
            camber = 0.018 * chord * math.sin(math.pi * u)
            section.append(bm.verts.new((x, le + chord * u, z + camber - thickness)))
        sections.append(section)
    loft(bm, sections)
    wing = finish(coll, f"wing_{label}", bm)
    subdivide_smooth(wing, 2, 3)

    for name, f0, f1 in SURFACES:
        bm = bmesh.new()
        sections, hinge_points = [], []
        for f in (f0, f1):
            x = side * f * HALF
            z = wing_z(f)
            _, _, hinge, te, _, th_h = wing_profile(f)
            sections.append([
                bm.verts.new(v)
                for v in ((x, hinge, z + th_h), (x, te, z), (x, hinge, z - th_h))
            ])
            hinge_points.append(Vector((x, hinge, z)))
        loft(bm, sections)
        # Hinge axis always points to +X, so a positive rotation raises the trailing edge on both wings.
        axis = (hinge_points[1] - hinge_points[0]) * side
        surface = finish(
            coll, f"{name}_{label}", bm,
            matrix=frame((hinge_points[0] + hinge_points[1]) / 2, axis)
        )
        subdivide_smooth(surface, 1, 2)

    fillet = bmesh.new()
    fillet_sections = []
    for i in range(9):
        f = 0.025 + 0.17 * i / 8
        x = side * f * HALF
        z = wing_z(f)
        le, te, _ = wing_section(f)
        fillet_sections.append([
            fillet.verts.new((x, le + 0.10 * (te - le), z + 0.10)),
            fillet.verts.new((x, le + 0.45 * (te - le), z + 0.22)),
            fillet.verts.new((x, le + 0.82 * (te - le), z + 0.10)),
            fillet.verts.new((x, le + 0.48 * (te - le), z - 0.04)),
        ])
    loft(fillet, fillet_sections)
    wing_fillet = finish(coll, f"wing_root_fillet_{label}", fillet)
    subdivide_smooth(wing_fillet, 2, 3)


def build_secondary_wing_surfaces(coll, side, label):
    f0, f1 = 0.28, 0.92
    spoiler = bmesh.new()
    slat = bmesh.new()
    spoiler_sections, slat_sections, spoiler_hinges = [], [], []
    for f in (f0, f1):
        x = side * f * HALF
        z = wing_z(f)
        le, _, hinge, te, th, th_h = wing_profile(f)
        spoiler_aft = te - HINGE_FROM_TE * 0.48
        spoiler_sections.append([
            spoiler.verts.new(v) for v in (
                (x, hinge - 0.08, z + th_h + 0.018),
                (x, spoiler_aft, z + th * 0.55),
                (x, spoiler_aft, z + th * 0.25),
                (x, hinge - 0.08, z + th_h - 0.018),
            )
        ])
        slat_aft = le + min(0.9, (te - le) * 0.075)
        slat_sections.append([
            slat.verts.new(v) for v in (
                (x, le - 0.035, z + th * 0.12),
                (x, le + 0.25 * (slat_aft - le), z + th * 0.95),
                (x, slat_aft, z + th * 0.72),
                (x, slat_aft, z - th * 0.28),
                (x, le - 0.035, z - th * 0.08),
            )
        ])
        spoiler_hinges.append(Vector((x, hinge - 0.08, z + th_h)))
    loft(spoiler, spoiler_sections)
    loft(slat, slat_sections)
    axis = (spoiler_hinges[1] - spoiler_hinges[0]) * side
    finish(coll, f"spoiler_{label}", spoiler,
           matrix=frame((spoiler_hinges[0] + spoiler_hinges[1]) / 2, axis))
    finish(coll, f"slat_{label}", slat)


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
    fin = finish(coll, "fin", fin_bm)
    subdivide_smooth(fin, 2, 3)
    axis = hinge_points[1] - hinge_points[0]
    rudder = finish(
        coll, "rudder", rudder_bm,
        matrix=frame((hinge_points[0] + hinge_points[1]) / 2, axis)
    )
    subdivide_smooth(rudder, 2, 3)
    return z_tip


def build_htail(coll):
    """Compact blended fin-root fairings, subordinate to the single vertical tail."""
    z = center_z(HTAIL_STATION_Z)
    root_x = radius(HTAIL_STATION_Z) * 0.45
    for side, label in ((+1, "L"), (-1, "R")):
        bm = bmesh.new()
        sections = []
        for x, (le_t, te_t) in ((root_x, HTAIL_ROOT), (HTAIL_SEMISPAN, HTAIL_TIP)):
            le, te = station_y(le_t), station_y(te_t)
            mid = le + 0.35 * (te - le)
            thickness = (te - le) * 0.008
            sections.append([
                bm.verts.new(v)
                for v in (
                    (side * x, le, z - thickness),
                    (side * x, mid, z + thickness),
                    (side * x, te, z),
                    (side * x, mid, z - thickness * 1.5),
                )
            ])
        loft(bm, sections)
        htail = finish(coll, f"htail_{label}", bm)
        subdivide_smooth(htail, 2, 3)


def build_fuselage_doors(coll):
    definitions = (
        ("door_passenger_L_1", +1, 10.0, 0.95, 0.70, 1.85),
        ("door_passenger_L_2", +1, 43.0, 0.95, 0.70, 1.85),
        ("door_service_L", +1, 19.0, 0.62, 0.48, 1.75),
        ("door_cargo_R_1", -1, 17.5, 1.25, 0.72, 1.70),
        ("door_cargo_R_2", -1, 46.0, 1.25, 0.72, 1.70),
    )
    for name, side, x0, length, width, height in definitions:
        center_angle = side * math.pi / 2
        t = (x0 + length / 2) / L
        half_angle = width / max(radius(t), 0.1)
        x1 = x0 + length
        hinge_angle = center_angle - half_angle
        bm = bmesh.new()
        grid = []
        for i in range(9):
            x = x0 + (x1 - x0) * i / 8
            t = x / L
            zc = center_z(t)
            row = []
            for j in range(7):
                angle = center_angle - half_angle + 2 * half_angle * j / 6
                row.append(bm.verts.new(tuple(fuselage_surface(
                    x, angle, 0.035
                ))))
            grid.append(row)
        for i in range(8):
            for j in range(6):
                bm.faces.new((grid[i][j], grid[i + 1][j], grid[i + 1][j + 1], grid[i][j + 1]))
        finish(coll, name, bm, origin=fuselage_surface(
            x0, hinge_angle, 0.035
        ))


# --- Engines ----------------------------------------------------------------------

def build_engines(coll):
    """Engines numbered 1-4 from left outboard to right outboard. Returns lowest nacelle z."""
    placements = [(+1, NACELLE_SPAN[0]), (+1, NACELLE_SPAN[1]), (-1, NACELLE_SPAN[1]), (-1, NACELLE_SPAN[0])]
    lowest = 0.0
    for number, (side, f) in enumerate(placements, start=1):
        _, te, th = wing_section(f)
        wz = wing_z(f)
        front = Vector((
            side * f * HALF,
            te + NACELLE_OVERHANG - NACELLE_LEN,
            wz - th - NACELLE_R * 1.8,
        ))
        lowest = min(lowest, front.z - NACELLE_R)

        bm = bmesh.new()
        lathe(bm, NACELLE_PROFILE, front, segments=64, slots=NACELLE_SEGMENT_SLOTS)
        nacelle = finish(coll, f"nacelle_{number}", bm, origin=front, recalc=False)
        subdivide_smooth(nacelle, 1, 2)

        bm = bmesh.new()
        lathe(bm, ((0.0, 0.81), (0.05, 0.86), (0.28, 0.78), (0.30, 0.72)), front, segments=48)
        finish(coll, f"engine_intake_lip_{number}", bm, origin=front, parent=nacelle, recalc=False)

        bm = bmesh.new()
        lathe(bm, (
            (0.08, 0.80), (0.22, 0.76), (0.55, 0.73),
            (0.95, 0.68), (FAN_STATION - 0.10, 0.62),
        ), front, segments=96)
        finish(coll, f"engine_acoustic_liner_{number}", bm, origin=front,
               parent=nacelle, recalc=False)

        bm = bmesh.new()
        for index in range(48):
            angle = 2 * math.pi * index / 48
            centre = front + Vector((
                math.cos(angle) * 0.755,
                0.46,
                math.sin(angle) * 0.755,
            ))
            seam = bmesh.ops.create_cube(bm, size=1.0)["verts"]
            bmesh.ops.scale(bm, verts=seam, vec=(0.005, 0.64, 0.012))
            bmesh.ops.rotate(bm, verts=seam, matrix=Matrix.Rotation(angle, 3, "Y"))
            bmesh.ops.translate(bm, verts=seam, vec=centre)
        finish(coll, f"engine_liner_panel_seams_{number}", bm, origin=front,
               parent=nacelle)

        # Pylon runs from behind the inlet to the trailing edge, top buried in the wing.
        pylon_from, pylon_to = 2.0, NACELLE_LEN - NACELLE_OVERHANG
        pylon = bmesh.new()
        pylon_sections = []
        for y in (front.y + pylon_from, front.y + pylon_to):
            blend = (y - (front.y + pylon_from)) / (pylon_to - pylon_from)
            lower = front.z + NACELLE_R * 0.82
            upper = wz + 0.18
            half_width = 0.12 + 0.10 * blend
            pylon_sections.append([
                pylon.verts.new((front.x - half_width, y, lower)),
                pylon.verts.new((front.x - half_width * 0.55, y, upper)),
                pylon.verts.new((front.x + half_width * 0.55, y, upper)),
                pylon.verts.new((front.x + half_width, y, lower)),
            ])
        loft(pylon, pylon_sections)
        pylon_obj = finish(coll, f"pylon_{number}", pylon, origin=front)
        subdivide_smooth(pylon_obj, 2, 3)

        fan_center = front + Vector((0, FAN_STATION, 0))
        bm = bmesh.new()
        lathe(bm, (
            (-0.30, 0.0), (-0.24, 0.10), (-0.12, 0.22),
            (0.0, 0.30), (0.08, 0.32), (0.16, 0.28),
        ), fan_center, segments=64)
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
        for i in range(FAN_BLADES):
            blade = []
            radial_stations = tuple(0.28 + 0.63 * step / 17 for step in range(18))
            for r in radial_stations:
                u = (r - radial_stations[0]) / (radial_stations[-1] - radial_stations[0])
                twist = math.radians(12 + 43 * u)
                sweep = 0.13 * u ** 1.25
                chord = 0.255 * (1 - 0.46 * u)
                thickness = 0.022 * (1 - 0.62 * u)
                chord_axis = Vector((math.cos(twist), -math.sin(twist), 0))
                normal = Vector((math.sin(twist), math.cos(twist), 0))
                centre = Vector((sweep, -0.025 * u, r))
                blade.append([
                    bm.verts.new(centre - chord_axis * chord * 0.48
                                 + normal * thickness * 0.42),
                    bm.verts.new(centre + chord_axis * chord * 0.52
                                 + normal * thickness * 0.34),
                    bm.verts.new(centre + chord_axis * chord * 0.48
                                 - normal * thickness * 0.38),
                    bm.verts.new(centre - chord_axis * chord * 0.52
                                 - normal * thickness * 0.42),
                ])
            loft(bm, blade)
            verts = [v for ring in blade for v in ring]
            bmesh.ops.rotate(bm, verts=verts, matrix=Matrix.Rotation(2 * math.pi * i / FAN_BLADES, 3, "Y"))
            root = bmesh.ops.create_cone(
                bm, cap_ends=True, segments=18, radius1=0.023, radius2=0.020,
                depth=0.12
            )["verts"]
            bmesh.ops.rotate(
                bm, verts=root, matrix=Matrix.Rotation(math.pi / 2, 3, "X")
            )
            bmesh.ops.translate(bm, verts=root, vec=(0.0, 0.018, 0.285))
            bmesh.ops.rotate(
                bm, verts=root, matrix=Matrix.Rotation(2 * math.pi * i / FAN_BLADES, 3, "Y")
            )
            bmesh.ops.translate(bm, verts=verts, vec=fan_center)
            bmesh.ops.translate(bm, verts=root, vec=fan_center)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        finish(coll, f"ENGINE_Turbine_{number}", bm, origin=fan_center, parent=nacelle, recalc=False)

        bm = bmesh.new()
        lathe(bm, (
            (-0.12, 0.87), (-0.04, 0.92), (0.03, 0.94),
            (0.10, 0.91), (0.12, 0.84), (0.04, 0.80),
        ), fan_center, segments=96)
        finish(coll, f"engine_fan_case_{number}", bm, origin=fan_center,
               parent=nacelle, recalc=False)

        bm = bmesh.new()
        stator_center = fan_center + Vector((0, 0.52, 0))
        lathe(bm, ((0.0, 0.0), (0.03, 0.18), (0.08, 0.24)), Vector((0, 0, 0)), segments=40)
        for index in range(18):
            angle = 2 * math.pi * index / 18
            r0, r1 = 0.27, 0.82
            chord = Vector((0.12 * math.cos(angle + 0.42),
                            0.04, 0.12 * math.sin(angle + 0.42)))
            points = (
                Vector((r0 * math.cos(angle), 0, r0 * math.sin(angle))),
                Vector((r1 * math.cos(angle + 0.10), 0, r1 * math.sin(angle + 0.10))),
            )
            ring0 = [
                bm.verts.new(points[0] - chord),
                bm.verts.new(points[0] + chord),
                bm.verts.new(points[0] + chord + Vector((0, 0.035, 0))),
                bm.verts.new(points[0] - chord + Vector((0, 0.035, 0))),
            ]
            ring1 = [
                bm.verts.new(points[1] - chord * 0.58),
                bm.verts.new(points[1] + chord * 0.58),
                bm.verts.new(points[1] + chord * 0.58 + Vector((0, 0.025, 0))),
                bm.verts.new(points[1] - chord * 0.58 + Vector((0, 0.025, 0))),
            ]
            loft(bm, [ring0, ring1])
        bmesh.ops.translate(bm, verts=bm.verts, vec=stator_center)
        finish(coll, f"engine_stator_{number}", bm, origin=stator_center,
               parent=nacelle, recalc=False)

        bm = bmesh.new()
        lathe(bm, (
            (0.95, 0.0), (0.82, 0.08), (0.68, 0.16),
            (0.50, 0.25), (0.30, 0.31), (0.14, 0.29), (0.0, 0.0),
        ), fan_center, segments=96)
        finish(coll, f"engine_spinner_{number}", bm, origin=fan_center, parent=nacelle, recalc=False)

        bm = bmesh.new()
        lathe(bm, (
            (0.18, 0.285), (0.20, 0.30), (0.22, 0.285),
            (0.34, 0.305), (0.36, 0.32), (0.38, 0.305),
            (0.52, 0.238), (0.54, 0.25), (0.56, 0.238),
        ), fan_center, segments=96)
        finish(coll, f"engine_spinner_rings_{number}", bm, origin=fan_center,
               parent=nacelle, recalc=False)

        bm = bmesh.new()
        lathe(bm, EXHAUST_CONE, front, segments=48)
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
        finish(coll, f"exhaust_cone_{number}", bm, origin=front, parent=nacelle, recalc=False)

        bm = bmesh.new()
        reverser_start = NACELLE_LEN * 0.70
        reverser_end = NACELLE_LEN * 0.90
        lathe(bm, (
            (reverser_start, 0.97), (reverser_end - 0.12, 0.93),
            (reverser_end, 0.84), (reverser_end - 0.05, 0.79),
            (reverser_start, 0.84), (reverser_start, 0.97),
        ), front, segments=64)
        reverser = finish(
            coll, f"reverser_{number}", bm,
            origin=front + Vector((0, reverser_start, 0)),
            parent=nacelle, recalc=False
        )
        subdivide_smooth(reverser, 1, 2)

        bm = bmesh.new()
        cascade_center = front + Vector((0, (reverser_start + reverser_end) * 0.5, 0))
        for index in range(32):
            angle = 2 * math.pi * index / 32
            centre = cascade_center + Vector((
                math.cos(angle) * 0.865,
                0.0,
                math.sin(angle) * 0.865,
            ))
            verts = bmesh.ops.create_cube(bm, size=1.0)["verts"]
            bmesh.ops.scale(bm, verts=verts, vec=(0.07, 0.42, 0.16))
            bmesh.ops.rotate(
                bm, verts=verts, matrix=Matrix.Rotation(angle, 3, "Y")
            )
            bmesh.ops.translate(bm, verts=verts, vec=centre)
        finish(coll, f"engine_reverser_cascade_{number}", bm,
               origin=cascade_center, parent=nacelle, recalc=False)

        bm = bmesh.new()
        lathe(bm, ((7.55, 0.79), (8.00, 0.72), (8.35, 0.62)),
              front, segments=64, slots=(2, 2))
        finish(coll, f"engine_bypass_exit_{number}", bm,
               origin=front, parent=nacelle, recalc=False)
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

    for index, point in enumerate((p0, p0.lerp(p1, 0.48), p1), start=1):
        collar = bmesh.new()
        direction = (p1 - p0).normalized()
        add_cylinder(collar, point - direction * 0.035,
                     point + direction * 0.035, 0.09, 16)
        finish(coll, f"{name}_fitting_{index}", collar,
               origin=point, parent=parent)


def hose(coll, name, points, radius_value, parent):
    bm = bmesh.new()
    for start, end in zip(points, points[1:]):
        add_cylinder(bm, start, end, radius_value, 10)
    return finish(coll, name, bm, origin=points[0], parent=parent)


def linkage(coll, name, points, radius_value, parent):
    bm = bmesh.new()
    for start, end in zip(points, points[1:]):
        add_cylinder(bm, start, end, radius_value, 14)
    for point in points:
        add_cylinder(
            bm,
            point - Vector((0.05, 0, 0)),
            point + Vector((0.05, 0, 0)),
            radius_value * 1.65,
            18,
        )
    return finish(coll, name, bm, origin=points[0], parent=parent)


def wheel(coll, name, center, r, width, parent):
    c = Vector(center)
    bm = bmesh.new()
    around_segments, section_segments = 72, 20
    major, minor = r * 0.72, r * 0.28
    rings = []
    for index in range(around_segments):
        theta = 2 * math.pi * index / around_segments
        ring = []
        for section in range(section_segments):
            phi = 2 * math.pi * section / section_segments
            radial = major + minor * math.sin(phi)
            ring.append(bm.verts.new((
                c.x + width * 0.54 * math.cos(phi),
                c.y + radial * math.cos(theta),
                c.z + radial * math.sin(theta),
            )))
        rings.append(ring)
    for current, following in zip(rings, rings[1:] + rings[:1]):
        for section in range(section_segments):
            next_section = (section + 1) % section_segments
            bm.faces.new((
                current[section],
                following[section],
                following[next_section],
                current[next_section],
            ))
    tire = finish(coll, name, bm, origin=c, parent=parent)
    bm = bmesh.new()
    for index in range(36):
        angle = 2 * math.pi * index / 36
        tread_center = c + Vector((
            0,
            (r + 0.004) * math.cos(angle),
            (r + 0.004) * math.sin(angle),
        ))
        block = bmesh.ops.create_cube(bm, size=1.0)["verts"]
        bmesh.ops.scale(bm, verts=block, vec=(width * 0.54, 0.055, 0.012))
        bmesh.ops.rotate(
            bm, verts=block, matrix=Matrix.Rotation(angle - math.pi / 2, 3, "X")
        )
        bmesh.ops.translate(bm, verts=block, vec=tread_center)
    finish(coll, f"{name}_tread", bm, origin=c, parent=tire)
    bm = bmesh.new()
    half = Vector((width / 2, 0, 0))
    rim = Vector((width / 2 + 0.01, 0, 0))
    add_cylinder(bm, c - rim, c + rim, r * 0.55, segments=24)
    add_cylinder(bm, c - Vector((width / 2 + 0.025, 0, 0)),
                 c - Vector((width / 2, 0, 0)), r * 0.47, segments=24)
    finish(coll, f"{name}_hub", bm, origin=c, parent=tire)

    bm = bmesh.new()
    side = 1.0 if "_L_" in name else -1.0
    add_box(bm, (c.x + side * width * 0.6, c.y + r * 0.32, c.z + r * 0.18),
            (0.08, r * 0.34, r * 0.24))
    add_cylinder(
        bm,
        (c.x + side * width * 0.55, c.y, c.z),
        (c.x + side * width * 0.68, c.y, c.z),
        r * 0.42,
        20,
    )
    finish(coll, f"{name}_brake", bm, origin=c, parent=tire)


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
    hose(coll, "gear_nose_hydraulic_hose_1", (
        Vector((0.05, y + 0.05, pivot.z + 0.1)),
        Vector((0.18, y - 0.15, pivot.z - 0.5)),
        Vector((0.12, y - 0.08, joint_z - 0.25)),
    ), 0.025, strut)
    hose(coll, "gear_nose_hydraulic_hose_2", (
        Vector((-0.05, y + 0.05, pivot.z + 0.1)),
        Vector((-0.18, y - 0.18, pivot.z - 0.55)),
        Vector((-0.12, y - 0.08, joint_z - 0.3)),
    ), 0.025, strut)

    bm = bmesh.new()
    add_cylinder(bm, (0, y, joint_z), (0, y, axle_z), 0.11)
    add_cylinder(bm, (-0.42, y, axle_z), (0.42, y, axle_z), 0.06)
    add_box(bm, (0, y - 0.18, joint_z - 0.35), (0.06, 0.3, 0.5))  # torque link
    steer = finish(coll, "gear_nose_steer", bm, origin=(0, y, joint_z), parent=strut)
    linkage(coll, "gear_nose_torque_link_upper", (
        Vector((0.04, y - 0.16, joint_z - 0.18)),
        Vector((0.04, y - 0.08, joint_z - 0.50)),
        Vector((0.04, y + 0.05, joint_z - 0.82)),
    ), 0.025, steer)
    linkage(coll, "gear_nose_torque_link_lower", (
        Vector((-0.04, y - 0.05, joint_z - 0.82)),
        Vector((-0.04, y + 0.11, joint_z - 0.64)),
        Vector((-0.04, y + 0.12, axle_z + 0.12)),
    ), 0.025, steer)
    for side, label in ((+1, "L"), (-1, "R")):
        wheel(coll, f"gear_nose_wheel_{label}", (side * 0.3, y, axle_z), NOSE_WHEEL_R, NOSE_WHEEL_W, steer)

    # The strut folds aft, so the bay doors run aft of the pivot.
    for side, label in ((+1, "L"), (-1, "R")):
        door(coll, f"gear_nose_door_{label}", (side * 0.55, y + 1.6, bottom - 0.02),
             (0, side * 0.55), (y - 0.4, y + 3.6), bottom - 0.02)


def build_main_gear(coll, ground_z, side, label):
    """Forward-folding main gear with a six-wheel, three-axle bogie."""
    x = side * MAIN_GEAR_X
    y = station_y(MAIN_GEAR_T)
    f = MAIN_GEAR_X / HALF
    _, _, th = wing_section(f)
    pivot = Vector((x, y, wing_z(f) - th))
    axle_z = ground_z + WHEEL_R
    bogie_z = axle_z + BOGIE_DROP

    bm = bmesh.new()
    oleo_top = Vector((x, y, bogie_z + 1.05))
    add_cylinder(bm, pivot, oleo_top, 0.20)
    add_cylinder(bm, oleo_top, (x, y, bogie_z), 0.115)
    add_cylinder(bm, (x - 0.45, y, pivot.z), (x + 0.45, y, pivot.z), 0.10)  # trunnion across the fold axis
    add_cylinder(bm, (x, y, pivot.z - 1.0), (x - side * 0.9, y, pivot.z), 0.07)  # side brace (stays in the fold plane)
    strut = finish(coll, f"gear_main_{label}", bm, origin=pivot)
    # Short jack anchored close to the pivot so it stays inside the fairing when the leg is folded.
    actuator(coll, f"gear_main_{label}_actuator", (x + side * 0.12, y, pivot.z - 0.9),
             (x + side * 0.12, y + 0.6, pivot.z + 0.3), strut)
    hose(coll, f"gear_main_{label}_hydraulic_hose_1", (
        Vector((x + side * 0.08, y, pivot.z + 0.05)),
        Vector((x + side * 0.32, y + 0.15, pivot.z - 0.55)),
        Vector((x + side * 0.18, y + 0.28, bogie_z + 0.3)),
    ), 0.03, strut)
    hose(coll, f"gear_main_{label}_hydraulic_hose_2", (
        Vector((x - side * 0.08, y, pivot.z + 0.05)),
        Vector((x - side * 0.28, y - 0.12, pivot.z - 0.6)),
        Vector((x - side * 0.18, y + 0.2, bogie_z + 0.2)),
    ), 0.03, strut)

    bm = bmesh.new()
    half = BOGIE_AXLE / 2
    add_cylinder(bm, (x, y - half - 0.2, axle_z), (x, y + half + 0.2, axle_z), 0.12)  # bogie beam
    for dy in BOGIE_AXLES:
        add_cylinder(bm, (x - BOGIE_TRACK / 2 - 0.1, y + dy, axle_z), (x + BOGIE_TRACK / 2 + 0.1, y + dy, axle_z), 0.07)
    add_box(bm, (x, y - half + 0.15, axle_z + 0.35), (0.05, 0.25, 0.5))  # pitch trimmer link
    bogie = finish(coll, f"gear_main_{label}_bogie", bm, origin=(x, y, bogie_z), parent=strut)
    linkage(coll, f"gear_main_{label}_torque_link_upper", (
        Vector((x + side * 0.12, y - 0.08, pivot.z - 0.35)),
        Vector((x + side * 0.18, y - 0.02, pivot.z - 1.0)),
        Vector((x + side * 0.16, y + 0.08, bogie_z + 0.35)),
    ), 0.035, bogie)
    linkage(coll, f"gear_main_{label}_torque_link_lower", (
        Vector((x - side * 0.12, y + 0.02, bogie_z + 0.35)),
        Vector((x - side * 0.18, y + 0.10, axle_z + 0.48)),
        Vector((x - side * 0.16, y + 0.14, axle_z + 0.08)),
    ), 0.035, bogie)
    linkage(coll, f"gear_main_{label}_bogie_pitch_link", (
        Vector((x + side * 0.08, y - half, axle_z + 0.25)),
        Vector((x + side * 0.30, y, axle_z + 0.38)),
        Vector((x + side * 0.08, y + half, axle_z + 0.25)),
    ), 0.025, bogie)
    wheel_number = 1
    for dy in BOGIE_AXLES:
        for dx in (-BOGIE_TRACK / 2, BOGIE_TRACK / 2):
            wheel(coll, f"gear_main_{label}_wheel_{wheel_number}", (x + dx, y + dy, axle_z), WHEEL_R, WHEEL_W, bogie)
            wheel_number += 1

    # Bay door on the fairing floor over the stowed bogie, hinged at its outboard edge.
    door_z = FAIRING_Z - FAIRING_HALF_HEIGHT - 0.02
    door(coll, f"gear_main_{label}_door", (side * 2.65, y - 3.3, door_z),
         (side * 1.55, side * 2.65), (y - 5.0, y - 1.6), door_z)


def build_belly_fairing(coll, segments=32, rings=24):
    """Long blended wing-body fairing; no separate circular belly pod."""
    bm = bmesh.new()
    cy = station_y(MAIN_GEAR_T) - FAIRING_FWD_SHIFT
    angles = [2 * math.pi * k / segments for k in range(segments)]
    grid = []
    for i in range(rings + 1):
        v = -1 + 2 * i / rings  # -1 at the front tip, +1 at the rear tip
        scale = max(1 - abs(v) ** 1.25, 0.0) ** 0.72
        y = cy + v * FAIRING_HALF_LENGTH
        if scale < 1e-4:
            grid.append([bm.verts.new((0, y, FAIRING_Z))])
            continue
        ring = []
        p = 2 / FAIRING_EXPONENT
        for a in angles:
            c, s = math.cos(a), math.sin(a)
            ring.append(bm.verts.new((FAIRING_HALF_WIDTH * scale * math.copysign(abs(c) ** p, c),
                                      y,
                                      FAIRING_Z + FAIRING_HALF_HEIGHT * scale * math.copysign(abs(s) ** p, s))))
        grid.append(ring)
    for a, b in zip(grid, grid[1:]):
        for k in range(segments):
            n = (k + 1) % segments
            if len(a) == 1:
                bm.faces.new((a[0], b[k], b[n]))
            elif len(b) == 1:
                bm.faces.new((a[k], b[0], a[n]))
            else:
                bm.faces.new((a[k], b[k], b[n], a[n]))
    finish(coll, "belly_fairing", bm, origin=(0, cy, FAIRING_Z))


# --- Light attach points --------------------------------------------------------------

def build_light_nodes(coll, fin_top):
    tip_y = station_y(interp(WING_LE, 1.0)) + 0.6
    tip_z = wing_z(1.0)
    landing_z = wing_z(2.2 / HALF) - 0.3
    nodes = {
        "LIGHT_NAV_L": (HALF, tip_y, tip_z),
        "LIGHT_NAV_R": (-HALF, tip_y, tip_z),
        "LIGHT_STROBE_L": (HALF, tip_y + 2.5, tip_z),
        "LIGHT_STROBE_R": (-HALF, tip_y + 2.5, tip_z),
        "LIGHT_TAIL": (0, station_y(1.0), fin_top - 0.3),
        "LIGHT_BEACON": (0, station_y(0.50), R + 0.05),
        "LIGHT_BEACON_BELLY": (0, station_y(0.45), -R - 0.05),
        "LIGHT_LANDING_L": (2.2, station_y(0.45), landing_z),
        "LIGHT_LANDING_R": (-2.2, station_y(0.45), landing_z),
        "LIGHT_TAXI": (0, station_y(NOSE_GEAR_T) - 0.2, -radius(NOSE_GEAR_T) - 0.6),
        "LIGHT_RUNWAY_TURNOFF_L": (1.8, station_y(NOSE_GEAR_T) - 0.4, -radius(NOSE_GEAR_T) - 0.25),
        "LIGHT_RUNWAY_TURNOFF_R": (-1.8, station_y(NOSE_GEAR_T) - 0.4, -radius(NOSE_GEAR_T) - 0.25),
        "LIGHT_LOGO_L": (0.45, station_y(0.94), center_z(0.94) + radius(0.94) * 0.15),
        "LIGHT_LOGO_R": (-0.45, station_y(0.94), center_z(0.94) + radius(0.94) * 0.15),
    }
    for name, loc in nodes.items():
        empty = bpy.data.objects.new(name, None)
        empty.empty_display_size = 0.3
        empty.location = loc
        coll.objects.link(empty)


def build_effect_nodes(coll):
    for number, (side, f) in enumerate((
        (+1, NACELLE_SPAN[0]), (+1, NACELLE_SPAN[1]),
        (-1, NACELLE_SPAN[1]), (-1, NACELLE_SPAN[0]),
    ), start=1):
        _, trailing_edge, thickness = wing_section(f)
        x = side * f * HALF
        y = trailing_edge + NACELLE_OVERHANG
        z = wing_z(f) - thickness - NACELLE_R * 0.9
        for prefix in ("FX_ENGINE_HEAT", "FX_CONTRAIL"):
            node = bpy.data.objects.new(f"{prefix}_{number}", None)
            node.empty_display_size = 0.35
            node.location = (x, y, z)
            coll.objects.link(node)
    for name, location in (
        ("FX_TIRE_SMOKE_NOSE", (0, station_y(NOSE_GEAR_T), -R - GROUND_CLEARANCE)),
        ("FX_TIRE_SMOKE_L", (MAIN_GEAR_X, station_y(MAIN_GEAR_T), -R - GROUND_CLEARANCE)),
        ("FX_TIRE_SMOKE_R", (-MAIN_GEAR_X, station_y(MAIN_GEAR_T), -R - GROUND_CLEARANCE)),
    ):
        node = bpy.data.objects.new(name, None)
        node.empty_display_size = 0.25
        node.location = location
        coll.objects.link(node)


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
    build_windshield(coll)
    build_nose_details(coll)
    build_external_details(coll)
    build_fuselage_doors(coll)
    for side, label in ((+1, "L"), (-1, "R")):
        build_wing(coll, side, label)
        build_secondary_wing_surfaces(coll, side, label)
    lowest = build_engines(coll)
    ground_z = min(lowest, -R) - GROUND_CLEARANCE
    fin_top = build_fin(coll, ground_z)
    build_htail(coll)
    build_nose_gear(coll, ground_z)
    build_belly_fairing(coll)
    for side, label in ((+1, "L"), (-1, "R")):
        build_main_gear(coll, ground_z, side, label)
    build_light_nodes(coll, fin_top)
    build_effect_nodes(coll)
    report(coll)

    if bpy.data.filepath:
        bpy.ops.wm.save_mainfile()


if __name__ == "__main__":
    main()
