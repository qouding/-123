---
name: academic-presentation-evidence
description: >-
  Generate or revise editable academic presentations from papers, research materials,
  real PowerPoint templates, or starting decks. Use when a task requires claim-led
  slide planning, source figures/tables, speaker notes, page-level evidence mapping,
  template preservation, PDF/PNG rendering, or versioned slide edits. Preserves
  scientific qualifiers and reports missing evidence or failed rendering honestly.
---

# Academic presentation generation and editing

## Purpose and boundary

Turn the **actual supplied research material** into an editable, claim-led presentation whose scientific statements and visuals can be traced to source locations. Support both template-based generation and local editing of a starting deck. This Skill does not perform a literature review, invent missing results, beautify a deck by overwriting its master, or treat successful file export as proof of scientific or visual correctness.

The fixed case instructions and original `output_contract` take precedence over every generic convention below. Do not use example content as case content.

## Runtime contract

- Read `/input/case.json`, `/input/task.md`, all listed source files, the actual template and any starting deck. Read `/input/environment/resources.yaml` or the discoverable `environment/resources.yaml` when present.
- Work only in `/app/work`; put final deliverables in `/app/output`. Never modify `/input` or overwrite a starting deck.
- This file and its resources are installed at `/skills/weekly-skill`. Set `SKILL_DIR=/skills/weekly-skill` in shell commands.
- Create `/app/output/result.json` early with the real `case_id`, every original `output_contract` field, honest `status`, sources, uncertainties and change records. Expand it as artifacts become available. If a tool fails, preserve the partial result rather than deleting it.
- Use actual native logs and observed results. Do not invent benchmark comparisons, scores, software state, extracted data or completed visual review.
- The execution budget is limited. Inspect inputs once, save a complete draft early, and spend remaining effort on source verification and rendered-page repair rather than repeated wholesale regeneration.

## Required output set

Unless the original contract specifies different names or additional fields, produce:

- `/app/output/presentation.pptx`: editable slides using the supplied master/layouts or the revised starting deck;
- `/app/output/presentation.pdf` and `/app/output/slides/slide-*.png`: real export and page previews;
- `/app/output/storyboard.json`: final page plan, including narrative roles, claims and speaker notes;
- `/app/output/evidence_map.json` and `/app/output/evidence_report.json`: page-level source support and validation findings;
- `/app/output/deck_manifest.json`: final slide/shape/text/notes inventory and file hash;
- `/app/output/change_log.json` and `/app/output/diffs/`: versions, reasons and page-level changes;
- `/app/output/render_report.json`, `/app/output/visual_review.json` and `/app/output/release_report.json`: automated checks, actual visual findings and final release state;
- `/app/output/run_log.json`: commands/tools used, failures, retries and limitations;
- `/app/output/result.json`: the original result contract, real `case_id`, artifact paths, source identifiers, status, uncertainties and changes;
- `/app/output/result_report.json`: final `case_id`, original-contract field/type and declared-artifact validation.

Use paths relative to `/app/output` inside `result.json` unless the case contract says otherwise. Runtime PPTX/PDF/PNG artifacts are expected; they are not part of the authored Skill package.

## Workflow

### 1. Establish the case contract and save a partial result

Read before planning:

1. `case_id`, task mode, audience, language, presentation time and exact slide-count limits;
2. source papers/materials, templates, starting deck and permitted figure-processing rules;
3. the original `output_contract`, including required field names, types and nested structures;
4. available PDF, OCR, Office rendering, font and browser tools from the actual environment.

Classify the mode explicitly:

- **Generate**: a real template is supplied and no starting content deck must be preserved.
- **Adapt/edit**: a starting deck is supplied or the request concerns selected pages. Preserve all non-target slides and edit a copy.
- **Mixed**: preserve the starting deck and add only the requested slides using an existing layout.

Record missing inputs separately from unreadable inputs and execution failures. Never infer paper content from a filename, topic label or prior knowledge. If a required template is absent, report that fact and use a plainly labeled fallback only if the case permits it.

Check the runtime dependency once:

```bash
python - <<'PY'
import importlib.util
print('python-pptx:', bool(importlib.util.find_spec('pptx')))
print('Pillow:', bool(importlib.util.find_spec('PIL')))
PY
```

If `python-pptx` is absent and package installation is available, install the version in `requirements.txt`. Otherwise use the provided editable Office tool and document the substitution; do not claim that the helper ran.

### 2. Build a source inventory and page-indexed text

Assign stable `source_id` values and record path, SHA-256, document type and extraction method. For each text PDF:

```bash
mkdir -p /app/work/sources /app/work/assets
python "$SKILL_DIR/scripts/evidence_tool.py" extract-pdf \
  --pdf /input/ACTUAL_PAPER.pdf --source-id paper \
  --output /app/work/sources/paper.json
```

Use the real filename. Inspect extraction warnings and page text. For scanned or low-yield pages, render those pages and apply the available OCR tool; store the corrected page-indexed extraction with its OCR method. Inspect original page images for figures, tables, equations and labels even when text extraction succeeds.

Extract or crop **real** source visuals into `/app/work/assets`. Keep figure/table numbers, axis labels, units and legends legible. Do not use placeholder images. Do not redraw a visual from a bitmap by guessing values. Redraw only when underlying data or exact values are supplied and the case permits it; label the result as adapted/replotted and preserve the original citation. Otherwise reuse or crop the original visual and record the source region.

### 3. Write a claim–evidence ledger before slide prose

Extract the research question, method, principal results and limitations from the actual source. For each candidate slide claim, record:

- exact claim text and narrative purpose;
- `source_id`, one-based PDF page and section/figure/table/region locator;
- a short `verbatim_support` passage for text evidence;
- every consequential number, sign, inequality, unit and uncertainty as a numeric check;
- support kind (`text`, `figure`, `table`, `data`, `metadata`) and extracted asset path where applicable;
- `supported` or `uncertain`, with the unresolved point stated explicitly.

Keep measured observations, source-reported conclusions and the presenter's inference distinct. Preserve qualifiers, negative results, experimental scope and limitations. Do not silently round values or upgrade a correlation to causation. A source's abstract alone cannot support details present only in the full text.

### 4. Plan the minimum sufficient slide sequence

Follow the requested slide count exactly. Give each slide one dominant claim and one narrative role, such as context, question, approach, validation, result, limitation or conclusion. A useful default order is:

1. title and research context;
2. gap/question and why it matters;
3. method or experimental design at the level needed to interpret results;
4. results ordered by the argument rather than mechanically by figure number;
5. limitations and scope;
6. conclusion with the supported takeaway.

Adapt this order to the case. Do not add a generic outline slide when it displaces required evidence. Give important results their own page when they carry separate claims. Put detailed derivations, secondary statistics and provenance in notes rather than overcrowding the slide. Keep terminology, symbols, figure numbering and citation numbering consistent with the source and requested language.

For each slide, write speaker notes that explain the transition, the evidence and any uncertainty; notes must not merely repeat visible bullets. Record a short visible `source_note` such as `Source: paper, Fig. 2, p. 5` and stable evidence IDs in notes.

Use `references/storyboard-schema.md` for the JSON format. Save the storyboard before building the deck.

### 5. Preserve the real template or starting deck

Inventory the actual deck and layouts:

```bash
python "$SKILL_DIR/scripts/deck_tool.py" inspect \
  --deck /input/ACTUAL_TEMPLATE_OR_START.pptx \
  --output /app/work/template_inventory.json
```

Inspect layout names, placeholder types, dimensions, existing footers, fonts and theme. Use the closest existing layout; do not replace the master with a blank default theme. Respect existing title/body levels and footer conventions. Do not paste a full-slide screenshot in place of editable text.

For **generation**, populate a source-grounded storyboard and build:

```bash
python "$SKILL_DIR/scripts/deck_tool.py" build \
  --spec /app/work/storyboard.json \
  --output /app/work/versions/deck_v001.pptx \
  --manifest /app/work/versions/deck_v001.manifest.json
```

The builder uses existing layouts and placeholders, inserts real images with aspect-ratio containment, adds editable captions/footers and writes speaker notes. If the required design cannot be represented by the generic builder, use `python-pptx` directly on a copy of the template while preserving its master and theme.

For **adapt/edit**, address slides by one-based number and shapes by the stable `shape_id` from the inventory. Prefer `replace_text` for a local phrase and `set_text` with `expected_old` for a whole shape. Use `replace_image` to retain picture geometry and crop. Every change needs a reason and, where scientific, evidence IDs.

```bash
python "$SKILL_DIR/scripts/deck_tool.py" manifest \
  --deck /input/ACTUAL_START.pptx --output /app/work/versions/before.manifest.json
python "$SKILL_DIR/scripts/deck_tool.py" apply-edits \
  --deck /input/ACTUAL_START.pptx --edits /app/work/edits_v001.json \
  --output /app/work/versions/deck_v001.pptx \
  --manifest /app/work/versions/deck_v001.manifest.json \
  --change-log /app/work/versions/deck_v001.changes.json
python "$SKILL_DIR/scripts/deck_tool.py" diff \
  --before /app/work/versions/before.manifest.json \
  --after /app/work/versions/deck_v001.manifest.json \
  --output /app/work/versions/deck_v001.diff.json
```

The editor refuses to overwrite the source. Re-inspect after structural edits; shape IDs from another deck or an earlier revision are not interchangeable.

### 6. Validate evidence against the built deck

Initialize the evidence map from the storyboard, then complete any missing locators and assets:

```bash
python "$SKILL_DIR/scripts/evidence_tool.py" init \
  --storyboard /app/work/storyboard.json --output /app/output/evidence_map.json
python "$SKILL_DIR/scripts/evidence_tool.py" validate \
  --evidence /app/output/evidence_map.json \
  --sources /app/work/sources/paper.json \
  --manifest /app/work/versions/deck_v001.manifest.json \
  --output /app/output/evidence_report.json
```

Pass additional source JSON files after `--sources` when used. Title/agenda slides may use `no_source_reason` only when they make no scientific claim. Do not mark a claim supported merely because its topic resembles the quoted text; compare claim and source yourself. Automated validation checks mapping completeness and literal support, not scientific validity. Visually compare every inserted figure/table with its source.

The initialized map preserves declared evidence IDs and safely rebases relative figure assets. Validation requires globally unique IDs, exact agreement with the storyboard's declared IDs, each exact claim in the corresponding deck slide, and a numeric check for every numeric token in a claim. After any scientific edit, update the storyboard/evidence together and rerun validation against the **final** manifest. The report records the deck SHA-256 for release binding.

Resolve every evidence error. Preserve warnings that genuinely remain and summarize them in `result.json`.

### 7. Render, inspect, repair and version

Render each meaningful revision into a separate directory:

```bash
python "$SKILL_DIR/scripts/render_qa.py" render \
  --deck /app/work/versions/deck_v001.pptx \
  --outdir /app/work/render/v001 \
  --report /app/work/render/v001/render_report.json \
  --expected-slides ACTUAL_REQUIRED_COUNT \
  --deck-manifest /app/work/versions/deck_v001.manifest.json
```

Use a new empty render directory for each revision; the renderer rejects a nonempty directory to prevent stale artifacts. For adapt/edit mode, add `--baseline-manifest /app/work/versions/before.manifest.json`. Geometry/notes problems already present on a completely unchanged baseline slide become explicit warnings; new or edited slides remain strict.

Inspect the contact sheet and **every full-size page PNG**. Check text overflow and clipping, line breaks, font substitution, placeholder collisions, image crop, legibility of labels/units, alignment, footer consistency and faithfulness to source figures. Automated geometry checks do not detect all text overflow and cannot certify visual fidelity.

Write `/app/work/render/v001/visual_review.json` using the format in `references/evidence-and-result.md`. Its `deck_sha256` must match the render report; finalization also requires an evidence report bound to that same hash. Only mark a page `pass` after actually viewing it. Record source comparison explicitly. If any page fails, make the smallest justified edit, save `deck_v002.pptx`, create a new manifest/diff/change record, rerun evidence validation and render again. Do not hide unresolved issues.

Finalize the release record:

```bash
python "$SKILL_DIR/scripts/render_qa.py" finalize \
  --report /app/work/render/vFINAL/render_report.json \
  --visual-review /app/work/render/vFINAL/visual_review.json \
  --evidence-report /app/output/evidence_report.json \
  --output /app/output/release_report.json
```

Copy only the final validated deck to `/app/output/presentation.pptx`, its actual PDF to `/app/output/presentation.pdf`, final PNGs to `/app/output/slides/`, and final reports/storyboard/manifest/change records to their stated output paths. Generate the final manifest from the copied deck so its hash matches the delivered file. Keep prior versions in `/app/work` unless the case requests them in the output.

### 8. Assemble `result.json` and stop

Return to the original `output_contract` and populate every required field with its required type. Include the real `case_id`; do not replace the contract with a generic schema. Reference existing final artifacts and actual source IDs/hashes. Set status to `success` only when the deck, evidence mapping, notes, export and visual review are complete. Use `partial` when a usable artifact exists but specific checks or inputs remain unresolved; use `failed` when no usable deck results. State uncertainties and failed tools concretely.

Run the final contract check and fix every reported error:

```bash
python "$SKILL_DIR/scripts/evidence_tool.py" validate-result \
  --case /input/case.json --result /app/output/result.json \
  --output-dir /app/output --output /app/output/result_report.json
```

The checker supports direct field maps, field lists and JSON-Schema-style `properties`; it verifies `case_id`, declared types and every path under `artifacts`. If the case uses an unsupported contract construct, inspect it manually and record that limitation rather than weakening the contract.

Before stopping, verify:

- exact page count, required order, audience/language/time constraints and all required narrative roles;
- editable text, real master/layouts, preserved non-target slides and speaker notes;
- every scientific claim and number has accurate support, with limitations retained;
- figures/tables are genuine, legible, correctly captioned and not misleadingly cropped;
- PDF and PNGs exist, page counts match and every page has an actual visual review;
- final PPTX hash matches its manifest; diffs and change reasons identify the delivered version;
- `result.json` parses, has all original contract fields and `case_id`, and contains no fabricated comparison or score.

## Failure handling

| Condition | Required response |
|---|---|
| Source PDF missing or unreadable | Report the exact input problem; use other supplied sources only within scope; do not reconstruct from memory. |
| Scanned PDF or low text yield | Render and OCR relevant pages; visually verify OCR numbers and labels; retain uncertainty where unresolved. |
| Figure is a bitmap without underlying data | Reuse/crop the original; do not infer a dataset or fabricate a redraw. |
| Template/starting deck missing | State the contract violation; use a fallback only if allowed and label it. |
| Too few template placeholders | Choose another existing layout or add a minimally styled editable text box; preserve master/theme and inspect rendering. |
| Explicit font unavailable | Use the case-approved installed alternative if provided; otherwise retain the deck and report likely substitution after rendering. |
| Slide limit exceeded | Tighten prose or move detail to notes; do not drop required evidence or silently exceed the limit. |
| Export/PNG rendering fails | Preserve PPTX and partial result, record command/error, try the documented Office renderer once with a clean profile; do not claim visual success. |
| Evidence validator fails | Correct the source locator, quotation or slide claim; never edit the evidence quote merely to force a pass. |
| Time/run budget nearly exhausted | Save the best honest PPTX, available previews, evidence map, change log and `result.json` with `partial` status and named limitations. |

## Comparison evidence

The organizer's fixed base-Agent/Skill-Agent runs are authoritative. If an independent comparison is explicitly authorized, follow `references/comparison-protocol.md`: identical inputs/model/runtime/budget, native traces, per-case failures and observed efficiency measures only. Never trade scientific or visual quality for a lower retry count.

## Minimal illustrative invocation

`examples/minimal-example.md` contains a synthetic two-slide interface example, not a formal test case or result. It demonstrates the same sequence: inspect inputs, create storyboard and evidence map, build from a real template, validate, render, visually review and assemble the contract-compliant result.
