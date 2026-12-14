# Validation record

## Scope

These are local synthetic software tests performed during development. They are not organizer cases, scientific benchmarks, base-Agent comparisons or a platform score. No formal test paper, whiteboard or hidden result is included.

## Reproducible regression suite

Command:

```bash
PYTHONDONTWRITEBYTECODE=1 python -m unittest discover -s tests -v
```

Observed result on 2026-12-14: **9 tests ran and all passed**. The local tool versions were python-pptx 1.0.2, Pillow 12.2.0, LibreOffice 24.2.7.2 and Poppler `pdftotext` 24.02.0. These versions document the development test, not a requirement that the evaluator has identical system builds.

| Area | Regression assertion |
|---|---|
| Visual release binding | A visual review whose `deck_sha256` differs from the rendered deck cannot produce `ready` |
| Evidence release binding | Missing evidence, or an evidence report bound to another deck hash, cannot produce `ready` |
| Failure provenance | A subprocess timeout returns return code 124, captured output and `timed_out: true` for report generation |
| Rich-text safety | A phrase spanning runs raises an explicit error and leaves paragraphs/runs unchanged instead of flattening formatting |
| Table provenance | Changing a native table cell from one synthetic percentage to another changes the slide content hash and appears in text diff |
| Asset paths | `init` rebases a storyboard-relative image to an absolute path; validation finds the actual asset after the map moves to another directory |
| Speaker notes | Empty `speaker_notes` are rejected even though provenance metadata would make the overall notes frame nonempty |
| Evidence linkage | Declared/actual evidence-ID mismatches and claim numbers without numeric checks are reported as errors |
| Result contract | Missing original fields and nonexistent declared artifact paths are reported |

The tests use only temporary synthetic fixtures. They do not assess slide aesthetics, semantic scientific validity or official-case completion.

## End-to-end synthetic smoke test

A two-slide deck was built from an actual PPTX template using synthetic text and a synthetic source visual. The following were executed with the enhanced scripts:

1. template/layout inventory and editable PPTX generation;
2. evidence-map initialization and validation against the final manifest;
3. LibreOffice export to a two-page PDF;
4. Poppler generation of two 1200×900 PNG pages and a contact sheet;
5. actual viewing of both full-size PNGs;
6. finalization with matching render, visual-review and evidence deck hashes.

Observed result: evidence validation had **0 errors** and one intentional warning that visual evidence needs manual comparison; automated rendering checks had **0 errors**; both pages were viewed; `release_report.json` returned `ready` only after the matching reviews were supplied.

A separate two-revision smoke test exercised whole-shape text, within-run phrase, image and notes edits. The diff identified the changed pages and the picture-edit record confirmed crop preservation. This established the basic edit path before the stricter regression suite was added.

## PDF extraction test

A real one-page synthetic PDF was created as a software fixture and processed with `evidence_tool.py extract-pdf`. The resulting page-indexed JSON contained one page and the target sentence was retrieved successfully. This tests command integration, not OCR quality.

## Package checks

The authored package is checked for valid YAML frontmatter, UTF-8 decodability, file-count/size limits, absence of symlinks and absence of credential patterns. Python bytecode caches are excluded. Formal submission is a separate user-authorized action and is not part of this validation record.

## What remains unproven

- scientific quality on the organizer's three fixed cases;
- relative quality or efficiency against the base Agent;
- semantic equivalence of every paraphrase and source quotation;
- support for every highly custom commercial PowerPoint layout, animation or chart type;
- a numeric Playground score, including any target score.
