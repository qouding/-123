---
name: evidence-paper-to-slides
description: Turn an actual research paper into a concise academic presentation while preserving claim-to-figure/table/source alignment. Use for paper-to-PPT, journal club, research update, thesis or conference slides, especially with a required template, starting deck, audience, time, slide limit, evidence map, speaker notes, or rendered verification. Prevents section-copying, wrong figure references, unsupported numbers and overclaimed conclusions; adapts existing decks locally without inventing scientific content.
---

# Claim–evidence aligned academic slides

Solve one problem: **restructure the paper into a talk without breaking the link between each slide claim and its actual evidence**. Template fidelity, editable objects, notes, rendering and structured outputs are acceptance gates, not reasons to expand the workflow.

## Source authority and scope

- Read `/input/case.json`, `/input/task.md` and the actual referenced files. The paper and task—not filenames, domain labels or prior knowledge—determine the science.
- Follow the required audience, language, duration, exact/maximum slide count, template and starting-deck instructions. Every slide counts unless explicitly exempted.
- Distinguish the authors' results from prior work, experimental evidence from schematics, association from causation, and reported values from presentation-derived calculations.
- Preserve numerical strings, units, sign, uncertainty, sample size, dataset/system, comparator and consequential qualifiers. If a claim cannot be verified, omit it or record a specific uncertainty.
- Work under `/app/work`; deliver under `/app/output`. Save honest partial artifacts early. Never fabricate missing tools, sources, renders, comparisons or scores.

## Minimal procedure

Resolve `SKILL_DIR` relative to this file (normally `/skills/weekly-skill`). Scripts are available but **use only those needed by the case**. Do not read every reference or run every script by default.

### 1. Freeze the contract and create a fallback result

Run:

```bash
python3 "$SKILL_DIR/scripts/inspect_inputs.py" --input /input --work /app/work --output /app/output
python3 "$SKILL_DIR/scripts/finalize_result.py" --case /input/case.json --output-dir /app/output --status partial \
  --uncertainty "Run initialized; presentation and verification are pending"
```

Read the actual task, template/starting-deck inventory and original `output_contract`. Record constraints and tool/font availability in `run_record.json`. This partial `result.json` must exist within 90 seconds.

### 2. Extract the contribution and a small evidence ledger

Index each relevant PDF without rendering every page:

```bash
python3 "$SKILL_DIR/scripts/extract_pdf.py" --pdf SOURCE.pdf --source-id SOURCE_ID \
  --out /app/work/sources/SOURCE_ID --no-render
```

Read the abstract, final introduction paragraphs, method overview, results with captions and surrounding prose, and discussion/limitations. Adjust the evidence hierarchy to the paper type: experiments require controls, comparators and conditions; theory/method papers require assumptions, definitions, derivation or evaluation validity; reviews require the included evidence base and the authors' synthesis, not presentation of one reviewed result as the review authors' experiment. Write one throughline:

**specific gap → actual approach → strongest evidence → bounded conclusion**

Create a compact ledger of only the evidence needed for the talk. Each entry contains:

```json
{
  "evidence_id": "E03",
  "source_id": "paper",
  "page": 7,
  "kind": "figure",
  "label": "Fig. 3b",
  "section": "3.2 Main result",
  "quote": "Short exact supporting prose when available",
  "supports": "Exact proposed slide statement",
  "caveat": "Condition, comparator or limitation",
  "verification": "verified_against_source"
}
```

For every candidate result, verify the figure/table identity, panel or row/column, conditions, comparator, metric direction and result ownership. A number appearing on the same page is not sufficient context. Keep negative results and limitations that qualify the main conclusion.

Render only relevant evidence pages when visual inspection is needed:

```bash
python3 "$SKILL_DIR/scripts/extract_pdf.py" --pdf SOURCE.pdf --source-id SOURCE_ID \
  --out /app/work/sources/SOURCE_ID --render-pages 5,7
```

If a source figure is needed, crop it with `extract_assets.py`; preserve axes, units, legends, panel labels and necessary caption context. Record PDF/page/clip provenance. Do not substitute a decorative image or redraw estimated values.

### 3. Write the page-level argument before formatting

Allocate slides by the throughline, not by section order. Normally include context/question, only the method needed to interpret results, the strongest two-to-five evidence slides, material limitations, and a bounded conclusion. Adapt to the actual task rather than forcing this pattern.

For each final slide, record:

- `title`: short claim-led wording;
- `claim`: one complete, evidence-bounded proposition;
- `evidence`: the ledger entries that directly support it;
- `blocks`: concise visible text plus the real figure/table where useful;
- `notes`: what to emphasize, a condition/backup detail, and a transition—not a copy of visible text;
- `duration_sec` and `narrative_role`: enough to check time and necessity;
- `gold_standard`: what a reviewer must find and which overclaim must not appear.

Apply a per-slide release contract before formatting: the title alone gives the supported takeaway; one primary figure/table anchors each evidence slide; retain at most three short supporting statements unless the task requires more; remove detail that does not change interpretation. Structure each evidence slide as **comparison/question → real visual → bounded result → consequence for the main question**. Define abbreviations and essential symbols at first use. Notes contain two to four spoken sentences directing attention, qualifying the claim and making the transition. A generic “Results” title, dense paragraph or list of unrelated experiments fails this check.

Perform a **title-only rehearsal** before formatting: read only the final slide titles in order and verify that they reconstruct the throughline for the intended audience. If they read like paper sections, duplicate one another, require a later definition, or omit the main contribution/limitation, revise the page sequence before styling. Sum `duration_sec` and ensure it fits the required talk time; remove secondary detail rather than compressing every page.

Use the supplied `deck_spec.json` schema in `references/deck-spec.md` when using `build_deck.py`. A short spec with correct claims is preferable to an elaborate one. Title, agenda, conclusion and retained starting-deck slides also need final evidence records; purely navigational wording may cite the task/source sections it represents.

### 4. Build the smallest compliant editable deck

For a new template-based deck:

```bash
python3 "$SKILL_DIR/scripts/build_deck.py" --spec /app/work/deck_spec.json \
  --template TEMPLATE.pptx --mode new --output /app/output/presentation.pptx
```

For an existing deck, make the smallest justified local edits. `edit_deck.py` supports targeted text/table/image/notes edits and task-authorized move/delete; read `references/edit-operations.md` only for this case:

```bash
python3 "$SKILL_DIR/scripts/edit_deck.py" --input START.pptx --operations /app/work/edits.json \
  --out /app/work/edited.pptx --report /app/output/edit_operations.json
```

Use `build_deck.py --starting-deck /app/work/edited.pptx --mode adapt` only for pages that genuinely need rebuilding or appending. Preserve masters, layouts, required footers and unrelated objects. Never flatten a slide into an image. If a script does not support a required template feature, make a documented targeted `python-pptx` edit instead of forcing the generic layout. Do not spend more than 60 seconds debugging an optional helper: use an available documented alternative or preserve a specific partial result.

Save the first complete editable deck, final-slide evidence map, spec and run record by approximately 360 seconds. Refrain from optional decoration thereafter.

Perform a notes-and-time rehearsal on the actual deck: each note must add spoken interpretation, direct attention to the visual, state a necessary qualifier and lead to the next slide without merely reading visible text. Check total speaking time, audience-appropriate terminology and absence of unexplained forward references. The closing slide may synthesize only evidence already presented; it must not introduce a new result. Record `narrative_audit` in `run_record.json` with title-sequence, duration, audience/transition checks and actual corrections.

### 5. Audit science and evidence once, then repair real errors

Compare every slide title, visible statement, table value and notes with its cited source. Check claim scope, figure/panel identity, number/unit, comparator, conditions, result ownership and limitations. Ensure visible source labels and `evidence_map.json` cover every final slide at its final position.

For text-indexed sources, run one mechanical audit:

```bash
python3 "$SKILL_DIR/scripts/evidence_audit.py" --evidence /app/output/evidence_map.json \
  --index paper=/app/work/sources/paper/source_index.json \
  --deck /app/output/presentation.pptx --out /app/output/evidence_audit.json
```

Correct actual mismatches. If PDF extraction/OCR makes a mechanical match unreliable, inspect the rendered source and record that limitation rather than weakening scientific verification. Matching establishes traceability, not scientific validity.

### 6. Render, inspect all pages, and stop after actionable repairs

```bash
python3 "$SKILL_DIR/scripts/render_check.py" --pptx /app/output/presentation.pptx \
  --spec /app/work/deck_spec.json --out /app/work/rendered \
  --delivery-dir /app/output/rendered --report /app/output/render_report.json
```

Open `/app/work/rendered/contact-sheet.png` and every full-size page in that work directory. Check clipping, overlap, tiny text, missing glyphs, distorted/cropped evidence, template objects, slide count and notes. Repair scientific errors first, then clipping/overlap; rerender affected pages. Keep all per-slide PNGs in `/app/work`; deliver only the single contact-sheet PNG to avoid the evaluator's 32-image cross-run limit. Do not invent repairs when no issue exists or spend the remaining budget on optional styling.

Record actual corrections and unresolved issues in the run record. Do not mark a review as passed until you have actually compared every slide with its sources and viewed every final render. The finalization flags below record these two attestations without hand-editing status JSON.

### 7. Finalize honestly

Keep `presentation.pptx`, `presentation.pdf`, exactly one `rendered/contact-sheet.png`, `deck_spec.json`, `evidence_map.json`, applicable edit/asset records, `render_report.json`, `run_record.json` and `result.json`. Full per-slide PNGs remain under `/app/work/rendered` for inspection and are not final-output artifacts. Copy the final spec to `/app/output/deck_spec.json`, merge actual edit records, and run:

After both reviews genuinely cover all final slides, replace `12` below with the actual final slide count and run:

```bash
python3 "$SKILL_DIR/scripts/finalize_result.py" --case /input/case.json \
  --output-dir /app/output --status complete \
  --visual-inspected-pages 1-12 --scientific-audited-pages 1-12 \
  --review-note "Compared all slides with sources and viewed all final renders"
```

The flags are explicit attestations, not automatic proof of quality. The finalizer preserves original contract fields and requires exact final-page coverage in the evidence map, visual inspection and scientific audit, plus exactly one delivered contact-sheet PNG and no per-slide output PNGs; missing artifacts, failed audits or incomplete coverage produce `partial`. It also records `efficiency_record`: first-deck time, total runtime, build events and actual edited page numbers from run records; these measured values support efficiency review but are not labeled human corrections. When necessary, use `--status partial --uncertainty "specific unresolved limitation"`. Read the final JSON and confirm that paths, status, sources, uncertainties, changes and timing describe this run.

## Time and stop rules

- 0–90 s: contract, inputs, initial partial result.
- 90–210 s: actual contribution and evidence ledger.
- 210–360 s: slide argument and first complete editable deck.
- 360–510 s: source figures and essential corrections only.
- 510–720 s: evidence/scientific audit and rendering.
- 720–870 s: targeted repairs and final result; reserve the final 30 s for file checks.

Stop when the actual contribution is clear, every final slide is traceable, required objects remain editable, all pages have been viewed, and the result is honest. If time is short, omit secondary detail and report unfinished checks rather than adding unsupported content.

## Reference routing

- Scientific ambiguity: `references/evidence-and-narrative.md`.
- Builder fields: `references/deck-spec.md`.
- Starting-deck operations: `references/edit-operations.md`.
- A specific failure: `references/failure-playbook.md`.
- Final acceptance: `references/quality-gates.md`.

The synthetic examples demonstrate interfaces only; they are not formal cases, scientific results or evidence of benchmark improvement.
