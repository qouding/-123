# Evidence, visual review, and result formats

## Page-indexed source JSON

`evidence_tool.py extract-pdf` creates one JSON document per source:

```json
{
  "source_id": "paper",
  "source_path": "/input/actual.pdf",
  "source_sha256": "observed hash",
  "extraction_method": "pdftotext -layout -enc UTF-8",
  "page_count": 1,
  "pages": [{"page": 1, "text": "actual extracted text", "character_count": 20}],
  "warnings": []
}
```

For OCR replacements, retain the same structure and change `extraction_method` to the actual OCR/review process. Do not mark unreviewed OCR as exact.

## Evidence map

The evidence map has `case_id` and a `slides` array. Each slide contains `slide`, `title`, `narrative_role`, `uncertainty`, `declared_evidence_ids`, `evidence`, and optionally `no_source_reason` for a non-scientific title/agenda page. `init` preserves the storyboard's `evidence_ids` as `declared_evidence_ids` and rebases relative asset paths to audited absolute paths while retaining `asset_path_original`.

A text-backed evidence entry has this form:

```json
{
  "evidence_id": "s02-e01",
  "claim": "The exact slide claim being supported",
  "source_id": "paper",
  "page": 3,
  "locator": "Results, second paragraph",
  "support_kind": "text",
  "verbatim_support": "A short exact source passage containing the support",
  "numeric_checks": [
    {"value": "0.05 mV", "source_text": "exact source phrase containing 0.05 mV"}
  ],
  "status": "supported",
  "uncertainty": ""
}
```

The values above are interface illustrations, not scientific content to reuse. `verbatim_support` and `source_text` must occur on the cited page after whitespace/case normalization. Evidence IDs must be globally unique and match `declared_evidence_ids` in order. When a manifest is supplied, the exact claim must occur in that slide's visible text, including native table cells and grouped shapes. Every numeric token in a claim requires a corresponding `numeric_checks` entry. Numeric checks should include consequential values, units, inequalities and signs exactly as printed. Do not include a value solely because it resembles the claim; verify the scientific meaning yourself.

For an original source figure or table, use `support_kind` `figure`, `table`, or `image`; provide a figure/table/region `locator` and the extracted `asset_path`. A caption may be placed in `verbatim_support`, but visual comparison remains required. For a case-provided data table, use `support_kind` `data` and the actual page/locator. Use `status: uncertain` plus a concrete `uncertainty` whenever support remains incomplete.

## Visual review JSON

Inspect the contact sheet and every full-size PNG, compare inserted visuals and text with their sources, then record:

```json
{
  "reviewed_at": "actual UTC timestamp",
  "reviewer": "executing agent",
  "deck_sha256": "hash from the final render report",
  "source_comparison_completed": true,
  "slides": [
    {
      "slide": 1,
      "status": "pass",
      "checks": ["no clipping", "fonts legible", "footer intact", "source visual matches"],
      "issues": []
    }
  ],
  "remaining_limitations": []
}
```

Use `status: fail` and describe concrete issues for any page needing repair. `source_comparison_completed` must be `false` if that comparison was not actually performed. Do not mark all pages passed from the contact sheet alone. If rendering failed, do not create a fictitious visual review.

`render_qa.py finalize` returns `ready` only when automated errors are absent, every rendered page has a passing review, source comparison is explicitly complete, and an evidence report with no errors is supplied. The visual review, evidence report and render report must all carry the same final `deck_sha256`; a review of an earlier or unrelated deck is rejected. Warnings and remaining limitations remain visible.

## Change and run records

For generation, record the initial version and each later revision in `change_log.json`:

```json
{
  "versions": [
    {
      "version": "v001",
      "artifact": "work/versions/deck_v001.pptx",
      "reason": "Initial source-grounded draft",
      "changes": ["Created the planned slide sequence"],
      "evidence_ids": ["actual IDs"],
      "manifest": "work/versions/deck_v001.manifest.json",
      "render_report": "work/render/v001/render_report.json"
    }
  ],
  "delivered_version": "v001"
}
```

For editing, merge the observed per-edit records emitted by `apply-edits` with version/render references. Store consecutive page diffs under `diffs/`. `run_log.json` should list actual commands or tool invocations, their success/failure, retries and dependency substitutions. Do not fabricate elapsed time or token counts.

## Result JSON assembly

The case's original `output_contract` is authoritative. Copy its required structure rather than substituting this fallback. Populate every field with observed values and add the actual `case_id` as required by the runtime contract.

Only if no original structure is discoverable, use this minimal fallback while preserving the case's requested artifact names:

```json
{
  "case_id": "actual case ID",
  "status": "partial",
  "artifacts": {
    "presentation_pptx": "presentation.pptx",
    "presentation_pdf": "presentation.pdf",
    "slide_previews": "slides/",
    "evidence_map": "evidence_map.json",
    "deck_manifest": "deck_manifest.json",
    "release_report": "release_report.json"
  },
  "sources": [{"source_id": "paper", "sha256": "observed hash"}],
  "uncertainties": ["specific unresolved issue"],
  "change_records": ["change_log.json", "diffs/"],
  "warnings": ["specific tool or validation warning"]
}
```

Use `success` only when all required artifacts and reviews are complete. Use `partial` for a usable but incomplete result and `failed` when no usable deck is produced. Paths must identify existing final artifacts. Never include credentials, hidden-test claims, unobserved comparisons or benchmark scores.

Finally run:

```bash
python "$SKILL_DIR/scripts/evidence_tool.py" validate-result \
  --case /input/case.json --result /app/output/result.json \
  --output-dir /app/output --output /app/output/result_report.json
```

This checks the real `case_id`, every interpretable original contract field and declared type, and the existence of paths under `artifacts`. It does not replace manual inspection of unsupported contract constructs or scientific review.
