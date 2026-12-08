# Variant Batch Render

[![CI](https://github.com/litwinowkirill2026-coder/blender-variant-batch-render/actions/workflows/ci.yml/badge.svg)](https://github.com/litwinowkirill2026-coder/blender-variant-batch-render/actions/workflows/ci.yml) [![Release](https://img.shields.io/github/v/release/litwinowkirill2026-coder/blender-variant-batch-render)](https://github.com/litwinowkirill2026-coder/blender-variant-batch-render/releases/latest) ![Blender 4.4+](https://img.shields.io/badge/Blender-4.4%2B-orange)

**Render every product variant (colours, materials, cameras, parts on and off) from one CSV table, and get a contact sheet and an HTML gallery for the client.**

![Contact sheet produced by the add-on](docs/contact_sheet.png)

*Six variants from [`docs/variants_demo.csv`](docs/variants_demo.csv): the contact sheet is written by the add-on itself.*

Configurators, marketplaces and catalogues need the same product in many versions. Switching materials and cameras by hand for every frame is slow and error-prone. Here a table describes the variants, and the add-on renders them, restores the scene after every frame and packages the result.

## The table

```csv
name,camera,frame,show,hide,materials,set
coral_chrome,Hero,1,Label,,Bottle=Coral;Cap=Chrome,
ocean_brass,Hero,1,Label,,Bottle=Ocean;Cap=Brass,Light.Key.energy=750
mint_cork,Hero,1,,Label,Bottle=Mint;Cap=Cork,
coral_top,Top,1,Label,,Bottle=Coral;Cap=Chrome,Scene.render.resolution_x=1080
```

| Column | Meaning |
|---|---|
| `name` | output file name (required) |
| `camera` | camera to render from |
| `frame` | frame number |
| `show` / `hide` | objects or collections, `;`-separated |
| `materials` | `Object=Material`; `Object[1]=Material` targets one slot |
| `set` | any property: `Light.Key.energy=800`, `Scene.render.resolution_x=1080`, `Object.Logo.scale=(2,2,2)` |

Comma, semicolon and tab delimiters are detected automatically, so tables exported from Excel or Google Sheets work as they are.

## Features

- **Load & Check.** Every row is dry-run against the scene. Typos in object, material or camera names are reported before a long render starts.
- **Exact restore.** Everything a row touches is recorded first and restored after each frame and at the end, so variants never leak into each other.
- **Preview.** Apply any row in the viewport, then *Reset*.
- **Cancellable.** Rendering runs as a modal operator: *Esc* stops after the current frame, and *Skip Existing* resumes an interrupted batch.
- **One bad row doesn't stop the batch.** It is marked as failed and the rest keep rendering.
- **Deliverables.** `_contact_sheet.png` (NumPy tiling, no external libraries) and `_gallery.html` listing each variant with its settings.
- **Write Template.** Generates a starter CSV from the cameras and materials in the scene.
- **Scriptable.** `bpy.ops.variant_render.render()` runs synchronously in `blender --background`, for render nodes and CI.

## Install

Blender 4.4 or newer (tested on 5.3). Download the ZIP from [Releases](../../releases/latest), then *Edit → Preferences → Get Extensions → ⌄ → Install from Disk…* The panel is in *Properties → Output*.

## Tests

```bash
pip install bpy==5.3.0
python tests/test_variant_render.py
```

## По-русски

Рендер всех вариантов товара по одной CSV-таблице: цвета, материалы, камеры, детали вкл/выкл и любые свойства сцены. Перед запуском аддон проверяет таблицу, после каждого кадра возвращает сцену как было и собирает контактный лист и HTML-галерею для клиента.

## License

GPL-3.0-or-later © 2026 Kirill Litvinov
