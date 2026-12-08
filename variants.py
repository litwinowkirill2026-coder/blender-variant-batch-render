"""Read variant tables and apply / undo a variant on the scene.

A variant is one row of a CSV table. Columns (all optional except ``name``):

``name``       output file name for the frame
``camera``     camera object to render from
``frame``      frame number
``show``       ``;``-separated objects or collections to make visible
``hide``       ``;``-separated objects or collections to hide
``materials``  ``Object=Material`` pairs, ``;``-separated. ``Object[1]=Material`` targets slot 1
``set``        ``Type.Name.attr=value`` pairs, e.g. ``Light.Key.energy=800`` or
               ``Scene.render.resolution_x=1080``. Values are Python literals.

Everything a row changes is recorded first, so the scene is restored exactly
after every frame and at the end of the batch.
"""

from __future__ import annotations

import ast
import csv
import re

import bpy

COLUMNS = ["name", "camera", "frame", "show", "hide", "materials", "set"]
DATA = {
    "Object": "objects", "Material": "materials", "Light": "lights", "Camera": "cameras",
    "World": "worlds", "Mesh": "meshes", "Collection": "collections", "Image": "images",
}
SLOT = re.compile(r"^(.+?)\[(\d+)\]$")


class VariantError(ValueError):
    pass


def read_table(path: str) -> list[dict]:
    with open(bpy.path.abspath(path), newline="", encoding="utf-8-sig") as fh:
        sample = fh.read(2048)
        fh.seek(0)
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t") if sample.strip() else csv.excel
        rows = []
        for i, raw in enumerate(csv.DictReader(fh, dialect=dialect), start=2):
            row = {k.strip().lower(): (v or "").strip() for k, v in raw.items() if k}
            if not row.get("name"):
                raise VariantError(f"Line {i}: the 'name' column is empty")
            rows.append(row)
    names = [r["name"] for r in rows]
    dup = {n for n in names if names.count(n) > 1}
    if dup:
        raise VariantError(f"Duplicate names: {', '.join(sorted(dup))}")
    return rows


def _split(value: str) -> list[str]:
    return [p.strip() for p in value.split(";") if p.strip()]


def _literal(text: str):
    try:
        return ast.literal_eval(text)
    except (ValueError, SyntaxError):
        return text


def _resolve(scene, spec: str):
    """'Light.Key.energy' -> (owner, attr). 'Scene.render.fps' uses the current scene."""
    parts = spec.split(".")
    if parts[0] == "Scene":
        owner, rest = scene, parts[1:]
    elif parts[0] in DATA and len(parts) >= 3:
        coll = getattr(bpy.data, DATA[parts[0]])
        if parts[1] not in coll:
            raise VariantError(f"No {parts[0]} named '{parts[1]}'")
        owner, rest = coll[parts[1]], parts[2:]
    else:
        raise VariantError(f"Can't understand '{spec}'. Use Type.Name.attribute, e.g. Light.Key.energy")
    for p in rest[:-1]:
        owner = getattr(owner, p)
    if not hasattr(owner, rest[-1]):
        raise VariantError(f"'{spec}': no attribute '{rest[-1]}'")
    return owner, rest[-1]


def _targets(name: str):
    """Objects and collections a show/hide entry refers to."""
    if name in bpy.data.collections:
        return [bpy.data.collections[name]]
    if name in bpy.data.objects:
        return [bpy.data.objects[name]]
    raise VariantError(f"No object or collection named '{name}'")


class Snapshot:
    """Remembers original values of everything the rows will touch."""

    def __init__(self, scene):
        self.scene = scene
        self.values: list[tuple] = []  # (owner, attr, value)
        self.slots: list[tuple] = []   # (object, slot index, material, link)
        self._seen = set()

    def _keep(self, owner, attr):
        key = (owner.as_pointer(), attr)
        if key not in self._seen:
            self._seen.add(key)
            val = getattr(owner, attr)
            if hasattr(val, "__len__") and not isinstance(val, str):
                val = tuple(val)
            self.values.append((owner, attr, val))

    def _keep_slot(self, obj, i):
        key = (obj.as_pointer(), "slot", i)
        if key not in self._seen:
            self._seen.add(key)
            slot = obj.material_slots[i]
            self.slots.append((obj, i, slot.material, slot.link))

    def capture(self, rows):
        s = self.scene
        self._keep(s, "camera")
        self._keep(s, "frame_current")
        for row in rows:
            for name in _split(row.get("show", "")) + _split(row.get("hide", "")):
                for t in _targets(name):
                    self._keep(t, "hide_render")
                    self._keep(t, "hide_viewport")
            for pair in _split(row.get("materials", "")):
                obj, idx, _ = _material_pair(pair)
                for i in idx(obj):
                    self._keep_slot(obj, i)
            for pair in _split(row.get("set", "")):
                spec, _ = _set_pair(pair)
                self._keep(*_resolve(s, spec))
        return self

    def restore(self):
        for owner, attr, val in self.values:
            setattr(owner, attr, val)
        for obj, i, mat, link in self.slots:
            slot = obj.material_slots[i]
            slot.link = link
            slot.material = mat


def _material_pair(pair: str):
    if "=" not in pair:
        raise VariantError(f"Material entry '{pair}' must look like Object=Material")
    left, mat_name = (p.strip() for p in pair.split("=", 1))
    m = SLOT.match(left)
    obj_name, slot = (m.group(1), int(m.group(2))) if m else (left, None)
    obj = bpy.data.objects.get(obj_name)
    if obj is None:
        raise VariantError(f"No object named '{obj_name}'")
    if mat_name not in bpy.data.materials:
        raise VariantError(f"No material named '{mat_name}'")
    if not obj.material_slots:
        raise VariantError(f"'{obj_name}' has no material slots")

    def indices(o):
        if slot is None:
            return range(len(o.material_slots))
        if slot >= len(o.material_slots):
            raise VariantError(f"'{obj_name}' has no slot {slot}")
        return [slot]

    return obj, indices, bpy.data.materials[mat_name]


def _set_pair(pair: str):
    if "=" not in pair:
        raise VariantError(f"Set entry '{pair}' must look like Type.Name.attr=value")
    spec, value = pair.split("=", 1)
    return spec.strip(), _literal(value.strip())


def apply(scene, row: dict) -> None:
    if row.get("camera"):
        cam = bpy.data.objects.get(row["camera"])
        if cam is None or cam.type != "CAMERA":
            raise VariantError(f"No camera named '{row['camera']}'")
        scene.camera = cam
    if row.get("frame"):
        scene.frame_set(int(float(row["frame"])))
    for name in _split(row.get("show", "")):
        for t in _targets(name):
            t.hide_render = False
            t.hide_viewport = False
    for name in _split(row.get("hide", "")):
        for t in _targets(name):
            t.hide_render = True
            t.hide_viewport = True
    for pair in _split(row.get("materials", "")):
        obj, idx, mat = _material_pair(pair)
        for i in idx(obj):
            obj.material_slots[i].material = mat
    for pair in _split(row.get("set", "")):
        spec, value = _set_pair(pair)
        owner, attr = _resolve(scene, spec)
        setattr(owner, attr, value)


def validate(scene, rows) -> list[str]:
    """Dry-run every row and return readable problems (scene is restored)."""
    problems = []
    try:
        snap = Snapshot(scene).capture(rows)
    except VariantError as exc:
        return [str(exc)]
    for row in rows:
        try:
            apply(scene, row)
        except (VariantError, TypeError, ValueError, AttributeError) as exc:
            problems.append(f"{row['name']}: {exc}")
        finally:
            snap.restore()
    return problems


def template_rows(scene) -> list[dict]:
    cams = [o.name for o in scene.objects if o.type == "CAMERA"] or [""]
    mats = []
    for o in scene.objects:
        if o.type == "MESH" and o.material_slots and o.material_slots[0].material is not None:
            mats.append(f"{o.name}={o.material_slots[0].material.name}")
            if len(mats) >= 2:
                break
    return [{"name": f"variant_{i + 1:02d}_{c or 'cam'}".replace(" ", "_"), "camera": c,
             "frame": str(scene.frame_current), "show": "", "hide": "", "materials": ";".join(mats), "set": ""}
            for i, c in enumerate(cams)]


def write_template(scene, path: str) -> int:
    rows = template_rows(scene)
    with open(bpy.path.abspath(path), "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)
    return len(rows)
