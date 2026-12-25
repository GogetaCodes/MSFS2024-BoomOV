"""Build an original ultra-luxury 80-seat Overture cabin."""

from __future__ import annotations

import importlib
import math
import sys
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Quaternion, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_airframe as af  # noqa: E402

af = importlib.reload(af)

INTERIOR_COLLECTION = "Overture_Cockpit"
CABIN_FROM, CABIN_TO = 12.0, 50.0
ROWS, SEATS_PER_ROW = 20, 4
SEAT_X = (-1.03, -0.43, 0.43, 1.03)
FLOOR_Z = -0.56
CEILING_Z = 1.20


def y_at(metres_from_nose):
    return metres_from_nose - af.L / 2


def material(name, color, rough=0.5, metallic=0.0, emissive=None, alpha=None, kind="msfs_standard"):
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    mat.use_nodes = True
    mat.msfs_material_type = kind
    mat.msfs_base_color_factor = (*color, 1.0 if alpha is None else alpha)
    mat.msfs_roughness_factor = rough
    mat.msfs_metallic_factor = metallic
    if emissive:
        mat.msfs_emissive_factor = emissive
        mat.msfs_emissive_scale = 0.8
    if alpha is not None:
        mat.msfs_alpha_mode = "BLEND"
    return mat


def textured_material(name, color, rough, metallic=0.0, texture_kind="leather"):
    mat = material(name, color, rough, metallic)
    size = 512
    u, v = np.meshgrid(
        np.arange(size, dtype=np.float32),
        np.arange(size, dtype=np.float32),
    )
    rng = np.random.default_rng(sum(ord(char) for char in name))
    noise = rng.normal(0.0, 1.0, (size, size)).astype(np.float32)
    if texture_kind == "leather":
        pattern = (
            0.55 * np.sin(u * 0.31) * np.sin(v * 0.29)
            + 0.30 * np.sin((u + v) * 0.71)
            + 0.15 * noise
        )
    elif texture_kind == "wood":
        pattern = 0.72 * np.sin((u * 0.055) + noise * 0.4) + 0.28 * noise
    elif texture_kind == "stone":
        pattern = 0.50 * np.sin((u + v) * 0.045) + 0.50 * noise
    else:
        pattern = 0.82 * np.sin(u * 0.018) + 0.18 * noise
    rgb = np.clip(
        np.asarray(color, dtype=np.float32)[None, None, :]
        * (1.0 + 0.055 * pattern[:, :, None]),
        0.0,
        1.0,
    )
    image = bpy.data.images.get(f"{name}_ALBD") or bpy.data.images.new(
        f"{name}_ALBD", size, size, alpha=False
    )
    rgba = np.concatenate(
        (rgb, np.ones((size, size, 1), dtype=np.float32)), axis=2
    )
    image.colorspace_settings.name = "sRGB"
    image.pixels.foreach_set(rgba.ravel())
    root = Path(bpy.path.abspath("//textures/cabin"))
    root.mkdir(parents=True, exist_ok=True)
    image.filepath_raw = str(root / f"{name}_ALBD.png")
    image.file_format = "PNG"
    image.save()
    mat.msfs_base_color_texture = image
    return mat


def rounded_box(coll, name, center, size, mat, radius=0.025, parent=None, rotation=(0, 0, 0)):
    bm = bmesh.new()
    af.add_box(bm, center, size)
    bmesh.ops.bevel(
        bm, geom=list(bm.faces), offset=min(radius, min(size) * 0.45),
        segments=3, affect="EDGES", profile=0.5
    )
    obj = af.finish(coll, name, bm, origin=center, parent=parent)
    obj.rotation_euler = tuple(math.radians(value) for value in rotation)
    obj.data.materials.append(mat)
    obj["projected"] = True
    return obj


def tube(coll, name, start, end, radius, mat, parent=None):
    bm = bmesh.new()
    af.add_cylinder(bm, start, end, radius, 16)
    obj = af.finish(coll, name, bm, origin=start, parent=parent)
    obj.data.materials.append(mat)
    obj["projected"] = True
    return obj


def shell(coll, materials):
    pearl, stone, metal, dark = (
        materials["pearl"], materials["stone"], materials["metal"], materials["dark"]
    )
    stations = 76
    segments = 48
    grid = []
    for index in range(stations + 1):
        from_nose = CABIN_FROM + (CABIN_TO - CABIN_FROM) * index / stations
        t = from_nose / af.L
        width_scale, height_scale = af.section_shape(t)
        radius = af.radius(t) - 0.07
        zc = af.center_z(t)
        grid.append([])
        for angle_index in range(segments):
            angle = 2 * math.pi * angle_index / segments
            grid[-1].append(Vector((
                radius * width_scale * math.cos(angle),
                y_at(from_nose),
                zc + radius * height_scale * math.sin(angle),
            )))

    bm = bmesh.new()
    vertices = [[bm.verts.new(tuple(point)) for point in row] for row in grid]
    for left, right in zip(vertices, vertices[1:]):
        for index in range(segments):
            nxt = (index + 1) % segments
            bm.faces.new((left[nxt], left[index], right[index], right[nxt]))
    skin = af.finish(coll, "cabin_inner_shell", bm, origin=(0, y_at(CABIN_FROM), 0), recalc=False)
    skin.data.materials.append(pearl)

    for side in (-1, 1):
        for bay in range(10):
            bay_from = CABIN_FROM + bay * 3.8
            rounded_box(
                coll, f"cabin_lower_trim_{'L' if side > 0 else 'R'}_{bay + 1:02d}",
                (side * 1.35, y_at(bay_from + 1.85), FLOOR_Z + 0.25),
                (0.08, 3.70, 0.32), stone, 0.035
            )
        rounded_box(
            coll, f"cabin_dado_rail_{'L' if side > 0 else 'R'}",
            (side * 1.31, y_at((CABIN_FROM + CABIN_TO) / 2), 0.12),
            (0.035, CABIN_TO - CABIN_FROM, 0.035), metal, 0.012
        )

    rounded_box(
        coll, "cabin_floor", (0, y_at((CABIN_FROM + CABIN_TO) / 2), FLOOR_Z),
        (2.70, CABIN_TO - CABIN_FROM, 0.05), dark, 0.02
    )
    rounded_box(
        coll, "cabin_aisle", (0, y_at((CABIN_FROM + CABIN_TO) / 2), FLOOR_Z + 0.035),
        (0.30, CABIN_TO - CABIN_FROM, 0.035), stone, 0.012
    )
    rounded_box(
        coll, "cabin_ceiling", (0, y_at((CABIN_FROM + CABIN_TO) / 2), CEILING_Z),
        (2.45, CABIN_TO - CABIN_FROM, 0.10), pearl, 0.04
    )


def windows(coll, glass, trim, light):
    for side in (-1, 1):
        for row in range(ROWS):
            from_nose = CABIN_FROM + 1.0 + row * (CABIN_TO - CABIN_FROM - 2.0) / (ROWS - 1)
            y = y_at(from_nose)
            rounded_box(
                coll,
                f"cabin_window_{'L' if side > 0 else 'R'}_{row + 1:02d}",
                (side * 1.39, y, 0.45), (0.035, 0.48, 0.62), glass, 0.10
            )
            rounded_box(
                coll,
                f"cabin_window_reveal_{'L' if side > 0 else 'R'}_{row + 1:02d}",
                (side * 1.36, y, 0.45), (0.055, 0.56, 0.70), trim, 0.11
            )
            rounded_box(
                coll,
                f"cabin_window_light_{'L' if side > 0 else 'R'}_{row + 1:02d}",
                (side * 1.31, y, 0.72), (0.025, 0.25, 0.025), light, 0.01
            )


def bins_and_lighting(coll, materials):
    pearl, metal, light = materials["pearl"], materials["metal"], materials["ambient"]
    for side in (-1, 1):
        for index in range(10):
            from_nose = CABIN_FROM + 2.0 + index * 3.5
            rounded_box(
                coll, f"cabin_overhead_bin_{'L' if side > 0 else 'R'}_{index + 1:02d}",
                (side * 0.86, y_at(from_nose), 0.82), (0.58, 3.30, 0.34),
                pearl, 0.12, rotation=(0, 0, -side * 10)
            )
            rounded_box(
                coll, f"cabin_bin_trim_{'L' if side > 0 else 'R'}_{index + 1:02d}",
                (side * 0.58, y_at(from_nose), 0.67), (0.035, 3.15, 0.028),
                metal, 0.012
            )
            rounded_box(
                coll, f"cabin_ambient_strip_{'L' if side > 0 else 'R'}_{index + 1:02d}",
                (side * 0.61, y_at(from_nose), 0.82), (0.018, 3.05, 0.018),
                light, 0.008
            )
        for index in range(7):
            from_nose = CABIN_FROM + 3.0 + index * 5.0
            rounded_box(
                coll, f"cabin_ceiling_light_{'L' if side > 0 else 'R'}_{index + 1:02d}",
                (side * 0.24, y_at(from_nose), CEILING_Z - 0.065),
                (0.06, 1.20, 0.02), light, 0.008
            )


def seat(coll, number, row, column, x, y, materials):
    leather, piping, metal, textile, screen, stone = (
        materials["leather"], materials["piping"], materials["metal"],
        materials["textile"], materials["screen"], materials["stone"]
    )
    root = bpy.data.objects.new(f"CABIN_SEAT_{number:03d}", None)
    root.empty_display_size = 0.08
    root.location = (x, y, FLOOR_Z)
    root["projected"] = True
    coll.objects.link(root)

    rounded_box(coll, f"{root.name}_pedestal", (x, y, FLOOR_Z + 0.08),
                (0.28, 0.28, 0.16), metal, 0.045, root)
    rounded_box(coll, f"{root.name}_cushion", (x, y - 0.02, FLOOR_Z + 0.31),
                (0.43, 0.50, 0.15), leather, 0.10, root)
    rounded_box(coll, f"{root.name}_back", (x, y + 0.24, FLOOR_Z + 0.72),
                (0.46, 0.14, 0.78), leather, 0.10, root, (8, 0, 0))
    rounded_box(coll, f"{root.name}_headrest", (x, y + 0.31, FLOOR_Z + 1.15),
                (0.39, 0.13, 0.20), leather, 0.07, root, (8, 0, 0))
    rounded_box(coll, f"{root.name}_shell", (x, y + 0.33, FLOOR_Z + 0.72),
                (0.51, 0.08, 0.83), textile, 0.08, root, (8, 0, 0))
    rounded_box(coll, f"{root.name}_headrest_insert", (x, y + 0.39, FLOOR_Z + 1.15),
                (0.28, 0.025, 0.12), piping, 0.035, root, (8, 0, 0))
    for sign in (-1, 1):
        rounded_box(
            coll, f"{root.name}_arm_{sign:+d}",
            (x + sign * 0.27, y + 0.02, FLOOR_Z + 0.52),
            (0.065, 0.48, 0.065), leather, 0.028, root
        )
        tube(
            coll, f"{root.name}_arm_frame_{sign:+d}",
            (x + sign * 0.27, y - 0.18, FLOOR_Z + 0.20),
            (x + sign * 0.27, y - 0.18, FLOOR_Z + 0.50),
            0.018, metal, root
        )
    rounded_box(
        coll, f"{root.name}_console", (x, y - 0.36, FLOOR_Z + 0.48),
        (0.24, 0.23, 0.18), stone, 0.045, root
    )
    rounded_box(
        coll, f"{root.name}_privacy_outboard",
        (x + (0.29 if x > 0 else -0.29), y + 0.12, FLOOR_Z + 0.79),
        (0.038, 0.60, 0.58), leather, 0.025, root, (8, 0, 0)
    )
    rounded_box(
        coll, f"{root.name}_privacy_inboard",
        (x - (0.20 if x > 0 else -0.20), y + 0.11, FLOOR_Z + 0.69),
        (0.032, 0.56, 0.43), leather, 0.025, root, (8, 0, 0)
    )
    rounded_box(
        coll, f"{root.name}_table", (x, y - 0.48, FLOOR_Z + 0.68),
        (0.30, 0.20, 0.025), materials["wood"], 0.02, root, (-4, 0, 0)
    )
    rounded_box(
        coll, f"{root.name}_table_edge", (x, y - 0.57, FLOOR_Z + 0.70),
        (0.30, 0.012, 0.022), metal, 0.006, root, (-4, 0, 0)
    )
    rounded_box(
        coll, f"{root.name}_ife",
        (x, y + 0.40, FLOOR_Z + 0.68), (0.30, 0.018, 0.20),
        screen, 0.025, root, (8, 0, 0)
    )
    rounded_box(
        coll, f"{root.name}_footrest",
        (x, y - 0.50, FLOOR_Z + 0.13), (0.34, 0.22, 0.055),
        leather, 0.035, root, (-4, 0, 0)
    )
    tube(
        coll, f"{root.name}_seatbelt",
        (x - 0.16, y - 0.12, FLOOR_Z + 0.41),
        (x + 0.16, y - 0.12, FLOOR_Z + 0.41),
        0.012, textile, root
    )
    return root


def seating(coll, materials):
    pitch = (CABIN_TO - CABIN_FROM - 5.0) / ROWS
    seats = 0
    for row in range(ROWS):
        y = y_at(CABIN_FROM + 2.5 + pitch * row)
        for column, x in enumerate(SEAT_X, start=1):
            seats += 1
            seat(coll, seats, row + 1, column, x, y, materials)
    return seats


def monuments(coll, materials):
    pearl, stone, metal, dark, light = (
        materials["pearl"], materials["stone"], materials["metal"],
        materials["dark"], materials["ambient"]
    )
    for station, label in ((12.6, "forward_galley"), (49.2, "aft_galley")):
        y = y_at(station)
        rounded_box(coll, f"cabin_{label}", (0.77, y, 0.32),
                    (1.15, 1.20, 1.55), pearl, 0.12)
        rounded_box(coll, f"cabin_{label}_counter", (0.66, y - 0.05, 0.83),
                    (1.25, 1.02, 0.05), stone, 0.025)
        for index in range(4):
            rounded_box(coll, f"cabin_{label}_drawer_{index + 1}",
                        (0.78, y + (index - 1.5) * 0.21, 0.30),
                        (0.95, 0.13, 0.23), dark, 0.025)
            rounded_box(coll, f"cabin_{label}_pull_{index + 1}",
                        (0.46, y + (index - 1.5) * 0.21, 0.30),
                        (0.025, 0.08, 0.018), metal, 0.008)
        rounded_box(coll, f"cabin_{label}_light", (0.70, y, 1.10),
                    (0.95, 0.55, 0.02), light, 0.01)

    for station, x, name in (
        (14.0, -0.87, "forward_lavatory"),
        (48.1, -0.87, "aft_lavatory"),
    ):
        y = y_at(station)
        rounded_box(coll, f"cabin_{name}_shell", (x, y, 0.30),
                    (0.95, 1.15, 1.65), pearl, 0.12)
        rounded_box(coll, f"cabin_{name}_door", (x, y - 0.57, 0.30),
                    (0.78, 0.05, 1.52), dark, 0.04)
        rounded_box(coll, f"cabin_{name}_mirror", (x, y - 0.60, 0.70),
                    (0.38, 0.02, 0.58), light, 0.08)

    for station, label in ((11.9, "cockpit"), (50.2, "aft")):
        rounded_box(coll, f"cabin_{label}_bulkhead", (0, y_at(station), 0.28),
                    (2.75, 0.10, 1.75), pearl, 0.04)
        rounded_box(coll, f"cabin_{label}_sign", (0, y_at(station) - 0.065, 1.00),
                    (0.72, 0.025, 0.18), dark, 0.025)


def build(coll):
    materials = {
        "pearl": textured_material(
            "OVT_CabinPearlLeather", (0.68, 0.66, 0.62), 0.34,
            texture_kind="leather"
        ),
        "leather": textured_material(
            "OVT_CabinIvoryLeather", (0.35, 0.21, 0.15), 0.28,
            texture_kind="leather"
        ),
        "piping": material("OVT_CabinChampagnePiping", (0.48, 0.38, 0.20), 0.24, 0.72),
        "metal": textured_material(
            "OVT_CabinBrushedMetal", (0.52, 0.54, 0.55), 0.26, 0.82,
            texture_kind="metal"
        ),
        "stone": textured_material(
            "OVT_CabinStone", (0.20, 0.18, 0.16), 0.48,
            texture_kind="stone"
        ),
        "wood": textured_material(
            "OVT_CabinDarkWalnutTexture", (0.15, 0.065, 0.025), 0.28, 0.05,
            texture_kind="wood"
        ),
        "textile": material("OVT_CabinWovenTextile", (0.16, 0.18, 0.20), 0.82),
        "dark": material("OVT_CabinDarkWalnut", (0.055, 0.028, 0.016), 0.30, 0.08),
        "screen": material("OVT_CabinIFE", (0.008, 0.012, 0.018), 0.08,
                           emissive=(0.03, 0.09, 0.16)),
        "ambient": material("OVT_CabinAmbient", (0.84, 0.64, 0.32), 0.25,
                            emissive=(1.0, 0.56, 0.20)),
        "glass": material("OVT_CabinWindowGlass", (0.03, 0.05, 0.07), 0.05,
                          alpha=0.32, kind="msfs_glass"),
    }
    shell(coll, materials)
    windows(coll, materials["glass"], materials["metal"], materials["ambient"])
    bins_and_lighting(coll, materials)
    count = seating(coll, materials)
    monuments(coll, materials)
    print(
        f"CABIN seats={count} rows={ROWS} projected_luxury_materials={len(materials)}"
    )
    return count


def main():
    coll = bpy.data.collections.get(INTERIOR_COLLECTION)
    if coll is None:
        raise SystemExit(f"Collection {INTERIOR_COLLECTION!r} missing; run build_cockpit.py first.")
    build(coll)
    if bpy.data.filepath:
        bpy.ops.wm.save_mainfile()


if __name__ == "__main__":
    main()
