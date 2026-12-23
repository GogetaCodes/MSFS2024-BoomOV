"""Add UVs, MSFS 2024 PBR materials and a base concept livery to the blockout.

Run after build_blockout.py:
    blender -b <file.blend> --python Tools/blender/build_textures.py

Textures are written to a textures/ folder next to the .blend. The livery is an
original neutral concept scheme and uses no Boom Supersonic logos or artwork.
Maps follow glTF conventions: COMP = occlusion (R), roughness (G), metallic (B);
NORM = OpenGL tangent-space normals.
"""
import importlib
import math
import sys
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_blockout as bo  # noqa: E402

# Pick up edits to build_blockout.py when re-run inside an open Blender session.
bo = importlib.reload(bo)

WHITE = (0.94, 0.94, 0.95)
BELLY = (0.78, 0.79, 0.80)
NAVY = (0.06, 0.10, 0.22)
TEAL = (0.00, 0.55, 0.62)
GLASS = (0.05, 0.06, 0.07)
LE_METAL = (0.75, 0.76, 0.78)

WING_T0, WING_T1 = 0.38, 0.90  # station range mapped to wing V
FIN_T0, FIN_T1 = 0.74, 1.01  # station range mapped to fin U


# --- UV mapping -------------------------------------------------------------

def assign_uvs(obj, project, wraps=False):
    mesh = obj.data
    layer = mesh.uv_layers.get("UVMap") or mesh.uv_layers.new(name="UVMap")
    for poly in mesh.polygons:
        coords = [project(mesh.vertices[mesh.loops[i].vertex_index].co) for i in poly.loop_indices]
        known = [c for c in coords if c is not None]
        coords = [c if c is not None else (c_u(known), c_v(known)) for c in coords]
        if wraps and max(c[1] for c in coords) - min(c[1] for c in coords) > 0.5:
            coords = [(u, v + 1.0 if v < 0.5 else v) for u, v in coords]
        for i, c in zip(poly.loop_indices, coords):
            layer.data[i].uv = c


def c_u(coords):
    return min(c[0] for c in coords)


def c_v(coords):
    return sum(c[1] for c in coords) / len(coords)


def fuselage_uv(co):
    t = (co.y + bo.L / 2) / bo.L
    dz = co.z - bo.center_z(t)
    if abs(co.x) < 1e-6 and abs(dz) < 1e-6:
        return None  # nose tip: angle undefined
    # Seam on the belly; crown at V = 0.5; left side (+X) below 0.5.
    a = math.atan2(-co.x, dz)
    return t, (a + math.pi) / (2 * math.pi)


def wing_uv(co):
    t = (co.y + bo.L / 2) / bo.L
    return abs(co.x) / bo.HALF, (t - WING_T0) / (WING_T1 - WING_T0)


def fin_uv_factory(obj):
    zs = [v.co.z for v in obj.data.vertices]
    z0, z1 = min(zs), max(zs)

    def fin_uv(co):
        t = (co.y + bo.L / 2) / bo.L
        return (t - FIN_T0) / (FIN_T1 - FIN_T0), (co.z - z0) / (z1 - z0)

    return fin_uv


# --- Texture generation -----------------------------------------------------

def grid(width, height):
    u = (np.arange(width) + 0.5) / width
    v = (np.arange(height) + 0.5) / height
    return np.meshgrid(u, v)  # arrays shaped (height, width); row 0 = V 0


def radius_np(t):
    r = np.full_like(t, bo.R)
    nose = t < bo.NOSE_FRACTION
    r[nose] = bo.R * (1 - (1 - t[nose] / bo.NOSE_FRACTION) ** 2)
    tail = t > 1 - bo.TAIL_FRACTION
    u = (t[tail] - (1 - bo.TAIL_FRACTION)) / bo.TAIL_FRACTION
    r[tail] = bo.R * (1 - 0.65 * u ** 1.5)
    return r


def interp_np(table, f):
    fs, ss = zip(*table)
    return np.interp(f, fs, ss)


def normal_from_height(height, strength):
    gy, gx = np.gradient(height)
    n = np.dstack((-gx * strength, -gy * strength, np.ones_like(height)))
    n /= np.linalg.norm(n, axis=2, keepdims=True)
    return n * 0.5 + 0.5


def fuselage_maps(width=4096, height=1024):
    U, V = grid(width, height)
    x = U * bo.L  # metres from nose
    a = V * 2 * np.pi - np.pi  # 0 = crown, +-pi = belly
    arc = np.abs(a) * radius_np(U)  # metres from crown, mirrored left/right

    col = np.empty(U.shape + (3,))
    col[:] = WHITE
    rough = np.full(U.shape, 0.35)
    metal = np.zeros(U.shape)
    groove = np.zeros(U.shape)

    col[arc > 3.2] = BELLY
    col[(arc > 2.45) & (arc < 2.58)] = NAVY
    col[(arc > 2.62) & (arc < 2.70)] = TEAL

    # Passenger windows (26 per side across the 79 ft cabin).
    first, last, count = 0.31 * bo.L, 0.69 * bo.L, 26
    pitch = (last - first) / (count - 1)
    k = np.clip(np.round((x - first) / pitch), 0, count - 1)
    dx = x - (first + k * pitch)
    windows = ((dx / 0.11) ** 4 + ((arc - 2.05) / 0.17) ** 4) < 1
    col[windows] = GLASS
    rough[windows] = 0.05

    # Flight-deck windows with a centre mullion.
    abs_a = np.abs(a)
    deck = (x > 7.0) & (x < 8.6) & (abs_a > 0.25) & (abs_a < 1.0) & ~((abs_a > 0.60) & (abs_a < 0.64))
    col[deck] = GLASS
    rough[deck] = 0.05

    # Door outlines (forward and aft, both sides).
    for door_x in (16.5, 44.0):
        outer = (np.abs(x - door_x) < 0.45) & (np.abs(arc - 1.85) < 0.92)
        inner = (np.abs(x - door_x) < 0.42) & (np.abs(arc - 1.85) < 0.89)
        edge = outer & ~inner
        groove[edge] = 1.0
        col[edge] *= 0.6

    # Frame and stringer panel lines.
    frames = ((x / 1.6) % 1.0 < 0.012) & (x > 3.0)
    stringers = np.zeros(U.shape, dtype=bool)
    for stringer in (1.0, 2.9, 3.7):
        stringers |= np.abs(arc - stringer) < 0.01
    groove = np.maximum(groove, 0.5 * (frames | stringers))

    comp = np.dstack((np.ones(U.shape), rough, metal))
    return col, comp, normal_from_height(-groove, 2.0)


def wing_maps(size=2048):
    U, V = grid(size, size)
    f = U
    t = WING_T0 + V * (WING_T1 - WING_T0)
    from_le = (t - interp_np(bo.WING_LE, f)) * bo.L
    to_te = (interp_np(bo.WING_TE, f) - t) * bo.L

    col = np.empty(U.shape + (3,))
    col[:] = (0.88, 0.88, 0.89)
    rough = np.full(U.shape, 0.4)
    metal = np.zeros(U.shape)
    groove = np.zeros(U.shape)

    leading = (from_le > 0) & (from_le < 0.35)
    col[leading] = LE_METAL
    rough[leading] = 0.25
    metal[leading] = 1.0

    hinge = np.abs(to_te - 1.6) < 0.02
    groove[hinge] = 1.0
    for split in (0.2, 0.45, 0.7):
        groove[(np.abs(f - split) < 0.0015) & (to_te < 1.6) & (to_te > 0)] = 1.0
    groove[(np.abs(from_le - 0.35) < 0.015)] = 0.6

    comp = np.dstack((np.ones(U.shape), rough, metal))
    return col, comp, normal_from_height(-groove, 2.0)


def fin_maps(size=1024):
    U, V = grid(size, size)
    col = np.empty(U.shape + (3,))
    col[:] = NAVY
    col[np.abs(V - (0.1 + 0.8 * U)) < 0.06] = TEAL
    rough = np.full(U.shape, 0.3)
    groove = np.zeros(U.shape)
    groove[np.abs(U - 0.78) < 0.002] = 1.0  # rudder hinge line
    comp = np.dstack((np.ones(U.shape), rough, np.zeros(U.shape)))
    return col, comp, normal_from_height(-groove, 2.0)


def save_image(name, rgb, folder, non_color):
    height, width, _ = rgb.shape
    img = bpy.data.images.get(name)
    if img and tuple(img.size) != (width, height):
        bpy.data.images.remove(img)
        img = None
    if img is None:
        img = bpy.data.images.new(name, width, height, alpha=False)
    if non_color:
        img.colorspace_settings.name = "Non-Color"
    rgba = np.concatenate((rgb, np.ones((height, width, 1))), axis=2).astype(np.float32)
    img.pixels.foreach_set(rgba.ravel())
    img.filepath_raw = str(folder / f"{name}.png")
    img.file_format = "PNG"
    img.save()
    return img


def texture_set(prefix, maps, folder):
    albd, comp, norm = maps
    return (
        save_image(f"{prefix}_ALBD", albd, folder, non_color=False),
        save_image(f"{prefix}_COMP", comp, folder, non_color=True),
        save_image(f"{prefix}_NORM", norm, folder, non_color=True),
    )


# --- Materials --------------------------------------------------------------

def material(name, color=(1.0, 1.0, 1.0), metallic=1.0, rough=1.0, maps=None, kind="msfs_standard"):
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    mat.use_nodes = True  # the MSFS add-on writes into the node tree
    mat.msfs_material_type = kind
    mat.msfs_base_color_factor = (*color, 1.0)
    mat.msfs_metallic_factor = metallic
    mat.msfs_roughness_factor = rough
    if maps:
        albd, comp, norm = maps
        mat.msfs_base_color_texture = albd
        mat.msfs_occlusion_metallic_roughness_texture = comp
        mat.msfs_normal_texture = norm
    return mat


def assign(obj, mat):
    obj.data.materials.clear()
    obj.data.materials.append(mat)


def main():
    coll = bpy.data.collections.get(bo.COLLECTION)
    if coll is None:
        raise SystemExit(f"Collection '{bo.COLLECTION}' not found; run build_blockout.py first.")
    if not hasattr(bpy.types.Material, "msfs_material_type"):
        raise SystemExit("MSFS 2024 glTF add-on is not enabled in Blender.")

    folder = Path(bpy.path.abspath("//textures"))
    folder.mkdir(parents=True, exist_ok=True)

    objects = {o.name: o for o in coll.objects}
    assign_uvs(objects["fuselage"], fuselage_uv, wraps=True)
    for name in ("wing_L", "wing_R"):
        assign_uvs(objects[name], wing_uv)
    assign_uvs(objects["fin"], fin_uv_factory(objects["fin"]))

    mats = {
        "fuselage": material("OVT_Fuselage", maps=texture_set("OVT_FUSELAGE", fuselage_maps(), folder)),
        "wing": material("OVT_Wing", maps=texture_set("OVT_WING", wing_maps(), folder)),
        "fin": material("OVT_Fin", maps=texture_set("OVT_FIN", fin_maps(), folder)),
        "nacelle": material("OVT_Nacelle", color=WHITE, metallic=0.0, rough=0.35),
        "gear": material("OVT_GearMetal", color=(0.55, 0.56, 0.58), metallic=1.0, rough=0.4),
        "tire": material("OVT_Tire", color=(0.03, 0.03, 0.03), metallic=0.0, rough=0.85, kind="msfs_tire"),
    }

    for obj in coll.objects:
        name = obj.name
        if name == "fuselage":
            assign(obj, mats["fuselage"])
        elif name.startswith("wing_"):
            assign(obj, mats["wing"])
        elif name == "fin":
            assign(obj, mats["fin"])
        elif name.startswith("engine_"):
            assign(obj, mats["nacelle"])
        elif "_wheel_" in name:
            assign(obj, mats["tire"])
        elif name.endswith("_strut"):
            assign(obj, mats["gear"])

    unassigned = [o.name for o in coll.objects if not o.data.materials]
    print(f"TEXTURES folder={folder} materials={len(mats)} unassigned={unassigned}")

    if bpy.data.filepath:
        bpy.ops.wm.save_mainfile()


if __name__ == "__main__":
    main()
