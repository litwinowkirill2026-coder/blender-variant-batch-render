"""Contact sheet image and HTML gallery for a finished batch."""

from __future__ import annotations

import html
import math
import os

import bpy
import numpy as np


def contact_sheet(paths: list[str], out_path: str, thumb_w: int = 480, cols: int = 0, gap: int = 16) -> str | None:
    tiles = []
    for p in paths:
        if not os.path.exists(p):
            continue
        img = bpy.data.images.load(p, check_existing=False)
        try:
            w, h = img.size
            px = np.empty(w * h * 4, dtype=np.float32)
            img.pixels.foreach_get(px)
        finally:
            bpy.data.images.remove(img)
        px = px.reshape(h, w, 4)
        step = max(1, math.ceil(w / thumb_w))
        tiles.append(px[::step, ::step])
    if not tiles:
        return None

    cols = cols or math.ceil(math.sqrt(len(tiles)))
    rows = math.ceil(len(tiles) / cols)
    tw = max(t.shape[1] for t in tiles)
    th = max(t.shape[0] for t in tiles)
    sheet_w = cols * tw + (cols + 1) * gap
    sheet_h = rows * th + (rows + 1) * gap
    sheet = np.zeros((sheet_h, sheet_w, 4), dtype=np.float32)
    sheet[..., :3] = 0.06
    sheet[..., 3] = 1.0
    for i, t in enumerate(tiles):
        r, c = divmod(i, cols)
        # Image rows start at the bottom in Blender, so fill from the top visually.
        y = sheet_h - gap - (r + 1) * th - r * gap
        x = gap + c * (tw + gap)
        sheet[y:y + t.shape[0], x:x + t.shape[1]] = t

    img = bpy.data.images.new("VBR_ContactSheet", sheet_w, sheet_h, alpha=False)
    try:
        img.pixels.foreach_set(sheet.ravel())
        img.filepath_raw = out_path
        img.file_format = "PNG"
        img.save()
    finally:
        bpy.data.images.remove(img)
    return out_path


def html_gallery(results: list[dict], out_path: str, title: str) -> str:
    cards = []
    for r in results:
        name = html.escape(r["name"])
        rel = html.escape(os.path.basename(r["path"])) if r.get("path") else ""
        meta = " · ".join(html.escape(f"{k}: {v}") for k, v in r["row"].items() if v and k != "name")
        status = "" if r["ok"] else f"<div class='err'>{html.escape(r.get('error', 'failed'))}</div>"
        img = f"<a href='{rel}'><img src='{rel}' loading='lazy'></a>" if r["ok"] else ""
        cards.append(f"<figure>{img}<figcaption><b>{name}</b><span>{meta}</span>{status}</figcaption></figure>")
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>{html.escape(title)}</title>
<style>body{{background:#101113;color:#e6e6e8;font:14px/1.45 system-ui,sans-serif;margin:0;padding:32px}}
h1{{font-size:24px;margin:0 0 24px}}main{{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:20px}}
figure{{margin:0;background:#18191c;border-radius:12px;overflow:hidden}}img{{width:100%;display:block}}
figcaption{{padding:12px 14px;display:flex;flex-direction:column;gap:4px}}span{{color:#8b8d98;font-size:12px}}
.err{{color:#e5484d}}</style></head><body><h1>{html.escape(title)}</h1><main>{''.join(cards)}</main></body></html>""")
    return out_path
