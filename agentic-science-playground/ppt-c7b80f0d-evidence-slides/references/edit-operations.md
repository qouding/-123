# Local edit operations

Use `edit_deck.py` when an actual starting deck requires adaptation. The input JSON contains an `operations` array applied in order. Every operation should include `reason` and, for scientific changes, `evidence_ids`. Output must be a new versioned file.

```json
{
  "operations": [
    {
      "op": "replace_text",
      "slide": 3,
      "placeholder_idx": 1,
      "find": "old supported wording",
      "replace": "new source-supported wording",
      "all": false,
      "reason": "Align the claim with the cited result",
      "evidence_ids": ["E03"]
    },
    {
      "op": "replace_image",
      "match_slide_text": "Unique existing slide text",
      "shape_name": "Picture 4",
      "path": "/app/work/assets/fig2.png",
      "alt_text": "Actual source figure description",
      "provenance": {"source_id": "paper", "page": 5, "label": "Fig. 2"},
      "reason": "Replace the placeholder with the supplied evidence figure"
    },
    {
      "op": "set_notes",
      "slide": 3,
      "text": "Interpretation, condition, transition, and backup locator.",
      "append": false
    },
    {"op": "move_slide", "from": 5, "to": 4, "reason": "Present the primary result before robustness"},
    {"op": "delete_slide", "match_slide_text": "Unique redundant slide text", "reason": "Task slide limit requires removing secondary material"}
  ]
}
```

## Selectors

- Slides: 1-based `slide`, or `match_slide_text` resolving to exactly one slide.
- Shapes: exactly one of `shape_id`, `shape_name`, `placeholder_idx`, or `contains_text`; combinations are allowed but must resolve uniquely.
- `replace_text` preserves run formatting, including matches spanning runs. `set_text` retains the first run's formatting and is intended for a single paragraph.
- `set_cell` uses zero-based `row` and `column` on a uniquely selected native table.
- `replace_image` preserves the target picture's geometry and crop, changes its image relationship, and records old/new hashes and source provenance.
- `set_notes` replaces or appends actual speaker notes.
- `move_slide` uses 1-based `from`/`to`; `delete_slide` requires an explicit task justification.

After editing, inspect `edit_operations.json`, merge its `change_records` into `run_record.json`, update evidence for changed and unchanged final slides, and render the resulting deck. If slides moved or were deleted, remap all final 1-based `slide_number` values before running `evidence_audit.py`.
