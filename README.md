# MSFS Boom Overture

An open MSFS 2024 add-on project for a high-detail Boom Overture-inspired
aircraft. The target is original community-quality work benchmarked to the
visual and systems depth of the FlyByWire A380, using public data where
available and clearly labelled engineering estimates where it is not.

## Current milestone

- MSFS package definition and source layout
- Editable flight, engine, systems, and camera configuration
- Public, estimated, and creative values kept in a machine-readable profile
- A validator for package structure and data-provenance rules
- A [high-detail modeling and production scope](MODELING-SCOPE.md)
- Placeholder markers for the missing exterior and cockpit models

The project does **not** currently claim to reproduce proprietary Boom
Supersonic performance data or to be an installable, visible aircraft in the
simulator. A placeholder or licensed 3D model must be supplied before packaging
and simulator testing.

## Project layout

- `BoomOvertureProject.xml` - MSFS project entry point
- `PackageDefinitions/` - package build definition
- `PackageSources/` - files copied into the built Community package
- `Data/aircraft-profile.json` - canonical dimensions and performance targets
- `Data/sources.md` - source provenance and assumptions
- `MODELING-SCOPE.md` - modeling, licensing, systems, and acceptance targets
- `Scripts/validate-package.ps1` - local consistency checks
- `Tools/blender/build_blockout.py` - regenerates the scaled exterior blockout
- `Tools/blender/build_textures.py` - adds UVs, MSFS 2024 PBR materials and the
  concept livery textures (written to `textures/` next to the `.blend`)

To see results live, run the scripts inside the open Blender session from the
Python Console (both scripts save the file when they finish):

```python
bpy.ops.script.python_file_run(filepath=r"G:\MSFS-BoomOV\Tools\blender\build_blockout.py")
bpy.ops.script.python_file_run(filepath=r"G:\MSFS-BoomOV\Tools\blender\build_textures.py")
```

Running them with `blender -b` edits the file on disk instead; close the file in
Blender first so an open session does not overwrite the result.

## Validate the skeleton

From PowerShell:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Scripts\validate-package.ps1
```

For the eventual MSFS package build, open `BoomOvertureProject.xml` in the
MSFS 2024 Package Builder, resolve any SDK schema differences reported there,
and build the `boom-overture` package.

## Data policy

Every value in the aircraft profile has a confidence and provenance class:

- `public` - published by Boom Supersonic or another named public source
- `estimated` - engineering approximation pending simulator tuning
- `creative` - an intentional add-on design decision
- `simulator_tested` - measured in MSFS after the relevant setup is recorded

Do not remove provenance labels when moving values into CFG files. Record
simulator test conditions before changing a value's confidence.

## Model production

See [MODELING-SCOPE.md](MODELING-SCOPE.md) for exterior, cockpit, materials,
animation, licensing, performance, and release requirements.
