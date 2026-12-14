# `deck_spec.json` specification

The spec is the editable, reviewable bridge between source interpretation and PPTX generation. Coordinates are inches from the slide's upper-left corner. Relative asset paths resolve from the spec file's directory. The builder uses automatic positions when `x/y/w/h` are omitted; explicit positions are preferable for dense scientific figures.

## Top-level object

```json
{
  "schema_version": "1.0",
  "case_id": "actual-case-id",
  "title": "Presentation title",
  "throughline": "Problem → approach → strongest evidence → bounded conclusion",
  "source_documents": [
    {"source_id": "paper", "path": "/input/paper.pdf", "title": "Actual paper title"}
  ],
  "constraints": {
    "audience": "Actual audience",
    "duration_minutes": 12,
    "max_slides": 10,
    "exact_slides": null,
    "language": "en",
    "template": "/input/template.pptx",
    "starting_deck": null,
    "mode": "new"
  },
  "theme": {
    "font_family": "Arial",
    "title_font_size": 28,
    "body_font_size": 20,
    "table_font_size": 14,
    "source_font_size": 10,
    "title_color": "17365D",
    "body_color": "202124",
    "accent_color": "2E75B6",
    "source_color": "5F6368"
  },
  "slides": []
}
```

Use `max_slides`, `exact_slides`, or neither according to the task; do not invent an exact count. Theme values are fallback styling. When a template is required, retain its hierarchy and use only necessary overrides. Colors are six-digit RGB without `#`.

## Slide object

```json
{
  "id": "S04",
  "title": "The proposed method reduces error under the evaluated setting",
  "claim": "Complete proposition supported by the attached evidence, including scope",
  "layout": "Title and Content",
  "target_slide": null,
  "clear_content": false,
  "append_notes": false,
  "blocks": [],
  "evidence": [],
  "source_label": "Source: paper, p. 7, Fig. 3b",
  "notes": [
    "Direct attention to the comparator and explain the supported interpretation.",
    "State a material condition that should not consume limited visible space."
  ],
  "transition": "This result motivates the next robustness check.",
  "narrative_role": "primary_result",
  "duration_sec": 90,
  "gold_standard": {
    "must_state": ["Exact supported result and evaluated condition"],
    "must_not_state": ["Causality or generalization not established by the source"],
    "required_evidence_ids": ["E07"]
  }
}
```

- `layout`: actual layout name or zero-based index for newly added slides. Omit to select a conventional title/content layout.
- `target_slide`: 1-based existing slide to adapt; valid only in `adapt` mode. Omit to append a slide.
- `clear_content`: in adapt mode, remove generated objects and non-title/non-footer content while preserving template title/footer/date/slide-number placeholders and non-generated pictures. Inspect the result carefully when existing pictures are content rather than decoration.
- `append_notes`: append to existing notes instead of replacing them.
- `source_label`: optional override; otherwise generated from evidence. Keep it compact and consistent.
- `notes`: string or list. Must add delivery value beyond visible text.
- `narrative_role` and `duration_sec`: make page order and time allocation auditable; their sum should fit the task duration.
- `gold_standard`: records the necessary statements, prohibited overclaims, and evidence IDs that a reviewer must check.

For adapt mode, add top-level `unchanged_slide_evidence` records for every retained slide not present in `slides`:

```json
{
  "slide_number": 2,
  "title": "Actual retained slide title",
  "claim": "Actual retained scientific claim",
  "visible_text": "Optional source-review copy; the audit reads the PPTX itself",
  "evidence": [{"evidence_id": "E-U02", "source_id": "paper", "kind": "figure", "page": 4, "label": "Fig. 1", "supports": "Retained slide claim"}],
  "numeric_exclusions": [],
  "gold_standard": {"must_state": ["Retained supported takeaway"]}
}
```

`slide_number` is the final 1-based position after any moves/deletions. A targeted slide and an unchanged record may not share a number. The evidence audit rejects missing or duplicate final-slide records.

## Content blocks

### Bullets

```json
{
  "type": "bullets",
  "items": [
    {"text": "Primary supported point", "level": 0},
    {"text": "Necessary condition or subordinate detail", "level": 1}
  ],
  "font_size": 20,
  "use_placeholder": true,
  "x": 0.7, "y": 1.5, "w": 5.2, "h": 4.8
}
```

`items` may also be plain strings. Use placeholders when suitable; set `use_placeholder: false` or explicit coordinates for custom placement. Limit hierarchy to what the audience can follow.

### Text and callout

```json
{"type": "text", "text": "Short editable statement", "font_size": 20}
{"type": "callout", "text": "Bounded takeaway", "fill": "EAF2F8", "line": "2E75B6", "bold": true}
```

### Source image

```json
{
  "type": "image",
  "path": "assets/fig3b.png",
  "caption": "Fig. 3b; original axes and conditions retained",
  "alt_text": "Description of the actual visual evidence",
  "provenance": {
    "source_id": "paper",
    "page": 7,
    "label": "Fig. 3b",
    "clip_pdf_points": [50, 120, 510, 460],
    "dpi": 220
  }
}
```

The builder fits the image without distortion. Use source crops only for evidence that remains legible and properly contextualized. Do not use a full-slide image as a substitute for editable text.

### Editable table

```json
{
  "type": "table",
  "columns": ["Method", "Error (unit)", "Condition"],
  "rows": [["Baseline", "exact source value", "exact source condition"], ["Proposed", "exact source value", "same condition"]],
  "col_widths": [2, 1, 2],
  "font_size": 14,
  "row_height": 0.48
}
```

`row_height` is an optional inches-per-row target; the table is compact by default and never exceeds its allocated block height. Every row must match the number of columns. Record the source table/rows/columns in evidence. Label omitted rows or derived calculations; do not silently alter precision or units.

## Evidence object

```json
{
  "evidence_id": "E07",
  "source_id": "paper",
  "kind": "table",
  "page": 8,
  "label": "Table 2, rows 2–3, Error column",
  "section": "4.1 Main results",
  "quote": "Optional exact supporting sentence from nearby prose",
  "supports": "The exact visible statement supported by this locator",
  "caveat": "Evaluated dataset and comparator; no broader claim",
  "asset": "assets/table2-selection.png",
  "verification": "verified_against_source"
}
```

Required: `evidence_id`, `source_id`, `kind`, `page`, `supports`, and at least one precise locator among `label`, `section`, `quote`, `equation`, or `locator`. IDs are unique across the deck. `verification` describes the actual check; structural validation does not set it for you.

For a calculated presentation value, add a derivation rather than treating the result as directly reported:

```json
{
  "derivation": {
    "expression": "(after - before) / before",
    "inputs": {"before": 1.0, "after": 2.0},
    "result": 1.0,
    "units": "fraction (100% when multiplied by 100)",
    "rounding": "exact for these synthetic inputs"
  }
}
```

Expressions permit named inputs, numeric constants, parentheses, `+`, `-`, `*`, `/`, and `^`. Inputs must occur on the cited page; the auditor recomputes the expression. Units and rounding remain subject to scientific review.

A slide may declare `numeric_exclusions` for non-scientific values such as a presenter-supplied date that would otherwise trigger numeric traceability warnings. Exclusions must be explicit and justified; never use them to hide an unsupported research result.

## Automatic layout

- One block: full safe content region.
- Two blocks with one image: text/image columns in their specified order.
- Two non-image blocks: two columns.
- Three/four blocks: two-column grid; the third of three spans the lower row.
- More than four: vertical stack, usually a signal to reduce density or split if allowed.

The content region uses the selected layout's actual body-placeholder geometry when available, then a conservative fallback otherwise. Explicit coordinates must remain within the actual slide and avoid template objects. Run `render_check.py` and view every page regardless of automatic validation.
