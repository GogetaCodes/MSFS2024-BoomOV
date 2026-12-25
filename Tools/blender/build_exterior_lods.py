"""Generate original, decimated MSFS exterior LODs from the production scene."""

from __future__ import annotations

import importlib
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import bpy
import bmesh

sys.path.insert(0, str(Path(__file__).resolve().parent))
import export_package as package_export  # noqa: E402

package_export = importlib.reload(package_export)

LEVELS = (
    (1, 0.55, 90),
    (2, 0.25, 35),
    (3, 0.10, 0),
)
MAJOR_SURFACES = {
    "fuselage", "belly_fairing", "wing_L", "wing_R",
    "nacelle_1", "nacelle_2", "nacelle_3", "nacelle_4",
}
DISTANT_DETAILS = (
    "antenna_", "probe_tat_", "pitot_", "aoa_vane_", "_hydraulic_hose_",
    "_fitting_", "_brake", "engine_reverser_cascade_", "WINDSHIELD_MULLION_",
    "LIGHT_", "FX_",
)


def simplify_exterior(ratio, level):
    collection = bpy.data.collections.get(package_export.EXTERIOR)
    if collection is None:
        raise SystemExit(f"Collection '{package_export.EXTERIOR}' not found.")
    removed = 0
    for obj in list(collection.all_objects):
        if obj.type != "MESH":
            continue
        name = obj.name
        hide_distant = level >= 3 and (
            any(token in name for token in DISTANT_DETAILS)
            or len(obj.data.vertices) < 12
        )
        if hide_distant and name not in MAJOR_SURFACES:
            obj.hide_render = True
            removed += 1
            continue
        if name not in MAJOR_SURFACES:
            continue
        modifier = obj.modifiers.new(name=f"LOD{level}_Decimate", type="DECIMATE")
        modifier.decimate_type = "COLLAPSE"
        modifier.ratio = ratio
        modifier.use_collapse_triangulate = True
        bpy.context.view_layer.objects.active = obj
        obj.select_set(True)
        bpy.ops.object.modifier_apply(modifier=modifier.name)
        obj.select_set(False)
        mesh = bmesh.new()
        mesh.from_mesh(obj.data)
        bmesh.ops.remove_doubles(mesh, verts=mesh.verts, dist=1e-6)
        bmesh.ops.dissolve_degenerate(mesh, edges=mesh.edges, dist=1e-6)
        bmesh.ops.recalc_face_normals(mesh, faces=mesh.faces)
        mesh.to_mesh(obj.data)
        mesh.free()
        obj.data.update()
    return len([obj for obj in collection.all_objects if obj.type == "MESH"]), removed


def export_level(level):
    scene = bpy.context.scene
    file_name = f"{package_export.EXTERIOR}_LOD{level}"
    package_export.configure_exporter(
        scene, enabled_groups=(package_export.EXTERIOR,), exterior_file_name=file_name
    )
    result = bpy.ops.msfs2024.multi_export_gltf(export_mode="COLLECTIONS")
    expected = package_export.MODEL_DIR / f"{file_name}.gltf"
    if not expected.exists():
        raise SystemExit(f"LOD{level} export failed ({result}): {expected} was not written")
    print(f"EXTERIOR_LOD level={level} file={expected.name}")


def write_lod_index():
    xml_path = package_export.MODEL_DIR / f"{package_export.EXTERIOR}.xml"
    tree = ET.parse(xml_path)
    root = tree.getroot()
    lods = root.find("LODS")
    if lods is None:
        lods = ET.Element("LODS")
        root.insert(0, lods)
    for child in list(lods):
        lods.remove(child)
    for min_size, suffix in (
        (120, ""),
        (60, "_LOD1"),
        (25, "_LOD2"),
        (0, "_LOD3"),
    ):
        ET.SubElement(
            lods,
            "LOD",
            minSize=str(min_size),
            ModelFile=f"{package_export.EXTERIOR}{suffix}.gltf",
        )
    ET.indent(tree, space="  ")
    tree.write(xml_path, encoding="utf-8", xml_declaration=True)
    print(f"EXTERIOR_LOD index={xml_path.name} levels=4")


def main():
    if not bpy.data.filepath:
        raise SystemExit("Save the production .blend file before generating LODs.")
    base_path = Path(bpy.data.filepath).resolve()
    bpy.ops.wm.save_mainfile()
    for level, ratio, _min_size in LEVELS:
        bpy.ops.wm.open_mainfile(filepath=str(base_path))
        meshes, removed = simplify_exterior(ratio, level)
        export_level(level)
        print(
            f"EXTERIOR_LOD_SIMPLIFY level={level} ratio={ratio:.2f} "
            f"meshes={meshes} hidden={removed}"
        )
    bpy.ops.wm.open_mainfile(filepath=str(base_path))
    write_lod_index()
    bpy.ops.wm.save_mainfile()


if __name__ == "__main__":
    main()
