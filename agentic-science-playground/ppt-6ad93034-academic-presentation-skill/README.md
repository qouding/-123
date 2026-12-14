# Evidence-constrained academic presentation Skill

- Playground challenge: `ppt-6ad93034`（学术 PPT 生成与编辑）
- Repository directory: `agentic-science-playground/ppt-6ad93034-academic-presentation-skill/`
- Entry point: `SKILL.md`
- Validation: `VALIDATION.md`; synthetic regression suite: `tests/test_regressions.py`

This is an independent subdirectory. Other works in the repository are unrelated and are not modified by this package.

## What it provides

This package guides an Agent through academic PPT generation and local revision with four linked controls:

1. a claim-led storyboard tied to actual source pages;
2. use of the supplied PowerPoint master/layouts or non-destructive editing of a starting deck;
3. page-level evidence validation and explicit uncertainty;
4. real PDF/PNG rendering, mandatory visual review, manifests, diffs and change records.

It contains no prepared research answers or formal test outputs. All scientific content is derived at run time from the supplied case.

## Installation and dependencies

The evaluator installs this directory at `/skills/weekly-skill`. For standalone use, set `SKILL_DIR` to this directory. Python 3.10+ is recommended.

- Required Python package: `python-pptx` (see `requirements.txt`).
- Optional Python package: Pillow, used for aspect-ratio inspection and contact sheets.
- External tools: `pdftotext` for page-indexed extraction; LibreOffice/`soffice` for PPTX-to-PDF export; `pdfinfo` and `pdftoppm` for page-count and PNG checks; `fc-list` for explicit-font checks.

Install the Python dependency if it is not already available:

```bash
python -m pip install -r "$SKILL_DIR/requirements.txt"
```

If an external tool is absent, use the environment's documented equivalent and record the substitution. A missing renderer or OCR engine cannot be repaired by claiming success in JSON.

## Invocation

Read `SKILL.md` first. The normal sequence is:

```bash
python "$SKILL_DIR/scripts/evidence_tool.py" extract-pdf --help
python "$SKILL_DIR/scripts/deck_tool.py" inspect --help
python "$SKILL_DIR/scripts/deck_tool.py" build --help
python "$SKILL_DIR/scripts/deck_tool.py" apply-edits --help
python "$SKILL_DIR/scripts/render_qa.py" render --help
python "$SKILL_DIR/scripts/render_qa.py" finalize --help
```

The complete runtime workflow is in `SKILL.md`; JSON interfaces are in `references/`; a synthetic two-slide example is in `examples/minimal-example.md`.

## Inputs

- case identifier, task instructions and original output contract;
- actual paper/research materials;
- an editable PPTX template for generation or a starting PPTX for adaptation;
- audience, language, time and exact slide-count constraints;
- any case-specific rules for figure cropping, redraw and citation.

## Outputs

The standard output set is an editable PPTX, real PDF and page PNGs, storyboard, speaker notes inside the PPTX, page-level evidence map/report, deck manifest, visual/release reports, change log/diffs, run log and contract-compliant `result.json`. Original case field names and artifact requirements override defaults.

## Scope and known limits

- Automated evidence checks establish literal source support and coverage, not scientific validity; the executing Agent must compare claim meaning and visuals with the source.
- Automated geometry checks do not prove the absence of text overflow. Full-size rendered-page inspection is required.
- The generic builder covers common title/body/figure/callout layouts. Complex native charts, equations or highly custom layouts may require direct `python-pptx` work on a copy of the real template.
- Bitmap figures without underlying data are reused or cropped, not digitized by guesswork.
- The local editor handles targeted text, notes, picture replacement, geometry and deletion. Complex multi-run rich text or slide restructuring should use a focused `python-pptx` edit and the same manifest/diff/render process.
- Font discovery only detects explicitly named runs and installed system families; theme-font rendering still needs visual inspection.

## Reproducible regression tests

Run the synthetic suite without writing bytecode into the package:

```bash
PYTHONDONTWRITEBYTECODE=1 python -m unittest discover -s tests -v
```

The nine tests cover release/visual/evidence hash binding, missing evidence rejection, timeout records, safe cross-run edit failure, table-number diffs, relative-asset rebasing, mandatory speaker notes, evidence-ID/numeric binding, and original result-contract/artifact checks. They use temporary synthetic fixtures and do not measure scientific presentation quality or predict a platform score.

For an authorized real template/source pair, also run the full build → evidence → LibreOffice PDF/PNG → visual review → finalize sequence. See `VALIDATION.md` for the actual development checks.

## Self-check

Confirm that no submission file contains credentials, that there are no symlinks, bytecode caches or binary documents, and that the package remains within the task's text-file and size limits. The examples are illustrative and must not be copied into formal case outputs.
