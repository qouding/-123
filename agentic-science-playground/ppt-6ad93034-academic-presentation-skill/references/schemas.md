# Schemas and minimal records

All paths below are runtime paths, not Skill-submission files. Keep the original case contract when it is more specific. JSON must be UTF-8 and contain only actual observations, paths, and calculations.

## `storyboard.json` / `slide_plan.json`

`deck_tool.py build` consumes this structure. Inspect the template before selecting layouts. `slide`, `layout_name`, and `evidence_ids` should also be retained in the delivered `slide_plan.json` even if another builder is used.

```json
{
  "case_id": "example-only",
  "mode": "create_from_template",
  "template": "/input/template.pptx",
  "slide_count": 2,
  "style": {
    "font_name": "Arial",
    "title_size": 28,
    "body_size": 20,
    "caption_size": 11,
    "source_size": 9,
    "color": "172033",
    "margin_inches": 0.6,
    "bottom_reserve_inches": 0.75
  },
  "slides": [
    {
      "slide": 1,
      "role": "title",
      "layout_name": "Title Slide",
      "title": "Example title only",
      "claim": "",
      "time_seconds": 30,
      "bullets": [],
      "visuals": [],
      "notes": "Example speaker notes; replace with actual talk notes.",
      "evidence_required": false,
      "evidence_ids": []
    },
    {
      "slide": 2,
      "role": "result",
      "layout_name": "Title and Content",
      "title": "A source-bounded result claim goes here",
      "claim": "The full claim is stored in evidence_map.json.",
      "time_seconds": 90,
      "bullets": ["Concise interpretation supported by E001"],
      "visuals": [
        {
          "path": "/app/work/figure.png",
          "caption": "Original figure/panel number and descriptive caption",
          "source": "Source filename, PDF page, figure number",
          "alt_text": "Describe axes, encodings, and the supported pattern",
          "box_inches": [6.4, 1.4, 6.2, 4.8]
        }
      ],
      "source_line": "Source: actual paper, PDF p. N, Fig. N",
      "notes": "Explain the evidence, limitations, and transition; do not merely repeat bullets.",
      "evidence_required": true,
      "evidence_ids": ["E001"]
    }
  ]
}
```

Optional bullet objects have `text` and `level`. Visual `box_inches` is `[x, y, width, height]`; the builder contains the image within that box without cropping. Omit explicit font/color values when the template should inherit them. For an existing deck, do not use `build`; use local edit operations.

When `--deck` is used, the evidence audit also checks numeric tokens in actual visible slide text. Footer/date/slide-number placeholders are excluded automatically. Use a slide-level `numeric_exclusions` array only for a documented structural number that is not a scientific claim; derived values are allowed only through their linked `derived` evidence record. For other verified false positives, pass `--review numeric_review.json` with explicit dispositions:

```json
{"reviews": [{"slide": 2, "number": "2026", "classification": "non_scientific", "reason": "Conference year inherited from the supplied template; not a study result."}]}
```

Every unmatched scientific number remains an error. Do not use a review disposition to excuse an unsupported result; add its real evidence or correct the slide.

## `evidence_map.json`

Use one record for each independently checkable scientific claim or visual. `quote` must be a contiguous passage on the stated PDF page; table and figure captions are valid quotes. `source_file` may be the indexed absolute path or basename. PDF pages are 1-based.

```json
{
  "case_id": "example-only",
  "claims": [
    {
      "id": "E001",
      "slide": 2,
      "kind": "result",
      "claim": "A claim containing exactly the value reported by the source.",
      "source_file": "paper.pdf",
      "pdf_page": 4,
      "locator": "Results, Fig. 2 caption",
      "quote": "A verbatim passage from that page supporting the claim.",
      "transform": "compressed",
      "derivation": null,
      "uncertainty": "Preserve any source confidence interval or caveat here."
    }
  ]
}
```

Allowed `transform` values are `verbatim`, `compressed`, `translated`, `original_figure`, and `derived`. For `derived`, set `derivation` to an object with `expression`, `inputs` (including source IDs and units), and `rounding`. If a quote crosses a page boundary, split it into separate records rather than inventing a locator. A translated visible claim still needs the original-language quote. Evidence IDs must be globally unique and linked to the same slide in the plan. Figure/table/visual records need a nonempty `locator`; an optional `asset_path` is resolved relative to `evidence_map.json` and, when supplied, must exist and is hashed into the audit.

For title/closing slides with no scientific claim, set `evidence_required: false` in the plan. A closing slide that repeats results must link the corresponding evidence again.

## Local `edits.json`

Operations run in order and slide numbers refer to the deck state at that step. Shape IDs come from `deck_tool.py inspect`.

```json
{
  "operations": [
    {
      "op": "replace_text",
      "slide": 2,
      "shape_id": 4,
      "old": "exact old run text",
      "new": "source-consistent replacement",
      "reason": "Example only: correct a transcription after checking E001"
    },
    {
      "op": "set_notes",
      "slide": 2,
      "notes": "Updated actual speaker notes with evidence and transition.",
      "reason": "Keep notes synchronized with visible content"
    },
    {"op": "move_slide", "from": 4, "to": 3, "reason": "Present the baseline before the comparison"},
    {"op": "replace_picture", "slide": 3, "shape_id": 7, "path": "/app/work/reviewed-figure.png", "alt_text": "Source-faithful figure description", "reason": "Replace only the requested figure; contain it within the old frame without cropping"},
    {"op": "set_geometry", "slide": 3, "shape_id": 7, "box_inches": [5.8, 1.4, 6.4, 4.5], "reason": "Align the replacement to the existing content grid"},
    {"op": "add_picture", "slide": 3, "path": "/app/work/additional-source-figure.png", "box_inches": [6.0, 1.4, 5.8, 3.8], "caption": "Original figure number and caption", "source": "paper.pdf, PDF p. 4", "reason": "Add required source evidence as a movable object"},
    {"op": "delete_shape", "slide": 3, "shape_id": 9, "reason": "Remove only the obsolete caption after its replacement is verified"},
    {"op": "set_alt_text", "slide": 3, "shape_id": 7, "text": "Figure description", "reason": "Accessible visual description"}
  ]
}
```

`set_text` replaces an entire shape's text and requires a formatting review. Both text operations accept `expected_old`; the edit stops if the current whole-shape text differs. Add `evidence_ids` to scientific operations for the edit report. Relative template, picture, and operation paths resolve relative to their plan/operations JSON. `delete_slide` requires `slide`; `delete_shape` requires `slide` and `shape_id`. `set_geometry` takes `[x,y,width,height]` in inches. `replace_picture` retains the picture shape ID, resets old cropping, and contains the new image within the previous frame; inspect the rendered aspect ratio and caption. `add_picture` creates a separate editable picture and optional caption/source. The tool refuses in-place input overwrite. For native charts/tables or complex grouped-object changes, use a scoped `python-pptx` script and record equivalent before/after information.

## `change_log.json`

```json
{
  "versions": [
    {
      "version": "v02_editable",
      "path": "/app/work/v02_editable.pptx",
      "sha256": "actual-file-hash",
      "parent": "v01_storyboard",
      "created_at": "actual ISO-8601 timestamp"
    }
  ],
  "changes": [
    {
      "version": "v03_rendered",
      "slide": 2,
      "operation": "replace_text",
      "before": "actual before text",
      "after": "actual after text",
      "reason": "actual reason",
      "evidence_ids": ["E001"],
      "created_at": "actual ISO-8601 timestamp"
    }
  ],
  "rollback": "Copy the named known-good version to a new working file; never rewrite input files."
}
```

## `visual_qa.json`

This is a human/agent visual inspection record; scripts must not auto-populate `inspected: true`.

```json
{
  "status": "passed",
  "deck_sha256": "SHA-256 of the exact final PPTX reviewed",
  "source_comparison_completed": true,
  "contact_sheet": "/app/output/contact_sheet.png",
  "checks_performed": ["overflow", "overlap", "font", "figure_crop", "caption", "footer", "contrast"],
  "slides": [
    {
      "slide": 1,
      "preview": "/app/output/slides/slide-001.png",
      "inspected": true,
      "status": "passed",
      "issues": [],
      "fixes": []
    }
  ],
  "uncertainties": []
}
```

Use `partial` for the overall status when a slide could not be rendered or inspected. Record each real issue and the version in which it was fixed; do not mark resolved solely because a structural audit passes. The `slides` array must be ordered and cover exactly `1..N`; the hash and source-comparison fields bind the record to the same final deck used by evidence and render audits.

## `result.json`

Preserve every original `output_contract` field, then use the following portable superset when no more specific schema is given:

```json
{
  "case_id": "actual case identifier",
  "status": "success | partial | failed",
  "editable_presentation": "/app/output/presentation.pptx",
  "exported_pdf": "/app/output/presentation.pdf",
  "previews": ["/app/output/slides/slide-001.png"],
  "slide_plan": "/app/output/slide_plan.json",
  "evidence_map": "/app/output/evidence_map.json",
  "sources": [{"file": "actual source", "sha256": "actual hash", "pages_used": [1]}],
  "slide_count": 1,
  "notes_complete": true,
  "template_preserved": true,
  "render_report": "/app/output/render_report.json",
  "visual_qa": "/app/output/visual_qa.json",
  "evidence_audit": "/app/output/evidence_audit.json",
  "package_audit": "/app/output/package_audit.json",
  "versions": "/app/output/change_log.json",
  "changes": "/app/output/version_diff.json",
  "uncertainties": [],
  "errors": [],
  "run_log": "/app/output/run_log.md"
}
```

Initialize with `partial`, valid empty values/containers, and pending stages; do not declare nonexistent artifacts or use type-invalid placeholders. Add each real path when its artifact exists. Do not set `template_preserved`, `notes_complete`, or `status` from intention; derive them from actual files and checks. `package_audit.json` is created after final `result.json`, so update the result only if its path or status changes, then rerun the audit. Final deck, evidence, render, and visual reports must carry the same `deck_sha256`.
