---
name: "evidence-first-academic-slides"
description: "Generate or edit scientific presentations from actual papers, data, templates, and starting decks. Use for academic PPT/PPTX creation, slide restructuring, evidence-mapped figures and claims, speaker notes, template-safe local edits, PDF/PNG rendering, visual QA, and versioned revision. Skip for unsupported literature review or scientific plotting from unavailable data."
---

# Evidence-first academic slides

Deliver an editable, source-faithful scientific presentation under the actual case constraints. For edit/adapt tasks, change only the requested scope. Do not invent research, digitize unavailable curves by guessing, perform an unrequested literature review, or replace the supplied template with a generic design.

## Mandatory priorities

1. Read `/input/case.json`, `/input/task.md`, actual inputs, and the discoverable `environment/resources.yaml`. Never infer source content from labels or filenames.
2. Preserve `case_id`, every original `output_contract` field, required filenames, operation type, audience, language, duration, and exact slide count.
3. Work in `/app/work`; deliver in `/app/output`; never modify inputs.
4. Put complete speaker notes in the PPTX. Bind every scientific claim, number, equation, comparison, and figure to a source file and PDF page/section/figure/table. Derived values need inputs, formula, units, and rounding.
5. Reuse actual masters/layouts/theme/footer and the starting deck. Use original figures unless supplied data supports a redraw.
6. Produce real PDF/PNG previews and inspect every rendered slide. Never claim unexecuted OCR, rendering, checks, or improvements.
7. Save an honest partial result early. Core scientific artifacts take precedence over auxiliary reports and decoration.

## Budgeted execution

Use the 900-second budget in this order:

- **First 15%**: inventory inputs, bind the contract, index sources, inspect template/starting deck, write an initial `result.json` with pending stages.
- **By 55%**: complete the editable deck with exact slide count, visible content, figures, and notes; save `slide_plan.json`, `evidence_map.json`, and a known-good working version.
- **By 75%**: export PDF/PNGs, run structural/evidence checks, inspect every page, and fix scientific or clipping errors.
- **Remaining time**: rerender changed pages, finish version/QA records, validate the actual contract, and stop. Do not start decorative redesign or a second full reconstruction.

If a stage threatens the budget, retain a complete evidence-backed core deck and mark only the unfinished QA stage partial. Do not sacrifice the PDF, notes, or final result JSON to produce extra analytics.

## Tools

Set `SKILL_DIR` to the installed directory (normally `/skills/weekly-skill`). Python tools use `python-pptx` and Pillow; PDF tools use `pdftotext`/`pdftoppm`; rendering uses LibreOffice. Check availability and record missing tools honestly.

```bash
python "$SKILL_DIR/scripts/pdf_index.py" --pdf SOURCE.pdf --out /app/work/source.index.json
python "$SKILL_DIR/scripts/pdf_visual.py" --pdf SOURCE.pdf --page 3 --out /app/work/page-003.png
python "$SKILL_DIR/scripts/deck_tool.py" inspect --deck TEMPLATE_OR_START.pptx --out /app/work/deck.inspect.json
python "$SKILL_DIR/scripts/deck_tool.py" build --plan /app/work/storyboard.json --out /app/output/presentation.pptx --report /app/work/build_report.json
python "$SKILL_DIR/scripts/deck_tool.py" edit --input START.pptx --operations /app/work/edits.json --out /app/output/presentation.pptx --report /app/output/edit_operations.json
python "$SKILL_DIR/scripts/evidence_audit.py" --evidence /app/output/evidence_map.json --index /app/work/source.index.json --plan /app/output/slide_plan.json --deck /app/output/presentation.pptx --out /app/output/evidence_audit.json
python "$SKILL_DIR/scripts/render_deck.py" --deck /app/output/presentation.pptx --out-dir /app/output --work-dir /app/work/render
python "$SKILL_DIR/scripts/deck_tool.py" audit --deck /app/output/presentation.pptx --out /app/output/deck_audit.json
python "$SKILL_DIR/scripts/deck_tool.py" diff --old PREVIOUS.pptx --new /app/output/presentation.pptx --out /app/output/version_diff.json
python "$SKILL_DIR/scripts/package_audit.py" --case /input/case.json --output-dir /app/output --out /app/output/package_audit.json
```

Use task-specified deck/PDF names in these commands. `render_deck.py --pdf-name NAME.pdf` changes the exported PDF name. Schemas and operation examples are in `references/schemas.md`; acceptance/failure rules are in `references/quality_gates.md`. Helpers do not replace scientific reading or visual inspection.

## 1. Bind the actual case

List input files and record path, role, size, and SHA-256 in `input_manifest.json`. Determine create/edit/adapt, source PDFs/data, template/start deck, required output names, fixed constraints, and requested edit scope. Resolve conflicts in `run_log.md`; never silently relax a task constraint.

Create `result.json` immediately with real `case_id`, every original contract field in its declared type, honest `partial` status, valid empty values/containers, uncertainties, and pending stages. Add artifact paths only when the files exist. Update it after each major stage.

## 2. Read sources and establish evidence

Index each PDF and read the actual relevant pages. Distinguish PDF page index from printed page number. Use `pdf_visual.py` for figure/table/equation pages; crop only after seeing the full page. Use the supplied OCR for scanned pages and mark OCR uncertainty until checked against the image.

Before pagination, freeze one source-bounded sentence connecting research question → approach/argument → principal evidence → bounded conclusion. Experimental claims need controls, metrics, sample sizes, uncertainty, and comparison direction. Theory claims need assumptions and validity conditions. Review claims must distinguish source evidence from authors' synthesis. Do not force all paper types into one experimental-results outline.

Write stable evidence IDs with a contiguous source quote, source file, PDF page, locator, supported claim, transformation, and caveat. A figure needs its original identifier/caption/page even when inserted as an image.

## 3. Plan only the required narrative

For create tasks, write the page plan before building. A typical sequence is question/gap → approach → essential methods → question-ordered results → limitations → supported conclusion, adapted to paper type and specified slide count. Every slide must explain its role in the frozen research storyline. When pages are scarce, retain the question, essential method, core evidence, limitations and conclusion; compress generic background first.

Order results by the research questions they answer, not by figure number. Give each result slide one main finding. Use either the title or one takeaway—not both—to state the evidence-bounded answer, retaining comparison direction and applicability conditions. Avoid repeating the same conclusion in the title, takeaway and bullets.

Each slide needs one claim/role, allotted presentation time, visual/source IDs, concise visible content, and notes. Organize notes as: page purpose → explanation sequence → concrete figure/table pointer → transition to the next slide. Notes add evidence interpretation, conditions and limitations instead of reading bullets aloud. Allocate more of the case-specified presentation time to core results and complex figures than to cover or transition pages.

For edit/adapt tasks, inspect and map existing slides first. Preserve correct content and make the smallest justified local changes; do not rebuild the whole deck merely to satisfy this Skill's preferred narrative. Keep a before/after reason for every changed object or slide.

## 4. Preserve the design system

Inspect slide size, real layouts, placeholder indices/types, fonts, colors, footer, and page numbers. Do not assume layout 6 is blank. New slides use real template layouts; build removes only template sample slides while retaining masters/layouts.

Edit a copy of the starting deck. Prefer run/shape-level operations. `deck_tool.py edit` supports text, notes, slide reorder/delete, picture replacement/addition, geometry changes, alt text, and shape deletion. Keep unrelated slides and masters untouched. Do not globally restyle for a local instruction.

Use native editable objects. Keep figures movable, with original captions/source lines and useful alt text. Preserve aspect ratio and all axes, labels, panels, uncertainty marks, and legends. Never cover the footer. When an original figure is clear, reuse it rather than redrawing from unavailable data.

Keep on-slide text to the signposts, key numbers and conclusions needed to follow the talk. If content overflows, remove repetition and peripheral detail first, move explanations and long quotes to notes second, consolidate redundant captions while retaining figure/source identifiers third, and only then make limited local font adjustments. Never shrink the whole deck to force content into the slide count.

## 5. Build the core package early

Unless the case specifies other names, save:

```text
result.json                 presentation.pptx
slide_plan.json             evidence_map.json
change_log.json             input_manifest.json
run_log.md
```

Save the first complete deck under `/app/output` and keep its known-good working copy in `/app/work`. Then export; do not wait for every auxiliary report before creating the deck.

Run the evidence audit. Fix incorrect claims and unsupported scientific numbers. Footer/date/slide-number placeholders are excluded automatically. Use `numeric_exclusions` only for documented non-scientific structural numbers; other verified false positives require `--review numeric_review.json` with a per-number reason. Never exclude or review-away a wrong scientific value to make the audit pass. Quote matching proves traceability, not interpretation or causality.

## 6. Render, inspect, and repair locally

Export PDF and one PNG per slide. Inspect the contact sheet and every full-size page for exact count/order, overflow, overlap, tiny text, font/symbol corruption, figure crop/readability, caption agreement, template margins/footer, and claim–notes–evidence consistency.

Record actual inspection in `visual_qa.json`; scripts must not auto-mark slides inspected. Structural checks do not certify text fitting or scientific quality. After a fix, save a new version, rerender affected output, and inspect it. Check neighboring/following slides after insertion, deletion, or reordering.

## 7. Finalize against the original contract

A normal complete delivery also contains `presentation.pdf`, `slides/slide-001.png ...`, `contact_sheet.png`, `render_report.json`, `evidence_audit.json`, `deck_audit.json`, `visual_qa.json`, and `version_diff.json`. Use the case's names and contract when different; `package_audit.py` discovers actual deck/PDF/preview paths rather than requiring the defaults.

Record versions and per-slide changes with reasons and evidence IDs. `result.json` must reference existing files only and include honest status, sources, uncertainties, errors, changes, and QA. `success` requires the requested editable output, notes, evidence, export, and visual inspection; otherwise use `partial` with stage-specific limits. Run the package audit last, but repair substantive errors rather than weakening checks.

## Stop and failure rules

- Missing material, unreadable material, unsupported evidence, and tool failure are different errors; name the stage.
- Bitmap/no data: insert the original figure, never fabricate a redraw.
- Template slots insufficient: use another real layout or an aligned theme-compatible object.
- Page overflow: reprioritize or move detail to notes, not unreadable font sizes.
- Export failure: preserve PPTX/evidence and mark partial; do not create fake previews.
- Once contract, science, notes, render, and visual checks pass, stop.
