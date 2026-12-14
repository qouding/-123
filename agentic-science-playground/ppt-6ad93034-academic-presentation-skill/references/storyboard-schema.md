# Storyboard and edit specifications

All paths in a JSON specification are resolved relative to that JSON file unless absolute. Coordinates are inches from the slide's upper-left corner. Slide numbers are one-based. Shape IDs come from the inventory of the exact deck revision being edited.

## Generation storyboard

Required top-level fields:

- `case_id`: actual case identifier;
- `template`: existing PPTX template;
- `slides`: non-empty array in final page order.

Optional top-level fields:

- `remove_template_slides`: defaults to `true` in generation mode; set `false` only when the case requires retaining template content slides;
- `footer_font_size_pt`: defaults to 9.

Each slide supports:

| Field | Meaning |
|---|---|
| `title` | Concise, claim-led visible title; required |
| `layout` | Existing layout `{"name": "..."}` or `{"index": 1}`; use the inventory |
| `narrative_role` | Context, question, method, result, limitation, conclusion, etc. |
| `subtitle` | Optional subtitle; requires a subtitle placeholder |
| `bullets` | Strings or `{"text": "...", "level": 0}` objects |
| `body_box_inches` | `[left, top, width, height]` fallback if no body placeholder exists |
| `body_font_size_pt` | Optional explicit size; omit to inherit template styling |
| `figures` | Real source visuals with `path`, `box_inches`, `caption` and optional caption styling |
| `callout` | Optional short editable text; requires `callout_box_inches` |
| `source_note` | Short visible source citation |
| `speaker_notes` | Required nonempty explanation and transitions, not repeated bullets or metadata-only notes |
| `evidence_ids` | Stable IDs corresponding to `evidence` entries |
| `evidence` | Evidence entries defined in `evidence-and-result.md` |
| `uncertainty` | Slide-specific unresolved limitation, or an explicit empty/none statement |

The builder reserves 0.35 inch at the bottom of each figure box when a caption is present. A custom `caption_box_inches` can control its placement. Image insertion uses aspect-ratio containment, not forced stretching.

## Local edit specification

An edit file contains `{"changes": [...]}`. Apply edits to a copied starting deck with `deck_tool.py apply-edits`. Every change should include `reason` and scientific changes should include `evidence_ids`.

Common target fields are `slide` plus exactly one stable `shape_id` or `shape_name`.

### Set an entire shape's text

```json
{
  "slide": 2,
  "shape_id": 7,
  "op": "set_text",
  "expected_old": "Old visible text",
  "text": "Source-verified replacement",
  "reason": "Align terminology with the paper",
  "evidence_ids": ["s02-e01"]
}
```

`expected_old` is a concurrency guard; the edit stops if the current text differs. The first run's formatting is retained where possible. Use direct `python-pptx` editing for complex mixed-format paragraphs.

### Replace a phrase without resetting all formatting

```json
{
  "slide": 3,
  "shape_id": 9,
  "op": "replace_text",
  "old": "old term",
  "new": "source term",
  "reason": "Terminology correction",
  "evidence_ids": ["s03-e01"]
}
```

Replacement operates inside individual runs. If the phrase spans runs or paragraphs, the command stops rather than flattening rich text; use a focused `python-pptx` edit and record the same before/after evidence.

### Replace an image while retaining its frame and crop

```json
{
  "slide": 4,
  "shape_id": 5,
  "op": "replace_image",
  "path": "assets/source_figure.png",
  "reason": "Use the uncropped original figure",
  "evidence_ids": ["s04-e01"]
}
```

### Move or resize a shape

```json
{
  "slide": 4,
  "shape_id": 5,
  "op": "move_resize",
  "left": 0.7,
  "top": 1.5,
  "width": 5.8,
  "height": 3.4,
  "reason": "Remove a rendered overlap"
}
```

Only supplied geometry fields change. `delete_shape` is available when removal is explicitly justified. `set_notes` requires only `slide` and `text`; it replaces that slide's notes.

## Version rule

Never apply edits in place. Use `deck_v001.pptx`, `deck_v002.pptx`, and so on. For every revision, retain its manifest and change record; compare consecutive manifests into a page-level diff. A final artifact must point to the final manifest and final change record, not an earlier draft.
