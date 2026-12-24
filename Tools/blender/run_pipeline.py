
import os
import sys

# Add the Tools directory to the path
tools_path = r"G:\MSFS-BoomOV\Tools\blender"
sys.path.insert(0, tools_path)

# Import and run each step in sequence
def run_stage(name):
    print(f"Running {name}.py...", flush=True)
    module = __import__(name)
    module.main()

for stage in (
    "build_airframe",
    "build_animations",
    "build_textures",
    "build_cockpit",
    "export_package",
):
    run_stage(stage)

print("All pipeline stages completed successfully!", flush=True)
