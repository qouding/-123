# Label plan and audit format

Create `/app/work/label_plan.json` before editing. Copy each `target` verbatim from the authoritative case input. Use `\n` in the JSON string for an intentional line break.

```json
{
  "case_id": "case-from-input",
  "language": "bilingual",
  "image": "/app/output/final.png",
  "canvas": {"width": 1448, "height": 1148},
  "labels": [
    {
      "id": "L1",
      "object": "blue rectangular activation-energy callout",
      "source": "Activaiton Energy",
      "target": "活化能\nActivation energy",
      "observed": "活化能\nActivation energy",
      "text_pass": true,
      "layout_pass": true,
      "preservation_pass": true,
      "notes": "Inspected final image at native size; both lines match and the arrow is unchanged."
    }
  ]
}
```

Before generation, `observed` may be null and the three pass fields false. After inspecting the actual final image, replace `observed` with a direct transcription and set each pass field from the corresponding visual checks:

- `text_pass`: observed text exactly equals the authoritative target, including line breaks where specified.
- `layout_pass`: requested language/order is present, all glyphs are readable, and there is no clipping, collision, or obscured graphic.
- `preservation_pass`: the edited label still refers to the same object and all non-target graphics and text remain unchanged.

Run:

```bash
python /skills/weekly-skill/scripts/audit_labels.py \
  --plan /app/work/label_plan.json \
  --output /app/output/label_audit.json
```

The script checks exact string equality, required booleans, image existence, basic image signatures, and duplicate/missing label IDs. When the optional `canvas` object contains the source width and height in pixels, it also rejects a final PNG, JPEG, or GIF whose dimensions differ. It writes an overall status and per-label differences. It cannot determine what the pixels actually show: setting `observed` or a pass field without inspecting the image makes the audit invalid.

If the case `output_contract` specifies another audit file name or schema, use that contract. The plan remains an internal work file, and the script's generic output must not replace mandatory case-specific fields in `result.json`.
