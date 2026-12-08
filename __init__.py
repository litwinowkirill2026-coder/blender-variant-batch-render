"""Variant Batch Render - render every product variant from one table.

Describe variants in a CSV (cameras, materials, visible parts, any property)
and render them all in one go. The scene is restored after each frame, the
batch can be cancelled with Esc between frames, and the result comes with a
contact sheet and an HTML gallery ready to send to a client.
"""

import os
import time

import bpy
from bpy.props import (BoolProperty, CollectionProperty, IntProperty, PointerProperty,
                       StringProperty)
from bpy.types import Operator, Panel, PropertyGroup, UIList

from . import gallery, variants

STATUS_ICON = {"": "BLANK1", "done": "CHECKMARK", "error": "CANCEL", "rendering": "RENDER_STILL"}


class VBR_PG_row(PropertyGroup):
    status: StringProperty()
    summary: StringProperty()


class VBR_PG_settings(PropertyGroup):
    csv_path: StringProperty(name="Table", subtype="FILE_PATH", default="//variants.csv")
    output_dir: StringProperty(name="Output", subtype="DIR_PATH", default="//renders/")
    rows: CollectionProperty(type=VBR_PG_row)
    index: IntProperty()
    make_sheet: BoolProperty(name="Contact Sheet", default=True)
    make_gallery: BoolProperty(name="HTML Gallery", default=True)
    skip_existing: BoolProperty(name="Skip Existing", default=False,
                                description="Resume an interrupted batch: keep frames already on disk")


_cache = {"rows": [], "snapshot": None}


def _load(scene):
    s = scene.vbr_settings
    rows = variants.read_table(s.csv_path)
    _cache["rows"] = rows
    s.rows.clear()
    for r in rows:
        item = s.rows.add()
        item.name = r["name"]
        item.summary = " · ".join(f"{k}={v}" for k, v in r.items() if v and k != "name")
    return rows


def _out_path(scene, name):
    folder = bpy.path.abspath(scene.vbr_settings.output_dir)
    ext = scene.render.file_extension
    return os.path.join(folder, bpy.path.clean_name(name) + ext)


class VBR_OT_load(Operator):
    """Read the variant table and check every row against the scene"""

    bl_idname = "variant_render.load"
    bl_label = "Load & Check"

    def execute(self, context):
        try:
            rows = _load(context.scene)
        except (OSError, variants.VariantError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        problems = variants.validate(context.scene, rows)
        s = context.scene.vbr_settings
        bad = {p.split(":", 1)[0] for p in problems}
        for item in s.rows:
            item.status = "error" if item.name in bad else ""
        if problems:
            for p in problems[:5]:
                self.report({"WARNING"}, p)
            return {"FINISHED"}
        self.report({"INFO"}, f"{len(rows)} variant(s) ready")
        return {"FINISHED"}


class VBR_OT_template(Operator):
    """Write a starter CSV from the cameras and materials in this scene"""

    bl_idname = "variant_render.template"
    bl_label = "Write Template"

    def execute(self, context):
        path = context.scene.vbr_settings.csv_path
        n = variants.write_template(context.scene, path)
        self.report({"INFO"}, f"Template with {n} row(s): {bpy.path.abspath(path)}")
        return {"FINISHED"}


class VBR_OT_preview(Operator):
    """Show the selected variant in the viewport (Reset restores the scene)"""

    bl_idname = "variant_render.preview"
    bl_label = "Preview"

    def execute(self, context):
        scene = context.scene
        s = scene.vbr_settings
        if not _cache["rows"] or not 0 <= s.index < len(_cache["rows"]):
            self.report({"WARNING"}, "Load the table first")
            return {"CANCELLED"}
        if _cache["snapshot"] is None:
            _cache["snapshot"] = variants.Snapshot(scene).capture(_cache["rows"])
        else:
            _cache["snapshot"].restore()
        try:
            variants.apply(scene, _cache["rows"][s.index])
        except variants.VariantError as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        return {"FINISHED"}


class VBR_OT_reset(Operator):
    """Restore the scene after previewing variants"""

    bl_idname = "variant_render.reset"
    bl_label = "Reset"

    def execute(self, context):
        snap = _cache["snapshot"]
        if snap is not None:
            snap.restore()
            context.scene.frame_set(context.scene.frame_current)
            _cache["snapshot"] = None
        return {"FINISHED"}


class VBR_OT_render(Operator):
    """Render all variants. Esc stops after the current frame"""

    bl_idname = "variant_render.render"
    bl_label = "Render Variants"

    _timer = None

    def _start(self, context):
        bpy.ops.variant_render.reset()
        scene = context.scene
        rows = _load(scene)
        self.rows = rows
        self.i = 0
        self.results = []
        self.snapshot = variants.Snapshot(scene).capture(rows)
        self.filepath = scene.render.filepath
        self.frame = scene.frame_current
        self.t0 = time.time()
        os.makedirs(bpy.path.abspath(scene.vbr_settings.output_dir), exist_ok=True)

    def _step(self, context):
        scene = context.scene
        row = self.rows[self.i]
        item = scene.vbr_settings.rows[self.i]
        path = _out_path(scene, row["name"])
        result = {"name": row["name"], "row": row, "path": path, "ok": False}
        try:
            if scene.vbr_settings.skip_existing and os.path.exists(path):
                result["ok"] = True
            else:
                variants.apply(scene, row)
                scene.render.filepath = path
                bpy.ops.render.render(write_still=True)
                result["ok"] = os.path.exists(path)
            item.status = "done" if result["ok"] else "error"
        except Exception as exc:  # one broken row must not stop the batch
            result["error"] = str(exc)
            item.status = "error"
        finally:
            self.snapshot.restore()
        self.results.append(result)
        self.i += 1

    def _finish(self, context, cancelled=False):
        scene = context.scene
        self.snapshot.restore()
        scene.render.filepath = self.filepath
        scene.frame_set(self.frame)
        s = scene.vbr_settings
        folder = bpy.path.abspath(s.output_dir)
        done = [r["path"] for r in self.results if r["ok"]]
        if s.make_sheet and done:
            gallery.contact_sheet(done, os.path.join(folder, "_contact_sheet.png"))
        if s.make_gallery and self.results:
            title = bpy.path.display_name_from_filepath(bpy.data.filepath) or "Variants"
            gallery.html_gallery(self.results, os.path.join(folder, "_gallery.html"), title)
        failed = sum(1 for r in self.results if not r["ok"])
        mins = (time.time() - self.t0) / 60
        msg = f"{len(done)} rendered, {failed} failed in {mins:.1f} min"
        self.report({"WARNING" if failed or cancelled else "INFO"}, ("Cancelled: " if cancelled else "") + msg)

    def execute(self, context):
        # Synchronous path: used from scripts and command-line renders.
        try:
            self._start(context)
        except (OSError, variants.VariantError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        while self.i < len(self.rows):
            self._step(context)
        self._finish(context)
        return {"FINISHED"}

    def invoke(self, context, event):
        try:
            self._start(context)
        except (OSError, variants.VariantError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        wm = context.window_manager
        self._timer = wm.event_timer_add(0.2, window=context.window)
        wm.modal_handler_add(self)
        wm.progress_begin(0, len(self.rows))
        return {"RUNNING_MODAL"}

    def modal(self, context, event):
        wm = context.window_manager
        if event.type == "ESC":
            self._cleanup(context)
            self._finish(context, cancelled=True)
            return {"CANCELLED"}
        if event.type == "TIMER":
            if self.i >= len(self.rows):
                self._cleanup(context)
                self._finish(context)
                return {"FINISHED"}
            context.scene.vbr_settings.rows[self.i].status = "rendering"
            self._step(context)
            wm.progress_update(self.i)
            for area in context.screen.areas:
                area.tag_redraw()
        return {"PASS_THROUGH"}

    def _cleanup(self, context):
        wm = context.window_manager
        if self._timer is not None:
            wm.event_timer_remove(self._timer)
            self._timer = None
        wm.progress_end()


class VBR_OT_open_output(Operator):
    """Open the output folder"""

    bl_idname = "variant_render.open_output"
    bl_label = "Open Folder"

    def execute(self, context):
        bpy.ops.wm.path_open(filepath=bpy.path.abspath(context.scene.vbr_settings.output_dir))
        return {"FINISHED"}


class VBR_UL_rows(UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        row = layout.row()
        row.label(text=item.name, icon=STATUS_ICON.get(item.status, "BLANK1"))
        sub = row.row()
        sub.enabled = False
        sub.label(text=item.summary)


class VBR_PT_main(Panel):
    bl_label = "Variant Batch Render"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "output"

    def draw(self, context):
        layout = self.layout
        if context.scene is None:
            return
        s = context.scene.vbr_settings
        layout.use_property_split = True
        layout.use_property_decorate = False
        row = layout.row(align=True)
        row.prop(s, "csv_path")
        row.operator("variant_render.template", text="", icon="FILE_NEW")
        layout.prop(s, "output_dir")
        layout.operator("variant_render.load", icon="FILE_REFRESH")

        if len(s.rows):
            layout.use_property_split = False
            layout.template_list("VBR_UL_rows", "", s, "rows", s, "index", rows=5)
            row = layout.row(align=True)
            row.operator("variant_render.preview", icon="HIDE_OFF")
            row.operator("variant_render.reset", icon="LOOP_BACK")
        layout.use_property_split = True
        col = layout.column(heading="Extras")
        col.prop(s, "make_sheet")
        col.prop(s, "make_gallery")
        col.prop(s, "skip_existing")
        row = layout.row(align=True)
        row.scale_y = 1.4
        row.operator("variant_render.render", icon="RENDER_ANIMATION")
        row.operator("variant_render.open_output", text="", icon="FILE_FOLDER")


classes = (VBR_PG_row, VBR_PG_settings, VBR_OT_load, VBR_OT_template, VBR_OT_preview, VBR_OT_reset,
           VBR_OT_render, VBR_OT_open_output, VBR_UL_rows, VBR_PT_main)


def register():
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.Scene.vbr_settings = PointerProperty(type=VBR_PG_settings)


def unregister():
    _cache["rows"], _cache["snapshot"] = [], None
    del bpy.types.Scene.vbr_settings
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
