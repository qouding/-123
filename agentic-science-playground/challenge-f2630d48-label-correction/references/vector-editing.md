# Deterministic SVG text replacement

Use `scripts/svg_replace_text.py` only when the source is editable SVG and each authorized target has a unique element ID. Inspect the SVG first to establish those IDs and the surrounding geometry. The helper refuses missing or duplicate IDs, duplicate replacements, non-text targets, empty lines, and in-place source overwrite.

Plan example:

```json
[
  {
    "id": "activation-label",
    "lines": ["活化能", "Activation energy"],
    "x": 700,
    "y": 260,
    "line_height": 34,
    "attrs": {
      "font-family": "Noto Sans CJK SC, DejaVu Sans, sans-serif",
      "font-size": "24",
      "text-anchor": "middle",
      "fill": "#111827"
    }
  }
]
```

Run:

```bash
python /skills/weekly-skill/scripts/svg_replace_text.py \
  --source /app/work/original.svg \
  --plan /app/work/svg_replacements.json \
  --output /app/output/final.svg
```

`lines` contains the exact authoritative strings, one item per rendered line. The script edits only the identified `<text>` node, its children, position, and explicitly supplied typography attributes. It does not reflow arbitrary surrounding boxes or leaders; adjust a target label's containing box separately only when the case authorizes that label-layout change. Never use the helper on a group or path ID.

After editing, compare all non-target element tags, IDs, and geometry-bearing attributes with the source. Render the SVG to the required raster format when necessary, then inspect the rendered image for exact text, glyph support, line spacing, collisions, and graphical preservation. XML parsing success alone is not visual acceptance.
