# Run inside Blender:  blender -b --factory-startup -P blender_export.py -- input out.npz
# Imports the file and writes every visible mesh (world space, triangulated, modifiers applied,
# converted to millimetres) to an .npz with arrays v (vertices) and f (faces).
import sys
import numpy as np
import bpy

src, dst = sys.argv[sys.argv.index("--") + 1:][:2]
ext = src.lower().rsplit(".", 1)[-1]


def fail(msg):
    print("ERROR: " + msg)
    sys.exit(1)


try:
    if ext == "blend":
        bpy.ops.wm.open_mainfile(filepath=src)
    else:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        if ext == "fbx":
            bpy.ops.import_scene.fbx(filepath=src)
        elif ext in ("usd", "usda", "usdc", "usdz"):
            bpy.ops.wm.usd_import(filepath=src)
        elif ext == "dae":
            bpy.ops.wm.collada_import(filepath=src)
        elif ext in ("gltf", "glb"):
            bpy.ops.import_scene.gltf(filepath=src)
        elif ext == "obj":
            bpy.ops.wm.obj_import(filepath=src)
        else:
            fail("unsupported type " + ext)
except Exception as e:
    fail(f"import failed: {e}")

scene = bpy.context.scene
depsgraph = bpy.context.evaluated_depsgraph_get()
verts, faces, base = [], [], 0
for o in scene.objects:
    if o.type not in {"MESH", "CURVE", "SURFACE", "META", "FONT"}:
        continue
    try:
        if ext == "blend" and not o.visible_get():
            continue
    except Exception:
        pass
    ev = o.evaluated_get(depsgraph)
    try:
        me = ev.to_mesh()
    except Exception:
        continue
    if me is None or len(me.polygons) == 0:
        ev.to_mesh_clear()
        continue
    me.calc_loop_triangles()
    nv, nt = len(me.vertices), len(me.loop_triangles)
    co = np.empty(nv * 3, dtype=np.float64)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    tri = np.empty(nt * 3, dtype=np.int64)
    me.loop_triangles.foreach_get("vertices", tri)
    M = np.array(o.matrix_world)
    w = co @ M[:3, :3].T + M[:3, 3]
    t = tri.reshape(-1, 3)
    if np.linalg.det(M[:3, :3]) < 0:     # mirrored object: keep faces facing outward
        t = t[:, ::-1]
    verts.append(w)
    faces.append(t + base)
    base += nv
    ev.to_mesh_clear()

if not verts:
    fail("no mesh objects found")

us = scene.unit_settings
if us.system == "NONE":
    scale, note = 1.0, "Read with Blender (1 unit = 1 mm)"
else:
    scale = us.scale_length * 1000.0      # 1 Blender unit -> mm
    note = f"Read with Blender (scene unit scale {us.scale_length:g} m → converted to mm)"
V = np.vstack(verts) * scale
np.savez(dst, v=V, f=np.vstack(faces), note=np.array(note))
print("OK", len(V), "vertices")
