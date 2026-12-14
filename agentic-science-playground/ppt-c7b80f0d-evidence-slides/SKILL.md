---
name: evidence-paper-to-slides
description: Convert a research paper or scientific source bundle into an editable, template-faithful academic presentation with a claim-led slide narrative, page-level evidence citations, distinct speaker notes, and rendered QA. Use when given a paper/PDF plus PPTX/template/starting deck, an audience/time/slide limit, or a request for a verifiable research talk, journal club, thesis update, or conference presentation. Also handles PDF extraction failures, missing fonts, oversized tables, image-only equations, and incomplete evidence without inventing results.
---

# Evidence-grounded paper to academic slides

Turn the **actual supplied source files** into a scientific argument that can be presented and audited. Do not merely compress sections into bullets. Preserve the required template and deliver an editable deck, rendered previews, a page-level evidence map, and an honest structured result.

## Required reading and paths

At runtime, work under `/app/work`, put final artifacts under `/app/output`, and resolve this skill's resources relative to the installed `SKILL.md` (normally `/skills/weekly-skill`). Read these references when their phase begins:

1. `references/runtime-contract.md` — input/output, timing, and partial-result rules.
2. `references/evidence-and-narrative.md` — scientific extraction, slide claims, citations, and notes.
3. `references/deck-spec.md` — the complete `deck_spec.json` schema.
4. `references/quality-gates.md` — rendering, scientific, and delivery checks.
5. `references/failure-playbook.md` — only when a listed failure occurs.

Use the scripts in `scripts/`; they are operational defaults, not substitutes for reading the paper. The model must decide the scientific claims, source spans, slide order, and qualifications.

## Non-negotiable rules

- Read `/input/case.json`, `/input/task.md`, and all referenced material before choosing a storyline. Never infer source content from a filename, domain label, abstract alone, or prior knowledge.
- Treat the paper and supplied task as the sole factual basis. Distinguish the authors' results, prior work, proposed methods, illustrations, and your presentation-level synthesis.
- One slide carries one principal claim. Every scientific claim, number, unit, comparison, and limitation has an evidence entry with a precise source locator. Unsupported content is omitted or explicitly marked unresolved; never fabricate a citation.
- Keep numerical strings, signs, uncertainty, sample sizes, conditions, and qualifiers exactly supported by the source. Do not promote a schematic to experimental evidence or an association to causation.
- Follow the actual audience, duration, slide limit, mandatory sections, template, starting-deck edit/adapt instructions, and software constraints. A slide limit includes every slide unless the task says otherwise.
- Preserve slide size, master/layout, theme, footer, and required existing objects. Do not rebuild a supplied template as a blank white deck.
- Keep body text, tables, and native diagrams editable. Source figure crops may be raster images; never screenshot an entire slide or flatten the deck.
- Speaker notes add the spoken transition, interpretation, conditions, and backup evidence; they must not repeat the visible bullets verbatim.
- Produce both PPTX and real PDF/PNG renders. Inspect every rendered page, not only the export log. Record missing fonts or unresolved layout issues.
- Return all original `output_contract` fields and `case_id` in `result.json`. Include honest status, sources, uncertainties, and change records. A partial result is preferable to a fabricated complete one.

## Workflow

### 1. Inventory inputs and freeze constraints

Create output/work directories and run:

```bash
python3 "$SKILL_DIR/scripts/inspect_inputs.py" \
  --input /input --work /app/work --output /app/output
python3 "$SKILL_DIR/scripts/finalize_result.py" \
  --case /input/case.json --output-dir /app/output --status partial \
  --uncertainty "Run initialized; presentation and verification artifacts are still pending."
```

The second command is mandatory and should finish within the first 90 seconds. It creates a contract-valid partial `result.json` before paper interpretation. Replace it as real artifacts become available; never wait until the end to create the only structured result.

Read `input_inventory.json`, the case JSON, task text, source PDFs, and template/starting-deck inventory. Resolve contradictions explicitly in `run_record.json`; do not silently choose a convenient constraint. Write a `constraints` object containing audience, duration, maximum/exact slides, language, required sections, template path, starting-deck path, edit mode, and output-contract fields.

Check `python-pptx`, PyMuPDF, LibreOffice/`soffice`, Poppler, and available fonts. Install only documented Python dependencies if network/policy permits; otherwise use the available equivalent and record the substitution. Never claim a render or software check that did not run.

### 2. Extract a source index before drafting slides

For each PDF, run:

```bash
python3 "$SKILL_DIR/scripts/extract_pdf.py" \
  --pdf SOURCE.pdf --source-id SOURCE_ID --out /app/work/sources/SOURCE_ID --no-render
```

Start with text-only extraction. After identifying the relevant evidence pages, render only those pages, for example `--render-pages 3,5,7` without `--no-render` (the same command updates the index and retains all page text). Use `pages/page-NNN.txt`, `source_index.json`, and selected page images to locate the research problem, method, primary results, limitations, figures, tables, and captions. Read surrounding paragraphs for figure/table interpretation; captions alone are insufficient. For scanned or malformed PDFs, use the supplied OCR/render tools and mark OCR-derived text as uncertain.

When a slide needs a source figure/table crop, use `extract_assets.py` with a page number and explicit clip rectangle determined from the rendered page:

```bash
python3 "$SKILL_DIR/scripts/extract_assets.py" \
  --pdf SOURCE.pdf --page 5 --clip "x0,y0,x1,y1" \
  --out /app/work/assets/fig2.png --label "Fig. 2" --dpi 220
```

Preserve axis labels, units, legend, panel labels, and essential caption context. Do not crop away conditions needed to interpret a result. Record the PDF, page, clip rectangle, and label in the asset provenance. If exact cropping is unreliable, include the whole relevant figure or use a full-page preview with a clear locator.

### 3. Build the scientific argument and evidence ledger

Draft a one-sentence throughline: **problem/gap → approach → strongest evidence → bounded conclusion**. Allocate slides by evidentiary importance, not by the paper's section order. A typical research talk contains title/context, gap and question, approach, two to five evidence slides, limitations, and conclusion; adapt this to the actual task and source.

For each planned slide, write its claim as a complete, defensible sentence, then attach evidence **before** polishing prose. Include counterevidence, negative results, and limitations that materially qualify the claim. Do not add related-work slides or methodological detail that displaces the strongest result under a tight slide limit.

Create `/app/work/deck_spec.json` using `references/deck-spec.md`. Required per-slide fields include `id`, `title`, `claim`, `layout`, `blocks`, `evidence`, `notes`, and `transition`. Add `narrative_role`, `duration_sec`, and a concise `gold_standard` (`must_state`, `must_not_state`, `required_evidence_ids`) so review can distinguish necessary content from optional prose. Evidence locators must identify `source_id`, `kind`, `page`, and a specific figure/table/section/equation or quoted source span. Add visible short source labels on content slides.

For an adapt task, `unchanged_slide_evidence` must cover every retained slide not otherwise targeted. The final evidence audit fails if any final PPTX slide lacks a record; do not silently drop the provenance of unchanged pages.

### 4. Validate the plan and save a partial deck early

Check the spec before building:

```bash
python3 "$SKILL_DIR/scripts/build_deck.py" \
  --spec /app/work/deck_spec.json --output /app/output/presentation.pptx \
  --template TEMPLATE.pptx --mode new --validate-only
```

Use `--starting-deck START.pptx --mode adapt` when the task requires editing or extending an existing deck. Use `--template TEMPLATE.pptx --mode new` when a new deck must use a template. If neither is supplied, `--mode new` creates a neutral fallback and records that no template was provided.

For local edits to an existing deck, read `references/edit-operations.md` and prefer `edit_deck.py` before any append/build operation:

```bash
python3 "$SKILL_DIR/scripts/edit_deck.py" \
  --input /input/START.pptx --operations /app/work/edits.json \
  --out /app/work/presentation.edited.pptx --report /app/output/edit_operations.json
```

It supports run-format-preserving `replace_text`, `set_text`, table `set_cell`, geometry-preserving `replace_image`, `set_notes`, `move_slide`, and task-authorized `delete_slide`. Locate objects by actual text, shape ID/name, or placeholder index; never assume a shape index. It refuses to overwrite the only input and records before/after content, image hashes, reasons, and evidence IDs. Feed the edited deck to `build_deck.py --mode adapt` only for genuinely new/rebuilt slides.

Then build an honest first complete version as soon as the core slides are ready. Save `deck_spec.json`, `evidence_map.json`, and `run_record.json` under `/app/output` as well as the PPTX so a later failure leaves useful artifacts.

### 5. Generate the editable presentation

```bash
python3 "$SKILL_DIR/scripts/build_deck.py" \
  --spec /app/work/deck_spec.json --output /app/output/presentation.pptx \
  --template TEMPLATE.pptx --mode new
```

The builder uses template layouts and placeholders where possible, preserves source dimensions, creates editable text/tables/shapes, inserts source assets with provenance, adds notes, and writes the evidence map. Multi-block automatic layouts use the actual body-placeholder geometry as the safe content region. Do not post-process the PPTX with an undocumented tool; record every manual or scripted modification in `change_records`.

For an adapt task, inspect existing slides first. Keep required slides and objects, make the smallest justified local edits with `edit_deck.py`, and place new slides coherently. Deletion/reordering is permitted only when the task requires it and must appear in `edit_operations.json`. Merge the resulting change records into `run_record.json`.

### 6. Render, inspect, and repair

```bash
python3 "$SKILL_DIR/scripts/render_check.py" \
  --pptx /app/output/presentation.pptx --spec /app/work/deck_spec.json \
  --out /app/output/rendered --report /app/output/render_report.json
```

Open the generated contact sheet and individual PNGs. Inspect **every page** for clipping, overflow, tiny text, overlapping objects, cropped labels, unsupported glyphs, image distortion, wrong template elements, and inconsistent source labels. Check slide count and notes programmatically. Repair the spec or targeted deck objects and rerender every affected page. Do not manufacture a repair cycle when no issue exists, and do not mark visual checks passed without viewing images. Prioritize scientific errors and clipping; stop optional decoration when the core gates pass.

Run the mechanical traceability audit with one `--index source_id=...` per source:

```bash
python3 "$SKILL_DIR/scripts/evidence_audit.py" \
  --evidence /app/output/evidence_map.json \
  --index paper=/app/work/sources/paper/source_index.json \
  --deck /app/output/presentation.pptx \
  --out /app/output/evidence_audit.json
```

Resolve missing quotations, page mismatches, unsupported visible numbers/units, and invalid derivations; a number merely appearing somewhere on the page still needs contextual review. Complete the scientific audit separately: claim-to-source, number/unit, figure identity, result ownership, uncertainty, and limitations. See `references/quality-gates.md`. After actually viewing the PNGs, update `render_report.json` → `visual_inspection` with `status`, `inspected_pages`, and any `issues`. After actually checking claims against sources, set `run_record.json` → `scientific_audit` to an object containing `status`, `checked_slides`, `corrections`, and `unresolved`; `complete` requires both audits to be marked `passed` and is downgraded otherwise. If `evidence_audit.json` exists and failed, `complete` is also downgraded.

### 7. Finalize the structured result

Copy the final spec to `/app/output/deck_spec.json`. Keep `evidence_map.json`, `evidence_audit.json`, `asset_provenance.json`, `render_report.json`, `run_record.json`, `presentation.pptx`, `presentation.pdf`, and `rendered/slide-*.png` (or document any unavailable item). Finalize with the **actual** case contract:

```bash
python3 "$SKILL_DIR/scripts/finalize_result.py" \
  --case /input/case.json --output-dir /app/output \
  --status complete --pptx presentation.pptx --pdf presentation.pdf
```

Use `--status partial` when any required artifact or verification is unavailable, and supply `--uncertainty "specific limitation"` one or more times. The finalizer preserves every original output-contract field, adds concrete artifact paths and verification summaries, and refuses to label missing files complete. Read `result.json` afterward and verify that its status, sources, uncertainty, and change records describe this run.

## Minimal invocation example

`examples/` contains a synthetic two-slide specification and case JSON; these are interface examples, **not official case results**. The complete commands and expected output shape are in `references/runtime-contract.md` and `examples/result.example.json`.

## Completion standard

Finish only when the deck tells the paper's actual contribution in the required order and limits; every slide is traceable; notes support delivery; the source is editable; all slides have been rendered and viewed; and the structured result accurately reports evidence, verification, unresolved issues, and changes. If time is short, retain the strongest evidence slides and mark omitted secondary material rather than weakening citation or render checks.
