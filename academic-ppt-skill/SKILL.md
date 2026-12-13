---
name: evidence-first-academic-slides
description: Generate or edit scientific presentations from actual papers, data, templates, and starting decks. Use for academic PPT/PPTX creation, slide restructuring, evidence-mapped figures and claims, speaker notes, template-safe local edits, PDF/PNG rendering, visual QA, and versioned revision. Preserves scientific facts and original masters while delivering editable and independently auditable results.
---

# Evidence-first academic slides

## Goal and boundary

Turn the **actual supplied research material** into a fixed-audience, fixed-time, fixed-length presentation whose slide claims can be traced to source evidence and whose rendered output has been inspected. Also support local edits without damaging unrelated slides, layouts, or masters.

This Skill handles presentation selection, ordering, evidence binding, template-safe editing, and delivery QA. It does not invent research, improve the underlying study, perform a literature review, or redraw data that were not supplied. When the case names one narrower operation, perform that operation rather than expanding scope.

## Non-negotiable rules

1. Read `/input/case.json`, `/input/task.md`, and the actual files before drafting. Never infer paper content from a title, filename, domain label, or these instructions.
2. The supplied paper, data tables, template, and starting deck are the facts and design authority. Preserve the original output contract and `case_id` exactly.
3. Work only under `/app/work`; deliver actual results under `/app/output`. Never modify inputs. Save a partial but honest deliverable early, then improve it.
4. Every scientific sentence, number, equation, comparison, and figure must have a source locator. Do not round, extrapolate, or silently correct source values. Derived values require explicit inputs, formula, units, and rounding.
5. Use an original figure when data or permission to redraw is absent. Never substitute a decorative image, synthetic curve, guessed graphical abstract, or unlabeled placeholder for evidence.
6. Reuse the supplied master, layouts, theme, footer, and starting deck. Do not rebuild the template as a generic deck or apply global restyling for a local edit.
7. A PPTX without speaker notes, evidence map, real export, or inspection is incomplete. A successful file conversion alone is not visual QA.
8. Never claim that unchecked content, missing software, OCR, or rendering succeeded. Distinguish missing material, unreadable material, unsupported claims, and execution failure.

## Tools

Resolve `SKILL_DIR` to the installed Skill directory (normally `/skills/weekly-skill`). Scripts require Python 3; `deck_tool.py` also requires `python-pptx` and Pillow. PDF indexing requires `pdftotext`; rendering requires LibreOffice and `pdftoppm`. Check availability rather than assuming it. If a dependency is unavailable, use an available equivalent or return a partial result with the failed stage and retain earlier artifacts.

```bash
python "$SKILL_DIR/scripts/pdf_index.py" --pdf SOURCE.pdf --out /app/work/source.index.json
python "$SKILL_DIR/scripts/deck_tool.py" inspect --deck TEMPLATE.pptx --out /app/work/template.inspect.json
python "$SKILL_DIR/scripts/deck_tool.py" build --plan /app/work/storyboard.json --out /app/output/presentation.pptx --report /app/work/build_report.json
python "$SKILL_DIR/scripts/deck_tool.py" edit --input START.pptx --operations /app/work/edits.json --out /app/output/presentation.pptx --report /app/output/edit_operations.json
python "$SKILL_DIR/scripts/evidence_audit.py" --evidence /app/output/evidence_map.json --index /app/work/source.index.json --plan /app/output/slide_plan.json --deck /app/output/presentation.pptx --out /app/output/evidence_audit.json
python "$SKILL_DIR/scripts/render_deck.py" --deck /app/output/presentation.pptx --out-dir /app/output --work-dir /app/work/render
python "$SKILL_DIR/scripts/deck_tool.py" audit --deck /app/output/presentation.pptx --out /app/output/deck_audit.json
python "$SKILL_DIR/scripts/deck_tool.py" diff --old PREVIOUS.pptx --new /app/output/presentation.pptx --out /app/output/version_diff.json
python "$SKILL_DIR/scripts/package_audit.py" --case /input/case.json --output-dir /app/output --out /app/output/package_audit.json
```

See `references/schemas.md` for machine-readable plans and records, and `references/quality_gates.md` for acceptance and failure handling. The scripts assist mechanical work; they do not replace reading, slide-level scientific judgment, or looking at rendered slides.

## Procedure

### 1. Bind the contract and inventory inputs

Read all input files and record their paths, sizes, SHA-256 hashes, and roles in `/app/output/input_manifest.json`. Identify:

- operation: create, edit, or adapt;
- source documents and usable data tables;
- required template and/or starting deck;
- audience, language, duration, exact slide count, and aspect ratio;
- required filenames and every field in the original `output_contract`;
- requested edit scope and any elements that must remain unchanged.

Resolve contradictions explicitly in the run log. Exact user/task constraints take precedence over aesthetic preferences. Do not silently change page count, language, or template. Create `/app/output/result.json` immediately with the real `case_id`, `status: "in_progress"`, known paths, and pending stages; update it as artifacts become real.

### 2. Index sources before writing slide prose

Run `pdf_index.py` for each PDF. Inspect extracted text page by page and render relevant pages when figure labels, equations, tables, or scanned text need visual reading. Maintain the distinction between PDF page index and printed page number.

Read enough of the actual paper to establish the research question, study design or argument, methods, principal results, and limitations. For experimental work, verify sample sizes, controls, metrics, uncertainty, and comparison baselines. For theory, preserve assumptions, definitions, derivation conditions, and validity domain. For reviews, distinguish the reviewed evidence from the authors' synthesis.

Create the evidence ledger before the storyboard. Each ledger item contains a short quote or table/caption locator, source file, PDF page, section/figure/table identifier, supported claim, and any transformation. A figure extracted from a PDF still needs its original figure number, caption, and page. OCR-derived labels or numbers remain uncertain until checked against the image.

### 3. Design the narrative and page-level contract

Write `/app/output/slide_plan.json` before building. Unless the task specifies another structure, use this narrative logic and adapt it to the paper type:

1. title and precise talk context;
2. problem, gap, and why it matters to the stated audience;
3. question/hypothesis and approach overview;
4. only the methods needed to interpret the results;
5. results ordered by the research question, not mechanically by figure number;
6. limitations and validity conditions;
7. conclusion and supported implications.

Allocate the exact required slide count, including title and closing slides. Give every slide one declarative, evidence-bounded title or claim, a narrative role, allotted time, source IDs, planned visual, and speaker-note intent. Prefer a result figure with a specific takeaway over a list of paragraphs. Use section dividers only when the allotted length justifies them.

Keep visible text concise: normally at most four short bullets or one compact evidence-led statement plus a figure. Do not force a methods slide when the audience needs only a schematic, and do not omit limitations merely to save a result slide. Notes should explain the slide, qualify causal language, give transitions, and fit the allotted time rather than repeat visible bullets.

For an edit/adapt task, first map existing slides to this plan. Preserve correct slides and make the smallest justified additions, deletions, reordering, or text changes. Record why each changed slide is necessary.

### 4. Inspect and preserve the design system

Inspect the template and starting deck before editing. Record slide dimensions, layouts and placeholder indices, theme/explicit fonts, font sizes, colors, footers, page numbers, and recurring visual elements. Choose a real layout for each new slide; do not assume that layout 6 is blank or that placeholder index 0 is the body.

For a new deck from a template, `deck_tool.py build` removes only sample slides while retaining masters and layouts. For an edit task, copy the starting deck to a versioned working file and use `edit` or equivalent local operations. Do not clear all slides. Replace text at run/shape level where possible, preserve shape IDs and formatting, and leave unrelated slides untouched.

Use the template's typography and colors. If adding an unplaced object is unavoidable, align it to the existing content grid and inherit nearby styles. Never cover a footer or page number. Keep original aspect ratios; crop only external whitespace, never axes, uncertainty bars, labels, or caption evidence.

### 5. Build editable slides and bind evidence

Use native PowerPoint text, shapes, tables, and pictures. Do not flatten a whole slide into an image. Keep figures as separate movable objects with captions and source lines. Provide alt text for inserted visuals when practical. Put complete speaker notes in the actual PPTX notes field, not only in a separate document.

Extract real figure regions from supplied PDFs at sufficient resolution. Check the full figure, panel labels, axes, units, legends, and captions after cropping. Redraw only from supplied numerical data or an explicitly digitized table; save the data and plotting script, label the transformation, and retain a reference to the original. Otherwise insert the original visual.

Create `/app/output/evidence_map.json` with stable IDs and link each content slide to its claim and visual evidence. Title-only slides may set `evidence_required: false`; all other slides require evidence unless the task explicitly asks for a presenter-specific transition with no scientific content. Run `evidence_audit.py` and resolve quote mismatches, missing locators, and unsupported numbers. An automated quote match establishes traceability, not scientific completeness; reread claims for scope and causality.

### 6. Save versions and make revision reversible

Keep at least:

- `v00_input`: hash/reference to the untouched starting deck, if any;
- `v01_storyboard`: approved plan and evidence ledger;
- `v02_editable`: first complete editable deck;
- `v03_rendered`: deck after render/visual fixes;
- final delivery.

Avoid copying bulky binaries unnecessarily; hashes plus versioned working copies are sufficient when the run log gives exact paths. For every revision, record slide, operation, before/after text or geometry, reason, evidence IDs, and timestamp in `change_log.json`. Use `deck_tool.py diff` to generate a machine-readable per-slide diff. Do not overwrite the only known-good version.

### 7. Render and inspect every slide

Run `render_deck.py` to produce `/app/output/presentation.pdf`, `/app/output/slides/slide-001.png` (and subsequent pages), `contact_sheet.png`, and `render_report.json`. If LibreOffice fails, retry only with a diagnosed configuration fix; retain the PPTX and mark rendering incomplete if it still fails.

Run `deck_tool.py audit`, then visually inspect the contact sheet and **every full-size slide**. Check:

- exact slide count and intended order;
- text overflow, clipping, overlap, tiny type, orphaned lines, and empty placeholders;
- font substitution, garbled symbols, equations, subscripts, and non-Latin text;
- figure cropping, panel labels, legends, resolution, aspect ratio, and caption agreement;
- template margins, footers, page numbers, and color contrast;
- correspondence between visible claims, notes, evidence map, and source.

Do not mark a warning resolved without rerendering or inspecting the affected slide. Make local fixes, save a new version, rerender, and diff against the known-good version. Prioritize scientific and clipping errors over decorative changes; stay within the runtime budget.

### 8. Deliver a self-describing result

A complete run normally contains:

```text
/app/output/
  result.json
  presentation.pptx
  presentation.pdf
  slides/slide-001.png ...
  contact_sheet.png
  slide_plan.json
  evidence_map.json
  evidence_audit.json
  deck_audit.json
  render_report.json
  visual_qa.json
  package_audit.json
  change_log.json
  version_diff.json
  input_manifest.json
  run_log.md
```

Use task-specified filenames when different. `result.json` must include all original `output_contract` fields and real `case_id`, plus honest status, artifact paths, sources, uncertainties, changes, and QA outcomes. Reference existing files only. Status is `success` only when required editable output, evidence, notes, export, and visual inspection are complete; use `partial` with stage-specific errors otherwise. Run `package_audit.py` last and repair actionable contract errors without changing scientific facts.

## Edit-operation requirements

For compression, expansion, audience/language changes, or figure replacement:

- identify target slides from actual content, not only slide position;
- preserve terminology, symbols, source numbers, and narrative order unless explicitly changed;
- maintain an explicit before/after record and evidence link for every altered claim;
- do not alter masters or unrelated slides;
- rerender changed slides and check following slides after insertion, deletion, or reordering;
- when an instruction conflicts with source facts, retain the facts and report the conflict instead of complying silently.

## Stop conditions

Stop expanding scope once the contract, evidence, rendering, and version checks pass. If time is short, deliver the complete evidence-backed core narrative with honest partial QA rather than adding decorative slides. Never fill missing content with plausible prose merely to reach `success`.
