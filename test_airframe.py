import sys
sys.path.insert(0, 'Tools/blender')
print('About to import build_airframe...')
try:
    exec(open('Tools/blender/build_airframe.py', encoding='utf-8').read())
    print('Script executed successfully')
except Exception as e:
    print(f'Error: {e}')
    import traceback
    traceback.print_exc()