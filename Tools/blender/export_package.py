"""Export the exterior and cockpit into the MSFS package source tree.

Run inside Blender with the MSFS 2024 glTF add-on enabled, after the build_* scripts:
    bpy.ops.script.python_file_run(filepath=r"<repo>\\Tools\\blender\\export_package.py")

Uses the official multi-exporter in Collections mode: each collection below
becomes one model (LOD0 only for now). Writes into
PackageSources/boom-overture/SimObjects/Airplanes/boom-overture/:
    model/       glTF + bin + model XML (behaviors) + model.cfg
    texture/     default livery and shared maps (copied by the exporter)
    texture.<livery>/  albedo overrides for the other liveries + texture.cfg
The exporter only rewrites the <LODS> block of an existing XML, so the
behaviors injected here survive re-exports.
"""
import importlib
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_textures as tx  # noqa: E402

tx = importlib.reload(tx)

REPO = Path(__file__).resolve().parents[2]
AIRCRAFT_DIR = REPO / "PackageSources" / "boom-overture" / "SimObjects" / "Airplanes" / "boom-overture"
MODEL_DIR = AIRCRAFT_DIR / "model"
TEXTURE_DIR = AIRCRAFT_DIR / "texture"
EXTERIOR, INTERIOR = "Overture_Exterior", "Overture_Cockpit"

EXTERIOR_BEHAVIORS = """
<Behaviors>
  <Include ModelBehaviorFile="Asobo\\Exterior.xml"/>
  <Component ID="Gear">
    <UseTemplate Name="ASOBO_GEAR_Center_Template"/>
    <UseTemplate Name="ASOBO_GEAR_Left_Template"/>
    <UseTemplate Name="ASOBO_GEAR_Right_Template"/>
    <UseTemplate Name="ASOBO_GEAR_Steering_Template"/>
    <UseTemplate Name="ASOBO_GEAR_Center_Tire_Template"><NO_STILL_BLURRED_TRANSITION>True</NO_STILL_BLURRED_TRANSITION></UseTemplate>
    <UseTemplate Name="ASOBO_GEAR_Left_Tire_Template"><NO_STILL_BLURRED_TRANSITION>True</NO_STILL_BLURRED_TRANSITION></UseTemplate>
    <UseTemplate Name="ASOBO_GEAR_Right_Tire_Template"><NO_STILL_BLURRED_TRANSITION>True</NO_STILL_BLURRED_TRANSITION></UseTemplate>
  </Component>
  <Component ID="Handling">
    <UseTemplate Name="ASOBO_HANDLING_Elevator_Template"/>
    <UseTemplate Name="ASOBO_HANDLING_Aileron_Template"/>
    <UseTemplate Name="ASOBO_HANDLING_Rudder_Template"/>
    <UseTemplate Name="ASOBO_HANDLING_Flaps_Template"/>
  </Component>
  <Component ID="Engines">
{engines}
{reversers}
  </Component>
  <Component ID="Doors">
{doors}
  </Component>
  <Component ID="SecondarySurfaces">
    <UseTemplate Name="ASOBO_GT_Anim_Code">
      <ANIM_NAME>HANDLING_Spoilers</ANIM_NAME>
      <ANIM_CODE>(A:SPOILERS HANDLE POSITION, percent)</ANIM_CODE>
    </UseTemplate>
{slats}
  </Component>
</Behaviors>
"""
ENGINE_BEHAVIOR = """    <Component ID="ENGINE_Turbine_{n}" Node="ENGINE_Turbine_{n}">
      <UseTemplate Name="ASOBO_ENGINE_Turbine_Rotation_Template"><ID>{n}</ID><ANIM_NAME>ENGINE_Turbine_{n}</ANIM_NAME></UseTemplate>
    </Component>"""
REVERSER_BEHAVIOR = """    <Component ID="ENGINE_Reverser_{n}" Node="reverser_{n}">
      <UseTemplate Name="ASOBO_GT_Anim_Code">
        <ANIM_NAME>ENGINE_Reverser_{n}</ANIM_NAME>
        <ANIM_CODE>(A:TURB ENG REVERSE NOZZLE PERCENT:{n}, percent)</ANIM_CODE>
      </UseTemplate>
    </Component>"""
DOOR_BEHAVIOR = """    <Component ID="{animation}" Node="{node}">
      <UseTemplate Name="ASOBO_GT_Anim_Code">
        <ANIM_NAME>{animation}</ANIM_NAME>
        <ANIM_CODE>(L:OVT_{lvar}, number) 100 *</ANIM_CODE>
      </UseTemplate>
    </Component>"""
SLAT_BEHAVIOR = """    <UseTemplate Name="ASOBO_GT_Anim_Code">
      <ANIM_NAME>HANDLING_Slat_{side}</ANIM_NAME>
      <ANIM_CODE>(A:TRAILING EDGE FLAPS {side} PERCENT, percent)</ANIM_CODE>
    </UseTemplate>"""

INTERIOR_BEHAVIORS = """
<Behaviors>
  <Include ModelBehaviorFile="Asobo\\Generic.xml"/>
  <Component ID="Throttles">
{levers}
  </Component>
</Behaviors>
"""
LEVER_BEHAVIOR = """    <UseTemplate Name="ASOBO_GT_Anim_Code">
      <ANIM_NAME>LEVER_THROTTLE_{n}</ANIM_NAME>
      <ANIM_CODE>(A:GENERAL ENG THROTTLE LEVER POSITION:{n}, percent) 0 max</ANIM_CODE>
    </UseTemplate>"""


def configure_exporter(scene, enabled_groups=(EXTERIOR, INTERIOR), exterior_file_name=EXTERIOR):
    from io_scene_gltf2_msfs_2024.io.exp import export_settings, lod_groups

    scene.msfs_export_mode = "COLLECTIONS"
    scene.msfs_background_export = False
    export_settings.init_setting_presets(scene)
    preset = export_settings.get_scene_settings_presets(scene)[0]
    preset.export_keep_originals = False
    preset.export_texture_dir = "../texture"  # relative to the model folder
    preset.export_animation_mode = "NLA_TRACKS"
    lod_groups.reload_lod_groups(scene, reset=True)

    exported = []
    for group in lod_groups.get_scene_lod_groups(scene):
        enabled = group.name in enabled_groups
        group.enabled = enabled
        if not enabled:
            continue
        group.folder_path = str(MODEL_DIR) + "\\"
        group.generate_xml = True
        group.autogenerate_lods = False
        group.settings_preset = preset.name
        for lod in group.lods:
            lod.enabled = True
            lod.file_name = exterior_file_name if group.name == EXTERIOR else group.name
        exported.append(group.name)
    missing = set(enabled_groups) - set(exported)
    if missing:
        raise SystemExit(f"Collections not found for export: {sorted(missing)}")


def inject_behaviors(xml_path, behaviors_xml):
    tree = ET.parse(xml_path)
    root = tree.getroot()
    existing = root.find("Behaviors")
    if existing is not None:
        root.remove(existing)
    root.append(ET.fromstring(behaviors_xml))
    ET.indent(tree, space="  ")
    tree.write(xml_path, encoding="utf-8", xml_declaration=True)
    return True


def write_liveries():
    """Copy each non-default livery's albedo maps into texture.<livery> with a fallback to texture/."""
    src_root = Path(bpy.path.abspath("//textures"))
    written = []
    for livery in tx.LIVERIES:
        if livery == tx.DEFAULT_LIVERY:
            continue
        dest = AIRCRAFT_DIR / f"texture.{livery}"
        dest.mkdir(parents=True, exist_ok=True)
        for png in (src_root / livery).glob("*_ALBD.png"):
            shutil.copy2(png, dest / png.name)
            sidecar = TEXTURE_DIR / f"{png.name}.xml"  # texture settings written by the exporter
            if sidecar.exists():
                shutil.copy2(sidecar, dest / sidecar.name)
        (dest / "texture.cfg").write_text("[fltsim]\nfallback.1=..\\texture\n", encoding="utf-8")
        written.append(dest.name)
    return written


def main():
    scene = bpy.context.scene
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    TEXTURE_DIR.mkdir(parents=True, exist_ok=True)
    configure_exporter(scene)

    result = bpy.ops.msfs2024.multi_export_gltf(export_mode="COLLECTIONS")
    for name in (EXTERIOR, INTERIOR):
        if not (MODEL_DIR / f"{name}.gltf").exists():
            raise SystemExit(f"Export failed ({result}): {name}.gltf was not written")

    engines = "\n".join(ENGINE_BEHAVIOR.format(n=n) for n in range(1, 5))
    reversers = "\n".join(REVERSER_BEHAVIOR.format(n=n) for n in range(1, 5))
    doors = "\n".join(DOOR_BEHAVIOR.format(
        animation=f"DOOR_{name}", node=name, lvar=name.upper()
    ) for name in (
        "door_passenger_L_1", "door_passenger_L_2", "door_service_L",
        "door_cargo_R_1", "door_cargo_R_2",
    ))
    slats = "\n".join(SLAT_BEHAVIOR.format(side=side) for side in ("LEFT", "RIGHT"))
    levers = "\n".join(LEVER_BEHAVIOR.format(n=n) for n in range(1, 5))
    injected = [
        inject_behaviors(
            MODEL_DIR / f"{EXTERIOR}.xml",
            EXTERIOR_BEHAVIORS.format(
                engines=engines, reversers=reversers, doors=doors, slats=slats
            ),
        ),
        inject_behaviors(MODEL_DIR / f"{INTERIOR}.xml", INTERIOR_BEHAVIORS.format(levers=levers)),
    ]
    (MODEL_DIR / "model.cfg").write_text(
        f"[models]\nnormal={EXTERIOR}.xml\ninterior={INTERIOR}.xml\n", encoding="utf-8")
    liveries = write_liveries()

    files = sorted(p.name for p in MODEL_DIR.iterdir())
    textures = len(list(TEXTURE_DIR.glob("*.png")))
    print(f"EXPORT model={files} textures={textures} behaviors_injected={injected} liveries={liveries}")


if __name__ == "__main__":
    main()
