---
name: academic-slide-template-evidence
description: Convert research papers or an existing scientific deck into an editable academic presentation that genuinely inherits a supplied PowerPoint template, preserves slide-level evidence, and includes audited PDF/PNG renders. Use for academic PPT template application, deck adaptation, slide restructuring, figure fitting, speaker notes, or presentation rendering checks when source materials and a template or starting deck are provided.
---

# Academic slide template and evidence adaptation

Build the requested presentation from the **actual case inputs**, not from the examples in this skill. Preserve scientific claims, the required audience/time/slide count, template inheritance, editability, and traceability. A visually polished deck with unsupported claims, a false template relationship, or missing renders is not complete.

## Runtime contract

At evaluation, the original task statement and `/input/case.json` define the deliverable. Materials may include PDFs, datasets, figures, a `.pptx` template, and a starting deck that must be edited. Work in `/app/work`; place final artifacts in `/app/output`. Write an honest partial `result.json` early, then improve it. Include `case_id` and every field required by the case's original `output_contract`, preserving its field names and value types.

Never treat the files under `examples/` as case content or prepared answers. Do not invent source findings, comparisons, scores, fonts, software state, successful exports, or missing input files.

## Required quality bar

A successful run must satisfy all applicable checks:

- **Source fidelity**: every result number, comparison, limitation, and figure caption is supported by a specific source location. Qualifiers and unfavorable results survive condensation.
- **Presentation logic**: the deck follows the specified audience, duration, and exact slide count; each content slide has one defensible takeaway rather than a paragraph copied from a paper.
- **Real inheritance**: the presentation package derives from the supplied template/starting deck. Slides use named master layouts and suitable placeholders. Creating a default blank deck with copied colors does not qualify.
- **Editable content**: text remains text, figures remain separately positioned objects, and notes remain notes. Do not flatten slides into screenshots.
- **Readable layout**: title/body sizes form a consistent hierarchy, content stays inside the slide and its intended container, figures retain aspect ratio, axes and legends remain legible, and no object unexpectedly overlaps another.
- **Whole-deck consistency**: titles, footers, page numbers, margins, terminology, figure numbering, fonts, and emphasis are checked across every slide, not only the opening slides.
- **Inspectable exports**: produce the actual PDF and one PNG per slide when rendering tools are available. Record any failed or substituted step instead of claiming success.
- **Independent review**: deliver slide evidence, source hashes, build/audit/render reports, change records, uncertainties, and exact reproduction commands.

## Fast route through the skill

Set `SKILL_DIR=/skills/weekly-skill`. If the actual installation root differs, use its real absolute path. The bundled commands use Python 3, `python-pptx`, Pillow, LibreOffice/`soffice`, and Poppler tools; see `README.md` and `references/render-and-recovery.md` for dependency checks and fallbacks.

### 1. Freeze the case requirements before editing

Read `/input/case.json` and the supplied task statement. Record in `/app/work/case_requirements.json`:

- `case_id`, all `output_contract` fields and their types;
- exact slide count or permitted range, audience, language, presentation duration, and required sections;
- whether the task is new-deck creation or adaptation of a starting deck;
- required template, source deck, source papers, figures/data, and forbidden changes;
- source citation and uncertainty requirements;
- requested output filenames and any additional formats.

Resolve contradictory requirements explicitly and record the interpretation. Do not silently replace an immutable input or change the required slide count.

Create `/app/work` and `/app/output`, inventory the inputs, and extract searchable PDF text:

```bash
python "$SKILL_DIR/scripts/inventory_inputs.py" \
  --input-dir /input --out /app/work/input_inventory.json \
  --text-dir /app/work/source_text
```

Read the inventory instead of inferring content from filenames. Relevant specifications are in `references/input-and-contract.md`.

### 2. Read the evidence before choosing slides

Read the extracted text with page breaks and consult rendered PDF pages for figures, equations, tables, and statements that text extraction garbles. For each candidate claim, capture `source_file`, PDF page, section, figure/table label, and a short verbatim support span. Preserve signs, units, denominators, uncertainty intervals, experimental conditions, and distinctions between measured and inferred results.

Use original supplied figure assets where possible. Otherwise crop a rendered source page without stretching or cutting off axes/legends. Do not digitize a value from a figure unless the task requires it; if unavoidable, label it as an estimated read-off with uncertainty.

Plan the exact slide sequence from research problem → method → results → limitations → conclusion, adapting it to the case rather than forcing every paper into identical section headings. Allocate speaking time per slide and keep the total within the stated duration.

See `references/content-and-evidence.md`.

### 3. Inspect and select the real template path

Inspect every candidate `.pptx`:

```bash
python "$SKILL_DIR/scripts/pptx_inventory.py" \
  --deck /path/to/template-or-starting-deck.pptx \
  --out /app/work/template_inventory.json
```

- If a **starting deck** is required, open that deck and adapt its slides. Retain all required original content and source relationships.
- If only a **template** is supplied, instantiate `Presentation(template_path)` and add slides from its own layouts. The builder excludes pre-existing template example slides by default; set `preserve_template_slides=true` only when the case explicitly requires them.
- Match layouts by exact name first, then by explicitly supplied zero-based index. Select placeholders by type/index and record how each was filled.
- Do not use a missing layout silently. Either choose a documented compatible layout and log the substitution, or return partial output if no usable layout exists.
- Preserve theme fonts/colors unless the case explicitly overrides them. Do not rebuild the theme by pasting arbitrary rectangles over a blank deck.

Detailed layout and recovery rules are in `references/template-and-layout.md`.

### 4. Write a slide specification and evidence ledger before building

Create `/app/work/deck_spec.json` following `examples/minimal_deck_spec.json` structurally, but populate it only from the current case. Each slide should contain:

- `source_slide` for an existing slide to edit, or `layout` for a new slide;
- a concise title and an optional slide-level `takeaway`;
- short bullets with claim identifiers, or an intentionally blank visual slide;
- figures with real paths, captions, source locations, and alternative text;
- speaker notes, planned duration, evidence records, and uncertainties.

Use `layout_mode` (`text`, `figure`, `text_figure`, `two_figures`, or `takeaway`) to communicate the intended composition. The builder uses actual template placeholders where available and positioned editable objects where necessary. It does not generate scientific content for you.

The evidence ledger must map each substantive slide to its claims and exact locations. A claim without support must be removed, qualified as an inference with its basis, or listed as unresolved—not presented as a source fact.

### 5. Build once, audit, then repair spec/layout causes

Choose the correct base explicitly. Paths in the slide specification are resolved relative to the specification unless absolute.

For a template-based new deck:

```bash
python "$SKILL_DIR/scripts/build_deck.py" \
  --spec /app/work/deck_spec.json \
  --template /input/template.pptx \
  --output /app/output/presentation.pptx \
  --report-dir /app/output/build
```

For adaptation of an existing deck, replace `--template` with `--starting-deck /input/source.pptx` and provide the intended `source_slide` mapping in the spec. Specified slides are reordered to match the specification; with `prune_unspecified=false`, unmentioned original slides remain after the specified sequence and receive an explicit unresolved-evidence warning. Prefer mapping every retained original slide so all of its content and evidence are reviewed. Removing or keeping source slides must follow the case requirements; never use pruning merely to hide build problems.

Audit the generated package:

```bash
python "$SKILL_DIR/scripts/audit_deck.py" \
  --pptx /app/output/presentation.pptx \
  --evidence /app/output/build/evidence_map.json \
  --out /app/output/build/audit.json
```

Repair the specification or source-to-layout mapping rather than repeatedly shrinking fonts. The audit's overflow field is a heuristic; visual render review is still required. Review all slides, not only reported errors. See `references/template-and-layout.md` for remediation order.

### 6. Export real renders and inspect every page

```bash
python "$SKILL_DIR/scripts/render_deck.py" \
  --pptx /app/output/presentation.pptx \
  --outdir /app/output/rendered
```

The renderer records tool versions, source/output hashes, page count, PDF fonts, PNG dimensions, title visibility, and failures. Inspect the PNG contact sheet and inspect dense slides individually. If LibreOffice substituted a font or corrupted a figure, fix the environment or object and rerun. Do not equate a successful process exit with a visually correct deck.

A missing renderer or font may make the result partial. Keep the editable PPTX and precise failure logs; never fabricate PDF/PNG previews or claim render parity without inspection.

### 7. Finalize the result and reproduction record

The result must contain:

- `case_id`, honest `status` (`success`, `partial`, or `failed`), and all original contract fields;
- paths to the editable deck, PDF, PNGs, evidence map, and reports that actually exist;
- source identities with hashes and page/section/figure locations;
- unresolved uncertainty, missing materials, substitutions, and any manual review limits;
- modifications and the commands needed to rebuild, audit, and render;
- environment/tool/font records. Do not claim unavailable version information.

Validate the result against the actual case contract:

```bash
python "$SKILL_DIR/scripts/check_result.py" \
  --case /input/case.json --result /app/output/result.json \
  --output-dir /app/output --out /app/output/result_validation.json
```

See `references/result-contract.md`. A `success` result requires readable build, audit and render reports in the documented locations, allowed statuses, matching current-PPTX hashes, and the actual PDF/PNG outputs; otherwise use `partial`. Stop after verified outputs are saved and the remaining limitations are explicit. Do not spend the remaining budget adding decorative elements or unsupported content.

## Failure handling

- **Missing material**: identify exactly which required input is absent and which claims/slides it blocks. Do not substitute an invented paper or web result.
- **Unreadable PDF**: try the provided OCR/render tools and retain page-level provenance. If unreadable, mark affected content unresolved.
- **Missing layout/placeholder**: use a compatible named layout and editable text boxes only as a documented fallback; retain the original master/theme and audit the affected slides.
- **Text overflow**: shorten duplicated prose, divide content only if the allowed slide count permits, or move detail to notes. Keep minimum readable sizes; do not hide overflow by reducing all text indiscriminately.
- **Figure failure**: preserve the source file/caption and report the missing asset. Never stretch a figure to fill its box.
- **Missing font**: inspect installed fonts and PDF embedding/substitution. Use a metrically suitable installed family only when allowed, then log the change and rerender.
- **Export failure**: retain PPTX and evidence, save stderr/tool versions, mark `partial`, and state that PDF/PNG parity was not verified.
- **Repeated failure**: after two failures with the same method, stop retrying that method. Preserve reports and use a documented alternative or finish with an honest partial result.

## Self-check before returning

1. Open the PPTX independently and verify slide count, master/layout names, editable text, figures, and notes.
2. Compare each result statement and figure to its evidence entry and original source page.
3. Review every rendered slide for clipping, overlap, font substitution, image integrity, and legible axes/legends.
4. Confirm the PDF page count and one PNG per slide; distinguish automated checks from visual review.
5. Check that every output path exists, all required contract fields are present, and no secrets or temporary credentials were copied to `/app/output`.
6. Ensure uncertainties and changes describe this run, not an example or anticipated benchmark outcome.
