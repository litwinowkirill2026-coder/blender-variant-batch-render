"""Run with the `bpy` module from PyPI:  python tests/test_variant_render.py"""
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PKG = os.path.basename(ROOT).replace("-", "_")


def load():
    import importlib.util
    spec = importlib.util.spec_from_file_location(PKG, os.path.join(ROOT, "__init__.py"),
                                                  submodule_search_locations=[ROOT])
    mod = importlib.util.module_from_spec(spec)
    sys.modules[PKG] = mod
    spec.loader.exec_module(mod)
    return mod


CSV = """name,camera,frame,show,hide,materials,set
red_front,CamFront,1,,Logo,Body=Red,Light.Key.energy=50
blue_side,CamSide,5,Logo,,Body=Blue,"Light.Key.energy=900;Scene.render.resolution_x=96"
broken,CamNope,1,,,,
"""


def test_batch():
    import bpy
    mod = load()
    mod.register()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    # Cycles on the CPU renders headless on CI runners without OpenGL.
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 1
    scene.cycles.use_denoising = False
    scene.render.resolution_x, scene.render.resolution_y = 64, 48
    bpy.ops.mesh.primitive_cube_add()
    body = bpy.context.active_object
    body.name = "Body"
    base = bpy.data.materials.new("Grey")
    body.data.materials.append(base)
    bpy.data.materials.new("Red").diffuse_color = (1, 0, 0, 1)
    bpy.data.materials.new("Blue").diffuse_color = (0, 0, 1, 1)
    bpy.ops.mesh.primitive_plane_add(location=(0, 0, 1.2))
    bpy.context.active_object.name = "Logo"
    for name, loc in (("CamFront", (0, -6, 1)), ("CamSide", (6, 0, 1))):
        cam = bpy.data.objects.new(name, bpy.data.cameras.new(name))
        cam.location = loc
        scene.collection.objects.link(cam)
        c = cam.constraints.new("TRACK_TO")
        c.target = body
    scene.camera = bpy.data.objects["CamFront"]
    light = bpy.data.objects.new("Key", bpy.data.lights.new("Key", "POINT"))
    scene.collection.objects.link(light)
    light.data.energy = 300

    tmp = tempfile.mkdtemp()
    csv_path = os.path.join(tmp, "v.csv")
    open(csv_path, "w").write(CSV)
    s = scene.vbr_settings
    s.csv_path = csv_path
    s.output_dir = os.path.join(tmp, "out") + os.sep

    assert bpy.ops.variant_render.load() == {"FINISHED"}
    assert [r.status for r in s.rows] == ["", "", "error"]

    # Preview + reset restores the scene.
    s.index = 1
    assert bpy.ops.variant_render.preview() == {"FINISHED"}
    assert body.material_slots[0].material.name == "Blue" and scene.render.resolution_x == 96
    assert bpy.ops.variant_render.reset() == {"FINISHED"}
    assert body.material_slots[0].material.name == "Grey" and scene.render.resolution_x == 64

    assert bpy.ops.variant_render.render() == {"FINISHED"}
    out = os.path.join(tmp, "out")
    files = sorted(os.listdir(out))
    print(files)
    assert "red_front.png" in files and "blue_side.png" in files and "broken.png" not in files
    assert "_contact_sheet.png" in files and "_gallery.html" in files
    assert [r.status for r in s.rows] == ["done", "done", "error"]
    # Scene restored after the batch.
    assert body.material_slots[0].material.name == "Grey"
    assert light.data.energy == 300 and scene.camera.name == "CamFront"
    assert not bpy.data.objects["Logo"].hide_render and scene.render.resolution_x == 64
    img = bpy.data.images.load(os.path.join(out, "blue_side.png"))
    assert tuple(img.size) == (96, 48), tuple(img.size)

    tpl = os.path.join(tmp, "t.csv")
    s.csv_path = tpl
    assert bpy.ops.variant_render.template() == {"FINISHED"}
    print(open(tpl).read())
    mod.unregister()
    print("ALL PASSED")


if __name__ == "__main__":
    test_batch()
