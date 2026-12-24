import bpy

# Create a new .blend file
bpy.ops.wm.save_mainfile(filepath='test_aircraft.blend')
print('Created empty .blend file')