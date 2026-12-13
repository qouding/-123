# Deterministic raster labels in flat regions

Use `scripts/raster_label_edit.py` when every target occupies a known rectangular label area with a uniform background, and the authoritative text can be rendered with an available font. Typical examples are white callouts, solid legend swatches, plain axis-label areas, and flat title bands. This route preserves the source canvas and every pixel outside the explicit edit rectangles. It requires Pillow and writes PNG only.

Do **not** use it over curves, arrows, markers, photographs, gradients, textures, transparency effects, or other non-target content. If the original text cannot be erased without damaging such content, use reference-guided image editing instead. Select an inner rectangle when an existing border must be preserved; select the complete authorized label-box region and specify a new outline only when replacing that box is part of the label-layout edit.

## Plan

Coordinates are source-image pixels with an exclusive right/bottom boundary: `[x0, y0, x1, y1]`. Keep the original canvas; do not resize the source before determining coordinates.

```json
{
  "labels": [
    {
      "id": "activation-label",
      "rect": [716, 350, 923, 445],
      "lines": ["活化能", "Activation energy"],
      "font": "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
      "font_index": 2,
      "background": "#ffffff",
      "fill": "#111827",
      "max_font_size": 25,
      "min_font_size": 16,
      "padding": [8, 5],
      "line_spacing": 6,
      "align": "center",
      "valign": "center",
      "outline": "#6b7280",
      "border_width": 1
    }
  ]
}
```

Run:

```bash
python /skills/weekly-skill/scripts/raster_label_edit.py \
  --source /app/work/original.png \
  --plan /app/work/raster_labels.json \
  --output /app/output/final.png
```

- `lines` contains exact authoritative strings, one item per rendered line. The script never wraps, translates, normalizes, or abbreviates text.
- `font` must be an existing font file with all required glyphs. Use the case-specified font; otherwise match the original and check font discovery with tools such as `fc-match`. `font_index` selects a face within a font collection.
- Omit `font_size` to search from `max_font_size` down to `min_font_size`. The script rejects overflow instead of clipping or shrinking below the minimum. Increase the authorized label area or choose a safe line break when this happens.
- `padding`, `line_spacing`, `align`, and `valign` control only the target label. Edit rectangles may not overlap each other.
- `background` is the actual flat background color. `outline` and positive `border_width` are optional and remain inside the edit rectangle.

After saving, reopen the PNG and inspect all labels and nearby graphics. Verify Chinese and scientific glyphs, line positions, borders, and object associations. For strict preservation checks, compare source and output dimensions and confirm the changed-pixel mask lies entirely inside the authorized rectangles; the script performs the in-memory version of the latter check before saving. As with every route, populate the label audit from the actual output, not from the plan alone.
