# MSFS Boom Overture

An open MSFS 2024 add-on project for a high-detail Boom Overture-inspired
aircraft. The target is original community-quality work benchmarked to the
visual and systems depth of the FlyByWire A380, using public data where
available and clearly labelled engineering estimates where it is not.

## Current milestone

- MSFS package definition and source layout (SimObject asset group)
- Exterior technical/package gate reached: original 201 x 106 x 36 ft
  airframe, curved cranked wing, animated controls, four detailed engines,
  reversers, landing-gear assemblies, doors, lights, and effects attach points
- Four exterior LODs with 4K albedo, comp, and normal texture sets
- Exported glTF models with Asobo model behaviors and three liveries
- Package Tool compilation succeeds with no reported package errors
- Cockpit/taxi-vision prototype remains parked; cockpit production is the next
  major modeling phase
- Contact points, engine positions and eye point measured from the model
- Public, estimated, and creative values kept in a machine-readable profile
- Validators for package structure, data provenance, exterior completeness,
  and gear endpoints
- A [high-detail modeling and production scope](MODELING-SCOPE.md)

The exterior has reached the project's structural, animation, PBR, LOD, and
MSFS compilation milestone, but visual reference matching and in-simulator
art-direction review are still active. It is not visually complete. Unresolved
geometry remains an engineering interpretation rather than proprietary Boom
Supersonic data, and visual iterations must continue alongside interior work.

## Project layout

- `BoomOvertureProject.xml` - MSFS project entry point
- `PackageDefinitions/` - package build definition
- `PackageSources/` - aircraft sources compiled into the Community package
- `Data/aircraft-profile.json` - canonical dimensions and performance targets
- `Data/sources.md` - source provenance and assumptions
- `MODELING-SCOPE.md` - modeling, licensing, systems, and acceptance targets
- `Scripts/validate-package.ps1` - local consistency checks
- `.vscode/mcp.json` - MCP for Blender server for live, agent-driven Blender work

## Blender pipeline

Scripts in `Tools/blender/` currently rebuild the exterior from code in this order:

1. `build_airframe.py` - exterior geometry: fuselage, wings with separate flaps
   and elevons, fin and rudder, detailed engines (inlet, fan, exhaust, pylon),
   landing gear with actuators and doors, belly fairing, light nodes
2. `build_animations.py` - MSFS-named NLA tracks (gear, doors, steering, tires,
   flaps, elevons, rudder, engine fans)
3. `build_textures.py` - UVs, 4K MSFS 2024 PBR materials, rivet/panel normal
   maps, and the `concept`, `house_white` and `midnight` liveries
4. `export_package.py` - exports the models with the MSFS multi-exporter, adds
   model behaviors, writes `model.cfg` and the livery texture folders
5. `build_exterior_lods.py` - exports original decimated LOD1-LOD3 geometry and
   writes the four-level exterior model index

`build_cockpit.py` is a parked interface prototype. The exterior readiness audit
now passes, but cockpit production still begins only as a separately scoped phase.

Run them inside the open Blender session (they save the file when done):

```python
for s in ("build_airframe", "build_animations", "build_textures", "export_package", "build_exterior_lods"):
    bpy.ops.script.python_file_run(filepath=rf"G:\MSFS-BoomOV\Tools\blender\{s}.py")
```

Running them with `blender -b` edits the file on disk instead; close the file in
Blender first so an open session does not overwrite the result. If the export
fails with a `normalTexture` assertion, restart Blender: the glTF add-on was
reloaded mid-session and the MSFS exporter holds stale classes.

## Validate and build

From PowerShell:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Scripts\validate-package.ps1
python .\Scripts\audit-exterior-readiness.py
G:\GameDev\Tools\bin\fspackagetool.exe G:\MSFS-BoomOV\BoomOvertureProject.xml `
  -outputdir G:\MSFS-BoomOV\Packages `
  -tempdir G:\MSFS-BoomOV\_PackageInt `
  -rebuild -nopause
```

The last command performs a non-interactive MSFS 2024 Package Tool rebuild.
`_PackageInt\_RPTErrors.xml` must remain an empty `<RPTErrors/>` report. The
in-simulator checks remain listed in
[MODELING-SCOPE.md](MODELING-SCOPE.md#first-sim-test-checklist).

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
