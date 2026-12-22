# Evidence-grounded Paper to Academic Slides

A focused agent-callable Skill for one problem: restructuring actual research papers into editable academic talks without breaking claim-to-figure/table/source alignment. Template fidelity, notes and rendered QA are delivery gates; tools are invoked only when the case needs them rather than as a mandatory all-tools pipeline.

## What it solves

Scientific slide generation often fails after a readable deck has been produced: section summaries replace the research argument, figure references drift, numerical qualifiers disappear, a template is flattened, notes repeat the slide, or a successful export conceals broken layouts. This Skill makes those failures inspectable through a structured specification, title/evidence/notes-time rehearsals, and a chain of executable checks.

## Included resources

- `SKILL.md`: trigger conditions and end-to-end agent procedure.
- `scripts/inspect_inputs.py`: hashes and inventories actual case files, output contract, template layouts, PDFs, tools, and fonts.
- `scripts/extract_pdf.py`: 1-based page text, source-page renders, metadata, and candidate evidence lines.
- `scripts/extract_assets.py`: resolution-controlled PDF crops with source/page/clip provenance.
- `scripts/build_deck.py`: validates `deck_spec.json`, maps retained-slide evidence, and builds editable PPTX in template-new or starting-deck-adapt mode using template body bounds.
- `scripts/edit_deck.py`: local run-format-preserving text edits, native table cells, image replacement with stable geometry/crop, notes, slide move/delete, and before/after records.
- `scripts/evidence_audit.py`: checks exact quotes, visible numeric/unit tokens, and explicit derivations against cited PDF pages.
- `scripts/render_check.py`: actual LibreOffice PDF export, work-only per-slide PNGs for full inspection, one delivered contact sheet, structural checks, and a separate visual-inspection record.
- `scripts/finalize_result.py`: preserves plain-object or JSON-Schema output contracts, fills artifact provenance, and downgrades unaudited completion claims.
- `scripts/self_test.py`: synthetic software regression test; no scientific-quality claim.
- `references/`: evidence/narrative method, spec schema, runtime contract, quality gates, failures, and fair comparison protocol.
- `examples/`: explicitly synthetic minimum input/spec/result shape.

## Installation

Python 3.10+ is recommended. Runtime PDF/Office tools are normally provided by the challenge environment.

```bash
python3 -m pip install -r requirements.txt
```

Required Python packages are `python-pptx`, PyMuPDF, Pillow, and lxml. Real PDF/PNG previews require LibreOffice (`libreoffice` or `soffice`); PyMuPDF or Poppler is used for page rendering. Font discovery uses Fontconfig when available. Missing tools produce an honest partial result rather than a fabricated preview.

## Quick start

Set `SKILL_DIR` to this directory, then inspect the actual input:

```bash
python3 "$SKILL_DIR/scripts/inspect_inputs.py" \
  --input /input --work /app/work --output /app/output
python3 "$SKILL_DIR/scripts/finalize_result.py" \
  --case /input/case.json --output-dir /app/output --status partial \
  --uncertainty "Run initialized; artifacts pending"
python3 "$SKILL_DIR/scripts/extract_pdf.py" \
  --pdf /input/paper.pdf --source-id paper --out /app/work/sources/paper --no-render
```

Read the actual source and create `/app/work/deck_spec.json` according to `references/deck-spec.md`. Then build and render:

```bash
python3 "$SKILL_DIR/scripts/build_deck.py" \
  --spec /app/work/deck_spec.json \
  --template /input/template.pptx --mode new \
  --output /app/output/presentation.pptx
python3 "$SKILL_DIR/scripts/render_check.py" \
  --pptx /app/output/presentation.pptx \
  --spec /app/work/deck_spec.json \
  --out /app/work/rendered \
  --delivery-dir /app/output/rendered \
  --report /app/output/render_report.json
python3 "$SKILL_DIR/scripts/evidence_audit.py" \
  --evidence /app/output/evidence_map.json \
  --index paper=/app/work/sources/paper/source_index.json \
  --deck /app/output/presentation.pptx \
  --out /app/output/evidence_audit.json
```

For an existing deck, perform local edits first and append/rebuild only when needed (see `references/edit-operations.md`):

```bash
python3 "$SKILL_DIR/scripts/edit_deck.py" \
  --input /input/starting.pptx --operations /app/work/edits.json \
  --out /app/work/edited.pptx --report /app/output/edit_operations.json
python3 "$SKILL_DIR/scripts/build_deck.py" \
  --spec /app/work/adapt_spec.json \
  --starting-deck /app/work/edited.pptx --mode adapt \
  --output /app/output/presentation.pptx
```

`target_slide` updates an existing 1-based slide; omitting it appends. Existing slides are never cleared wholesale in adapt mode. Inspect `clear_content` carefully around non-generated pictures, which are preserved because they may be required logos or source visuals.

After viewing every PNG and auditing every scientific claim, copy the final spec. Replace `12` with the actual final slide count and run:

```bash
python3 "$SKILL_DIR/scripts/finalize_result.py" \
  --case /input/case.json --output-dir /app/output --status complete \
  --visual-inspected-pages 1-12 --scientific-audited-pages 1-12
```

These flags are explicit attestations of work actually performed. The finalizer forces `partial` if required artifacts or real renders are missing, if evidence mapping, visual inspection, and scientific audit do not each cover exactly all final pages, or if final output contains anything other than one `rendered/contact-sheet.png`. Full per-slide PNGs remain in `/app/work/rendered` for inspection. Its `efficiency_record` reports first-deck timestamp/time, total runtime, build events, and recorded edit pages. These are measured run values; edited pages are not mislabeled as human corrections.

## Outputs

The standard output set is `presentation.pptx`, `presentation.pdf`, exactly one `rendered/contact-sheet.png`, `deck_spec.json`, `evidence_map.json`, `evidence_audit.json`, `asset_provenance.json`, `render_report.json`, `edit_operations.json` when applicable, `run_record.json`, and `result.json`. Per-slide PNGs are retained only in `/app/work/rendered` for complete visual inspection, avoiding the evaluator's 32-image cross-run limit. Actual case contract fields take precedence and are preserved.

## Regression test

```bash
python3 scripts/self_test.py --report /tmp/ppt-skill-self-test.json
```

The 33-check synthetic suite covers early partial delivery, PPTX reopening, native tables, notes, evidence IDs, local text/image/table edits, slide ordering/deletion, unchanged-master and retained-evidence checks, template body bounds, real PDF/PNG export, work-only per-slide inspection images, single-contact-sheet delivery, extra output-PNG rejection, selective source rendering, quote normalization, safe derivations, output-contract preservation, negative audits, measured efficiency fields, explicit full review attestation, and incomplete visual/evidence coverage rejection. It does not view images or assess scientific correctness.

## Scope and limitations

- The model must read and interpret the paper; scripts do not infer scientific validity from evidence-field presence.
- Source figures and image-only equations can remain raster with provenance; body text, tables, and callouts remain editable.
- The builder supports common text, bullet, image, table, and callout layouts. Highly specialized animations, chart types, or template interactions may require targeted `python-pptx` operations recorded in `run_record.json`.
- Overflow/collision metrics are review aids. Actual rendered-image inspection is mandatory.
- No official hidden cases, whiteboards, benchmark scores, or prepared formal answers are included.

## Maintenance

Keep `deck-spec.md`, examples, and builder behavior synchronized. After changes, run the synthetic regression and an authorized real template/source pair when available. Record modifications and unresolved limitations rather than silently weakening a gate. See `CHANGELOG.md` and `VALIDATION.md`.
