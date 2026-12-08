"""Build a small product scene and render the demo batch from docs/variants_demo.csv.

    blender --background --factory-startup --python docs/make_media.py -- <repo> <out_dir>
"""
import importlib.util
import math
import os
import sys

import bpy

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
REPO = argv[0] if argv else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = argv[1] if len(argv) > 1 else os.path.join(REPO, "docs", "renders")

spec = importlib.util.spec_from_file_location("variant_batch_render", os.path.join(REPO, "__init__.py"),
                                              submodule_search_locations=[REPO])
mod = importlib.util.module_from_spec(spec)
sys.modules["variant_batch_render"] = mod
spec.loader.exec_module(mod)
mod.register()

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.engine = "BLENDER_EEVEE"
scene.render.resolution_x = scene.render.resolution_y = 640
scene.view_settings.view_transform = "AgX"


def mat(name, rgb, rough=0.35, metal=0.0, coat=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*rgb, 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    b.inputs["Coat Weight"].default_value = coat
    return m


for name, rgb in (("Coral", (0.95, 0.28, 0.22)), ("Ocean", (0.05, 0.35, 0.75)), ("Mint", (0.35, 0.8, 0.6)),
                  ("Graphite", (0.06, 0.06, 0.07))):
    mat(name, rgb, 0.3, 0.0, 0.6)
mat("Chrome", (0.9, 0.9, 0.92), 0.08, 1.0)
mat("Brass", (0.9, 0.65, 0.3), 0.2, 1.0)
mat("Cork", (0.55, 0.38, 0.22), 0.8)

# A bottle: lathe profile with a screw cap and a label band.
prof = [(0.0, 0.0), (0.62, 0.0), (0.66, 0.05), (0.66, 1.55), (0.58, 1.8), (0.3, 2.05), (0.27, 2.3), (0.0, 2.3)]
import bmesh
me = bpy.data.meshes.new("Bottle")
bm = bmesh.new()
verts = [bm.verts.new((x, 0, z)) for x, z in prof]
for a, b in zip(verts, verts[1:]):
    bm.edges.new((a, b))
bmesh.ops.spin(bm, geom=bm.verts[:] + bm.edges[:], cent=(0, 0, 0), axis=(0, 0, 1), angle=math.tau, steps=64)
bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-4)
bm.to_mesh(me)
bm.free()
bottle = bpy.data.objects.new("Bottle", me)
scene.collection.objects.link(bottle)
for p in me.polygons:
    p.use_smooth = True
me.materials.append(bpy.data.materials["Coral"])
bottle.modifiers.new("Sub", "SUBSURF").levels = 2

bpy.ops.mesh.primitive_cylinder_add(vertices=64, radius=0.31, depth=0.36, location=(0, 0, 2.42))
cap = bpy.context.active_object
cap.name = "Cap"
cap.data.materials.append(bpy.data.materials["Chrome"])
bev = cap.modifiers.new("Bevel", "BEVEL")
bev.width, bev.segments = 0.03, 4
bpy.ops.mesh.primitive_cylinder_add(vertices=64, radius=0.675, depth=0.5, location=(0, 0, 0.85))
label = bpy.context.active_object
label.name = "Label"
label.data.materials.append(mat("LabelPaper", (0.93, 0.91, 0.86), 0.6))
for o in (cap, label):
    for p in o.data.polygons:
        p.use_smooth = True

floor = bpy.data.objects.new("Floor", bpy.data.meshes.new("Floor"))
floor.data.from_pydata([(-20, -20, 0), (20, -20, 0), (20, 20, 0), (-20, 20, 0)], [], [(0, 1, 2, 3)])
floor.data.materials.append(mat("Backdrop", (0.85, 0.84, 0.82), 0.7))
scene.collection.objects.link(floor)

aim = bpy.data.objects.new("Aim", None)
aim.location = (0, 0, 1.2)
scene.collection.objects.link(aim)
for name, loc, lens in (("Hero", (3.4, -6.2, 2.6), 60), ("Top", (0.6, -3.0, 6.8), 50)):
    cam = bpy.data.objects.new(name, bpy.data.cameras.new(name))
    cam.location = loc
    cam.data.lens = lens
    scene.collection.objects.link(cam)
    t = cam.constraints.new("TRACK_TO")
    t.target = aim
    t.target_space = "WORLD"
scene.camera = bpy.data.objects["Hero"]

key = bpy.data.objects.new("Key", bpy.data.lights.new("Key", "AREA"))
key.data.energy, key.data.size = 600, 3
key.location = (-3, -3, 4)
key.rotation_euler = (math.radians(50), 0, math.radians(-45))
scene.collection.objects.link(key)
rim = bpy.data.objects.new("Rim", bpy.data.lights.new("Rim", "AREA"))
rim.data.energy, rim.data.size = 400, 2
rim.location = (3, 3, 3)
rim.rotation_euler = (math.radians(-55), 0, math.radians(135))
scene.collection.objects.link(rim)
world = bpy.data.worlds.new("W")
scene.world = world
world.use_nodes = True
world.node_tree.nodes["Background"].inputs[0].default_value = (0.8, 0.8, 0.82, 1)
world.node_tree.nodes["Background"].inputs[1].default_value = 0.4

s = scene.vbr_settings
s.csv_path = os.path.join(REPO, "docs", "variants_demo.csv")
s.output_dir = OUT + os.sep
bpy.ops.variant_render.render()
print("DONE", OUT)
