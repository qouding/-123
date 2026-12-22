# Runtime and delivery contract

## Inputs

The evaluator installs this skill at `/skills/weekly-skill` and supplies the original case at `/input/case.json`, `/input/task.md`, and the referenced scientific material. Paths and filenames vary. Read the case and task, then resolve actual files; never assume that a label describes the paper correctly.

Common optional inputs are a paper PDF, supplementary PDF/text/data, a PPTX template, a starting PPTX, fonts, images, and an explicit audience/duration/slide limit. An actual master/layout-based template and an edit/adapt starting deck take precedence over visual preferences in this skill.

## Environment

Recommended and tested interfaces:

- Python 3.10+
- `python-pptx` 1.0.x for editable presentations and notes
- PyMuPDF 1.24+ for PDF text, geometry, and source-figure crops
- LibreOffice/`soffice` for PPTX-to-PDF rendering
- Poppler `pdftotext`, `pdfinfo`, and `pdftoppm` as extraction/render fallbacks
- Pillow for image/contact-sheet inspection support

Install the Python dependencies from `requirements.txt` only if they are absent and installation is permitted. Record actual versions in `run_record.json`; do not assert a version that was not checked. If Office rendering is unavailable, retain the editable PPTX and any permitted alternative preview, set partial status, and identify the missing renderer.

## Workspace and final outputs

Use `/app/work` for extraction and drafts. Use `/app/output` for retained deliverables:

| File | Meaning |
|---|---|
| `presentation.pptx` | Editable source presentation using the required template/starting deck |
| `presentation.pdf` | Actual exported presentation, when a renderer is available |
| `rendered/contact-sheet.png` | Exactly one delivered PNG overview; full per-slide PNGs remain in `/app/work/rendered` for visual inspection and are not delivered, preventing the evaluator's 32-image cross-run truncation |
| `deck_spec.json` | Final claim-led slide plan and notes |
| `evidence_map.json` | Page-level source locators and claims |
| `evidence_audit.json` | Mechanical quote, visible-number/unit, and derivation traceability checks |
| `asset_provenance.json` | Source PDF/page/clip provenance for reused assets |
| `render_report.json` | Technical checks plus separately recorded human/agent visual inspection |
| `run_record.json` | Input identifiers, constraints, tool versions, uncertainties, chronological changes, and `narrative_audit` for title-sequence/evidence-logic/notes-time rehearsal |
| `edit_operations.json` | Before/after records for local starting-deck edits, when applicable |
| `result.json` | Created in the first 90 s as partial; updated with all original output-contract fields, `case_id`, status, artifacts, sources, uncertainty, changes, measured `efficiency_record`, and exact final-page coverage for evidence/visual/scientific review |

Use the case's exact output field names in `result.json`; the table does not authorize deleting or renaming contract fields. Relative artifact paths are relative to `/app/output`.

## Suggested 900-second budget

- 0–90 s: inventory inputs, inspect template/tools, and write the first contract-valid partial `result.json`.
- 90–210 s: text-index all sources, read the contribution/evidence/limitations, and render only relevant pages.
- 210–360 s: draft the spec, apply required local edits, and save a first complete editable deck plus mapping.
- 360–510 s: improve the strongest evidence slides and source assets; freeze optional decoration.
- 510–720 s: export, inspect all slides, perform targeted repairs, and rerender affected pages.
- 720–870 s: evidence/scientific audits and final structured result.
- 870–900 s: reserve for artifact existence and status verification.

Save a partial but honest deck and result before optional refinements. If the first complete deck is not present by 360 s, reduce secondary content rather than delaying the deck and result further. Do not spend the remaining budget on decorative styling while evidence, required slides, or renders are missing.

## Minimal synthetic invocation

From the installed skill directory, with dependencies available:

```bash
python3 scripts/build_deck.py \
  --spec examples/deck_spec.example.json \
  --output /tmp/example-presentation.pptx --mode new
python3 scripts/render_check.py \
  --pptx /tmp/example-presentation.pptx \
  --spec examples/deck_spec.example.json \
  --out /tmp/example-rendered --delivery-dir /tmp/example-delivery \
  --report /tmp/example-render-report.json
```

The example uses a fabricated source identifier solely to demonstrate the interface; it is labeled synthetic and is not evidence of scientific performance or an official case result.

## Partial-result behavior

Set `status` to `partial` if required source material cannot be read, a required template cannot be applied, essential claims remain unverified, the deck cannot be exported, or visual inspection was not completed. Name the failed component and its consequence. `failed` is appropriate only when no usable deck or mapping can be produced. Missing material, unreadable material, and an unsuccessful run are different states and must not be collapsed into a generic success message.
