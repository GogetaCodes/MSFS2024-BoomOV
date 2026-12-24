
import os
import sys

# Add the Tools directory to the path
tools_path = r"G:\MSFS-BoomOV\Tools\blender"
sys.path.insert(0, tools_path)

# Import and run each step in sequence
print("Running build_airframe.py...")
import build_airframe
build_airframe.main()

print("Running build_animations.py...")
import build_animations
build_animations.main()

print("Running build_textures.py...")
import build_textures
build_textures.main()

print("Running build_cockpit.py...")
import build_cockpit
build_cockpit.main()

print("All steps completed successfully!")
