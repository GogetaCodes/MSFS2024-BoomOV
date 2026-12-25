
import os
import sys

# Add the Tools directory to the path
tools_path = r"G:\MSFS-BoomOV\Tools\blender"
sys.path.insert(0, tools_path)

# Run the exterior-only production pipeline by default. Do not rebuild cockpit
# content until the exterior production gate has passed.
def run_stage(name):
    print(f"Running {name}.py...", flush=True)
    module = __import__(name)
    module.main()

EXTERIOR_STAGES = (
    "build_airframe",
    "build_animations",
    "build_textures",
)

for stage in EXTERIOR_STAGES:
    run_stage(stage)

run_stage("export_package")
run_stage("build_exterior_lods")
print("Exterior pipeline completed successfully; interior work remains gated.", flush=True)
