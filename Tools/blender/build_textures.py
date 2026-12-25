"""Add UVs, MSFS 2024 PBR materials and livery textures to the exterior.

Run after build_airframe.py (live or headless, same as the other scripts).

Output next to the .blend:
    textures/common/<SET>_COMP.png, <SET>_NORM.png   shared by every livery
    textures/<livery>/<SET>_ALBD.png                 per livery (same file names)
MSFS swaps liveries by texture folder, so only albedo maps differ between them.
The liveries are original concept schemes with no Boom Supersonic artwork.
Maps follow glTF conventions: COMP = occlusion (R), roughness (G), metallic (B);
NORM = OpenGL tangent-space normals. Rivets and panel seams live in NORM.
"""
import importlib
import math
import sys
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_airframe as af  # noqa: E402

# Pick up edits to build_airframe.py when re-run inside an open Blender session.
af = importlib.reload(af)

WHITE = (0.94, 0.94, 0.95)
NAVY = (0.06, 0.10, 0.22)
TEAL = (0.00, 0.55, 0.62)
GOLD = (0.80, 0.62, 0.26)
GLASS = (0.05, 0.06, 0.07)
LE_METAL = (0.75, 0.76, 0.78)

DEFAULT_LIVERY = "concept"
LIVERIES = {
    "concept": dict(body=WHITE, belly=(0.78, 0.79, 0.80), stripe1=NAVY, stripe2=TEAL,
                    fin=NAVY, fin_band=TEAL, nacelle=WHITE, wing=(0.88, 0.88, 0.89)),
    "house_white": dict(body=WHITE, belly=WHITE, stripe1=(0.55, 0.57, 0.60), stripe2=(0.75, 0.77, 0.80),
                        fin=WHITE, fin_band=(0.55, 0.57, 0.60), nacelle=WHITE, wing=(0.90, 0.90, 0.91)),
    "midnight": dict(body=(0.05, 0.07, 0.14), belly=(0.08, 0.10, 0.18), stripe1=GOLD, stripe2=TEAL,
                     fin=(0.05, 0.07, 0.14), fin_band=GOLD, nacelle=(0.05, 0.07, 0.14), wing=(0.75, 0.76, 0.78)),
}

FUSELAGE_SECTIONS = ((0.0, 1 / 3), (1 / 3, 2 / 3), (2 / 3, 1.0))
FUSELAGE_SIZE = (4096, 2048)  # U along the section length, V around the circumference
WING_SIZE = 4096
FIN_SIZE = 4096
WING_T0, WING_T1 = 0.38, 0.90  # station range mapped to wing V
FIN_T0, FIN_T1 = 0.74, 1.01  # station range mapped to fin U

FRAME_PITCH = 0.53  # fuselage frame spacing, metres
SEAM_EVERY = 3  # every third frame is a skin-panel seam
STRINGER_ARCS = (0.5, 1.0, 1.5, 2.6, 2.9, 3.4, 3.9, 4.4)  # metres from the crown
SEAM_ARCS = (1.0, 2.9, 3.7)
RIVET_PITCH, RIVET_R = 0.04, 0.006
RIB_PITCH = 0.8


# --- UV mapping -------------------------------------------------------------

def station(world_co):
    return (world_co.y + af.L / 2) / af.L


def assign_uvs(obj, project, wraps=False):
    mesh = obj.data
    mw = obj.matrix_world
    layer = mesh.uv_layers.get("UVMap") or mesh.uv_layers.new(name="UVMap")
    for poly in mesh.polygons:
        coords = [project(mw @ mesh.vertices[mesh.loops[i].vertex_index].co, poly) for i in poly.loop_indices]
        known = [c for c in coords if c is not None]
        coords = [c if c is not None else (min(k[0] for k in known), sum(k[1] for k in known) / len(known))
                  for c in coords]
        if wraps and max(c[1] for c in coords) - min(c[1] for c in coords) > 0.5:
            coords = [(u, v + 1.0 if v < 0.5 else v) for u, v in coords]
        for i, c in zip(poly.loop_indices, coords):
            layer.data[i].uv = c


def flat_uvs(obj):
    """Solid-colour parts: every UV samples the centre of a small livery texture."""
    layer = obj.data.uv_layers.get("UVMap") or obj.data.uv_layers.new(name="UVMap")
    for loop_uv in layer.data:
        loop_uv.uv = (0.5, 0.5)


def fuselage_uvs(obj):
    mesh = obj.data
    for poly in mesh.polygons:
        t = station(obj.matrix_world @ poly.center)
        poly.material_index = min(int(t * len(FUSELAGE_SECTIONS)), len(FUSELAGE_SECTIONS) - 1)

    def project(co, poly):
        t = station(co)
        dz = co.z - af.center_z(t)
        if abs(co.x) < 1e-6 and abs(dz) < 1e-6:
            return None  # nose tip: angle undefined
        t0, t1 = FUSELAGE_SECTIONS[poly.material_index]
        # Seam on the belly; crown at V = 0.5; left side (+X) below 0.5.
        a = math.atan2(-co.x, dz)
        return (t - t0) / (t1 - t0), (a + math.pi) / (2 * math.pi)

    assign_uvs(obj, project, wraps=True)


def wing_uv(co, _poly):
    return abs(co.x) / af.HALF, (station(co) - WING_T0) / (WING_T1 - WING_T0)


def fin_uv_factory(objects):
    zs = [(o.matrix_world @ v.co).z for o in objects for v in o.data.vertices]
    z0, z1 = min(zs), max(zs)
    return lambda co, _poly: ((station(co) - FIN_T0) / (FIN_T1 - FIN_T0), (co.z - z0) / (z1 - z0))


# --- Texture layers ---------------------------------------------------------

def grid(width, height):
    u = (np.arange(width, dtype=np.float32) + 0.5) / width
    v = (np.arange(height, dtype=np.float32) + 0.5) / height
    return np.meshgrid(u, v)  # arrays shaped (height, width); row 0 = V 0


def radius_np(t):
    stations, factors = zip(*af.FUSELAGE_RADIUS)
    return af.R * np.interp(t, stations, factors)


def interp_np(table, f):
    fs, ss = zip(*table)
    return np.interp(f, fs, ss)


def signed_to_grid(coord, pitch):
    return ((coord / pitch + 0.5) % 1.0 - 0.5) * pitch


def rivet_row(along, across, offset=0.0):
    """Dome-shaped rivet heads on a row `across` metres from a line, spaced along it."""
    d2 = (np.abs(across) - offset) ** 2 + signed_to_grid(along, RIVET_PITCH) ** 2
    return np.clip(1.0 - d2 / RIVET_R ** 2, 0.0, 1.0)


def normal_map(height, metres_per_px_u, metres_per_px_v, depth=0.0015):
    gy, gx = np.gradient(height * depth)
    n = np.dstack((-gx / metres_per_px_u, -gy / metres_per_px_v, np.ones_like(height)))
    n /= np.linalg.norm(n, axis=2, keepdims=True)
    return (n * 0.5 + 0.5).astype(np.float32)


def fuselage_layers(t0, t1):
    w, h = FUSELAGE_SIZE
    U, V = grid(w, h)
    t = t0 + U * (t1 - t0)
    x = t * af.L  # metres from nose
    a = V * 2 * np.pi - np.pi  # 0 = crown, +-pi = belly
    arc = np.abs(a) * radius_np(t)  # metres from crown, mirrored left/right

    m = {
        "belly": arc > 3.2,
        "stripe1": (arc > 2.45) & (arc < 2.58),
        "stripe2": (arc > 2.62) & (arc < 2.70),
    }
    first, last, count = 0.31 * af.L, 0.69 * af.L, 26  # 26 windows per side over the 79 ft cabin
    pitch = (last - first) / (count - 1)
    k = np.clip(np.round((x - first) / pitch), 0, count - 1)
    dx = x - (first + k * pitch)
    m["glass"] = (((dx / 0.11) ** 4 + ((arc - 2.05) / 0.17) ** 4) < 1) | af.in_visor(x, a)

    door_edge = np.zeros(U.shape, dtype=bool)
    for door_x in (16.5, 44.0):
        outer = (np.abs(x - door_x) < 0.45) & (np.abs(arc - 1.85) < 0.92)
        inner = (np.abs(x - door_x) < 0.42) & (np.abs(arc - 1.85) < 0.89)
        door_edge |= outer & ~inner
    m["door_edge"] = door_edge

    skin = x > 3.0  # no seams or rivets on the nose cone
    frame_d = signed_to_grid(x, FRAME_PITCH)
    seam_d = signed_to_grid(x, FRAME_PITCH * SEAM_EVERY)
    groove = (np.abs(seam_d) < 0.006) & skin
    for s in SEAM_ARCS:
        groove |= (np.abs(arc - s) < 0.006) & skin
    groove |= door_edge

    rivets = rivet_row(arc, frame_d, offset=0.025)
    for s in STRINGER_ARCS:
        rivets = np.maximum(rivets, rivet_row(x, arc - s))
    rivets *= skin & ~m["glass"]

    height = rivets - groove.astype(np.float32)
    rough = np.where(m["glass"], 0.05, 0.35).astype(np.float32)
    comp = np.dstack((np.ones_like(rough), rough, np.zeros_like(rough)))
    circumference = 2 * np.pi * af.R
    norm = normal_map(height, (t1 - t0) * af.L / w, circumference / h)
    return m, comp, norm


def fuselage_albedo(m, livery):
    col = np.empty(m["belly"].shape + (3,), dtype=np.float32)
    col[:] = livery["body"]
    col[m["belly"]] = livery["belly"]
    col[m["stripe1"]] = livery["stripe1"]
    col[m["stripe2"]] = livery["stripe2"]
    col[m["glass"]] = GLASS
    col[m["door_edge"]] *= 0.6
    return col


def wing_layers():
    U, V = grid(WING_SIZE, WING_SIZE)
    f = U
    t = WING_T0 + V * (WING_T1 - WING_T0)
    le_t, te_t = interp_np(af.WING_LE, f), interp_np(af.WING_TE, f)
    from_le = (t - le_t) * af.L
    to_te = (te_t - t) * af.L
    chord = (te_t - le_t) * af.L
    span = f * af.HALF
    inside = (from_le > 0) & (to_te > 0)

    leading = inside & (from_le < 0.35)
    groove = np.abs(to_te - af.HINGE_FROM_TE) < 0.012
    for _, f0, f1 in af.SURFACES:
        for edge in (f0, f1):
            groove |= (np.abs(span - edge * af.HALF) < 0.006) & (to_te < af.HINGE_FROM_TE) & (to_te > 0)
    groove |= np.abs(from_le - 0.35) < 0.012

    rivets = np.zeros(U.shape, dtype=np.float32)
    for frac in (0.15, 0.45, 0.70):  # spars
        rivets = np.maximum(rivets, rivet_row(span, from_le - frac * chord))
    rivets = np.maximum(rivets, rivet_row(span, to_te - af.HINGE_FROM_TE, offset=0.03))
    rivets = np.maximum(rivets, rivet_row(from_le, signed_to_grid(span, RIB_PITCH)))  # ribs
    rivets *= inside & ~leading

    rough = np.where(leading, 0.25, 0.4).astype(np.float32)
    metal = leading.astype(np.float32)
    comp = np.dstack((np.ones_like(rough), rough, metal))
    norm = normal_map(rivets - groove.astype(np.float32),
                      af.HALF / WING_SIZE, (WING_T1 - WING_T0) * af.L / WING_SIZE)
    return {"leading": leading}, comp, norm


def wing_albedo(m, livery):
    col = np.empty(m["leading"].shape + (3,), dtype=np.float32)
    col[:] = livery["wing"]
    col[m["leading"]] = LE_METAL
    return col


def fin_layers():
    U, V = grid(FIN_SIZE, FIN_SIZE)
    y = U * (FIN_T1 - FIN_T0) * af.L
    z = V * 6.0
    band = np.abs(V - (0.1 + 0.8 * U)) < 0.06
    groove = np.abs(U - 0.78) < 0.002  # rudder hinge line
    rivets = np.maximum(rivet_row(z, signed_to_grid(y, RIB_PITCH)), rivet_row(y, signed_to_grid(z, RIB_PITCH)))
    rough = np.full(U.shape, 0.3, dtype=np.float32)
    comp = np.dstack((np.ones_like(rough), rough, np.zeros_like(rough)))
    norm = normal_map(rivets - groove.astype(np.float32),
                      (FIN_T1 - FIN_T0) * af.L / FIN_SIZE, 6.0 / FIN_SIZE)
    return {"band": band}, comp, norm


def fin_albedo(m, livery):
    col = np.empty(m["band"].shape + (3,), dtype=np.float32)
    col[:] = livery["fin"]
    col[m["band"]] = livery["fin_band"]
    return col


def solid(color, size=64):
    col = np.empty((size, size, 3), dtype=np.float32)
    col[:] = color
    return col


def solid_comp(rough, size=64):
    return np.dstack((np.ones((size, size)), np.full((size, size), rough), np.zeros((size, size)))).astype(np.float32)


def flat_normal(size=64):
    n = np.empty((size, size, 3), dtype=np.float32)
    n[:] = (0.5, 0.5, 1.0)
    return n


# --- Image output -----------------------------------------------------------

def write_png(name, rgb, path, non_color, keep):
    """Write rgb to a PNG; return the Blender image if keep, else remove it after saving."""
    height, width, _ = rgb.shape
    img = bpy.data.images.get(name) if keep else None
    if img and tuple(img.size) != (width, height):
        bpy.data.images.remove(img)
        img = None
    if img is None:
        img = bpy.data.images.new(name if keep else f"_tmp_{name}", width, height, alpha=False)
    if non_color:
        img.colorspace_settings.name = "Non-Color"
    rgba = np.concatenate((rgb, np.ones((height, width, 1), dtype=np.float32)), axis=2)
    img.pixels.foreach_set(rgba.ravel())
    path.parent.mkdir(parents=True, exist_ok=True)
    img.filepath_raw = str(path)
    img.file_format = "PNG"
    img.save()
    if keep:
        return img
    bpy.data.images.remove(img)
    return None


def texture_set(root, prefix, layers, albedo):
    masks, comp, norm = layers
    common = root / "common"
    images = {}
    for livery_name, livery in LIVERIES.items():
        keep = livery_name == DEFAULT_LIVERY
        img = write_png(f"{prefix}_ALBD", albedo(masks, livery), root / livery_name / f"{prefix}_ALBD.png",
                        non_color=False, keep=keep)
        if keep:
            images["albd"] = img
    images["comp"] = write_png(f"{prefix}_COMP", comp, common / f"{prefix}_COMP.png", non_color=True, keep=True)
    images["norm"] = write_png(f"{prefix}_NORM", norm, common / f"{prefix}_NORM.png", non_color=True, keep=True)
    return images["albd"], images["comp"], images["norm"]


# --- Materials --------------------------------------------------------------

def material(
    name,
    color=(1.0, 1.0, 1.0),
    metallic=1.0,
    rough=1.0,
    alpha=1.0,
    maps=None,
    kind="msfs_standard",
):
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    mat.use_nodes = True  # the MSFS add-on writes into the node tree
    mat.msfs_material_type = kind
    mat.msfs_base_color_factor = (*color, alpha)
    mat.msfs_metallic_factor = metallic
    mat.msfs_roughness_factor = rough
    if alpha < 1.0:
        mat.msfs_alpha_mode = "BLEND"
    if maps:
        albd, comp, norm = maps
        mat.msfs_base_color_texture = albd
        mat.msfs_occlusion_metallic_roughness_texture = comp
        mat.msfs_normal_texture = norm
    return mat


def assign(obj, *mats):
    obj.data.materials.clear()
    for mat in mats:
        obj.data.materials.append(mat)


def main():
    coll = bpy.data.collections.get(af.COLLECTION)
    if coll is None:
        raise SystemExit(f"Collection '{af.COLLECTION}' not found; run build_airframe.py first.")
    if not hasattr(bpy.types.Material, "msfs_material_type"):
        raise SystemExit("MSFS 2024 glTF add-on is not enabled in Blender.")

    root = Path(bpy.path.abspath("//textures"))
    objects = {o.name: o for o in coll.all_objects if o.type == "MESH"}

    fuselage_mats = []
    for i, (t0, t1) in enumerate(FUSELAGE_SECTIONS, start=1):
        maps = texture_set(root, f"OVT_FUSELAGE{i}", fuselage_layers(t0, t1), fuselage_albedo)
        fuselage_mats.append(material(f"OVT_Fuselage_{i}", maps=maps))
    wing = material("OVT_Wing", maps=texture_set(root, "OVT_WING", wing_layers(), wing_albedo))
    fin = material("OVT_Fin", maps=texture_set(root, "OVT_FIN", fin_layers(), fin_albedo))

    def solid_set(prefix, key, rough, size=4096):
        return texture_set(root, prefix, ({}, solid_comp(rough, size), flat_normal(size)),
                           lambda _m, livery: solid(livery[key], size))

    belly = material("OVT_Belly", maps=solid_set("OVT_BELLY", "belly", 0.35))
    nacelle = material("OVT_Nacelle", maps=solid_set("OVT_NACELLE", "nacelle", 0.35))
    internal = material("OVT_EngineInternal", color=(0.12, 0.12, 0.13), metallic=0.6, rough=0.5)
    engine_metal = material("OVT_EngineMetal", color=(0.62, 0.63, 0.65), metallic=1.0, rough=0.3)
    fan = material("OVT_FanBlade", color=(0.14, 0.15, 0.16), metallic=0.95, rough=0.24)
    fan_edge = material("OVT_FanEdge", color=(0.72, 0.74, 0.76), metallic=1.0, rough=0.16)
    stator = material("OVT_Stator", color=(0.42, 0.44, 0.46), metallic=0.98, rough=0.28)
    acoustic = material("OVT_AcousticLiner", color=(0.08, 0.085, 0.09), metallic=0.45, rough=0.62)
    fan_case = material("OVT_FanCase", color=(0.18, 0.19, 0.20), metallic=0.9, rough=0.30)
    gear_metal = material("OVT_GearMetal", color=(0.55, 0.56, 0.58), metallic=1.0, rough=0.4)
    chrome = material("OVT_Chrome", color=(0.9, 0.9, 0.92), metallic=1.0, rough=0.08)
    tire = material("OVT_Tire", color=(0.03, 0.03, 0.03), metallic=0.0, rough=0.85, kind="msfs_tire")
    windshield = material(
        "OVT_Windshield",
        color=(0.035, 0.065, 0.09),
        metallic=0.0,
        rough=0.08,
        alpha=0.28,
        kind="msfs_glass",
    )
    windshield_frame = material(
        "OVT_WindshieldFrame",
        color=(0.025, 0.03, 0.035),
        metallic=0.45,
        rough=0.18,
    )
    nose_metal = material(
        "OVT_NoseMetal",
        color=(0.55, 0.57, 0.60),
        metallic=1.0,
        rough=0.24,
    )
    seam = material(
        "OVT_NoseSeam",
        color=(0.08, 0.09, 0.10),
        metallic=0.1,
        rough=0.55,
    )

    wing_parts = [o for n, o in objects.items()
                  if n.startswith((
                      "wing_", "wing_root_fillet_", "flap_", "elevon_",
                      "spoiler_", "slat_",
                  ))]
    for obj in wing_parts:
        assign_uvs(obj, wing_uv)
    fin_parts = [objects["fin"], objects["rudder"]]
    fin_uv = fin_uv_factory(fin_parts)
    for obj in fin_parts:
        assign_uvs(obj, fin_uv)

    for name, obj in objects.items():
        if name == "fuselage":
            assign(obj, *fuselage_mats)
            fuselage_uvs(obj)  # after assign(): clearing material slots resets face material indices
        elif obj in wing_parts:
            assign(obj, wing)
        elif obj in fin_parts:
            assign(obj, fin)
        elif name.startswith("nacelle_"):
            flat_uvs(obj)
            assign(obj, nacelle, internal, engine_metal)  # slot order set by build_airframe
        elif name.startswith("pylon_") or name.startswith("htail_"):
            flat_uvs(obj)
            assign(obj, nacelle)
        elif name.startswith("WINDSHIELD_") and not name.startswith(("WINDSHIELD_FRAME_", "WINDSHIELD_MULLION_")):
            flat_uvs(obj)
            assign(obj, windshield)
        elif name.startswith(("WINDSHIELD_FRAME_", "WINDSHIELD_MULLION_")):
            flat_uvs(obj)
            assign(obj, windshield_frame)
        elif name.startswith(("pitot_", "aoa_vane_", "probe_tat_", "antenna_")):
            assign(obj, nose_metal)
        elif name == "nose_radome_seam":
            assign(obj, seam)
        elif name.startswith("ENGINE_Turbine_"):
            assign(obj, fan)
        elif name.startswith("engine_stator_"):
            assign(obj, stator)
        elif name.startswith(("engine_spinner_", "engine_spinner_rings_", "engine_fan_case_")):
            assign(obj, fan_case, fan_edge)
        elif name.startswith(("engine_acoustic_liner_", "engine_liner_panel_seams_")):
            assign(obj, acoustic)
        elif name.startswith((
            "exhaust_cone_", "reverser_", "engine_intake_lip_",
            "engine_reverser_cascade_", "engine_bypass_exit_",
        )):
            assign(obj, engine_metal)
        elif name == "belly_fairing" or "_door" in name:
            flat_uvs(obj)
            assign(obj, belly)
        elif name.startswith("door_"):
            flat_uvs(obj)
            assign(obj, belly)
        elif "_wheel_" in name and name.endswith("_brake"):
            assign(obj, engine_metal)
        elif "_wheel_" in name and not name.endswith("_hub"):
            assign(obj, tire)
        elif name.endswith("_rod"):
            assign(obj, chrome)
        elif name.startswith("gear_"):
            assign(obj, gear_metal)

    unassigned = [n for n, o in objects.items() if not o.data.materials]
    print(f"TEXTURES root={root} liveries={list(LIVERIES)} unassigned={unassigned}")

    if bpy.data.filepath:
        bpy.ops.wm.save_mainfile()


if __name__ == "__main__":
    main()
