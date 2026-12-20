---
name: academic-slide-template-evidence
description: Convert research papers or an existing scientific deck into an editable academic presentation that genuinely inherits a supplied PowerPoint template, preserves slide-level evidence, and includes audited PDF/PNG renders. Use for academic PPT template application, deck adaptation, cross-template migration, native table/chart construction, slide restructuring, figure fitting, speaker notes, or presentation rendering checks when source materials and a template or starting deck are provided.
---

# Academic slide template and evidence adaptation

Build only from the **current case inputs**. Preserve scientific claims and qualifiers, audience/time/slide count, real template inheritance, editability, source mapping, and current-artifact hashes. A good-looking deck with unsupported claims, false template ancestry, unresolved objects, or missing actual visual review is not complete.

`examples/` and files containing `example_only=true` are synthetic interface shapes, never case content or successful results. Do not copy their values/attestations, do not invent missing materials, scores, versions, exports or reviews.

## Runtime contract and authoritative references

At evaluation read `/input/case.json`, the original task statement, and actual attachments. Work in `/app/work`; final artifacts and `result.json` belong in `/app/output`. Include `case_id` and every original `output_contract` field with its original path/type/enum.

Read these as the task requires:

- `references/artifact-budget.md`: 900-second global deadline, partial-first and resume.
- `references/build-spec.md`: complete spec, `replace_content`, images, native table/chart, layout limits.
- `references/evidence-spec.md`: per-claim semantic review, figure hashes/PDF pages, native and scanned-source review.
- `references/story-and-fidelity.md`: research roles, conclusion dependencies, speaker beats, actual PDF text/font diagnostics.
- `references/cross-template-migration.md`: starting deck A + target template B and every-source-object decisions.
- `references/render-and-recovery.md`: full/build-only reuse, stale-render handling and operational-message cleanup.
- `references/result-json.md`: all strict success gates.
- `references/run-requirements.example.json`: synthetic field shape only; its zero hash is not executable.

Set `SKILL_DIR=/skills/weekly-skill`, or the actual installed absolute path. Dependencies are Python 3, `python-pptx`, Pillow, LibreOffice and Poppler; record only observed versions/availability.

Plan the request budget explicitly: approximately 4 requests for setup, 24 for source analysis, 14 for the complete specification and evidence, 6 for mechanical execution/repair, 6 for visual review, and 2 for final reporting, leaving 8 of the 64 available for unexpected repair. This is a planning allocation, not an automatically available request counter; never fabricate a `request_count`. Batch related source reads/spec edits and avoid repeatedly examining unchanged pages. If the plan no longer fits, stop added decoration and preserve the last honest partial rather than reducing visual or source review to a formality.

## 1. Establish one deadline and write partial before scientific work

The platform limit is 900 seconds and 64 model requests. Fix one absolute deadline near the beginning and reuse it for prepare, full pipeline and resume; do not restart 780 seconds on each invocation. Reserve at least 120–180 seconds for real image review and final validation.

Create a real `run_requirements.json` from the current case:

- `case_id` and positive `expected_slide_count`;
- `expected_duration_sec` and nonnegative `duration_tolerance_sec` when duration is constrained; then every slide needs positive `duration_sec` and the sum must be in range;
- `require_notes` when required; then every slide needs nonempty notes;
- `target_template.path` and the actual file SHA-256. For new/cross-template work this is target B; for in-place adaptation it is the required starting deck. Cross-template A and the source papers are also inventoried as sources, not substituted for B.

Then initialize:

```bash
python "$SKILL_DIR/scripts/prepare_run.py" \
  --case /input/case.json --input-dir /input \
  --output-dir /app/output --work-dir /app/work \
  --requirements /app/work/run_requirements.json \
  --deadline-epoch "$RUN_DEADLINE_EPOCH"
```

The typed empty strings/arrays/zero/false in an early partial satisfy only schema shape; they are not scientific values or completed artifacts. Never overwrite an existing success with the initializer. Any later incompleteness returns the result to `partial`.

## 2. Inventory and read actual sources, PPTX and source PNGs

Run the text inventory and inspect every relevant presentation:

```bash
python "$SKILL_DIR/scripts/inventory_inputs.py" \
  --input-dir /input --out /app/work/input_inventory.json \
  --text-dir /app/work/source_text
python "$SKILL_DIR/scripts/pptx_inventory.py" \
  --deck /input/actual-template-or-starting-deck.pptx \
  --out /app/work/template_inventory.json
```

Read extracted text with page breaks and consult rendered original PDF pages for scans, equations, tables and garbled text. Record exact PDF page, section, figure/table label, short verbatim support, units, denominators, experimental conditions and limitations. Use only supplied assets or documented source crops; never stretch, fabricate or silently digitize values.

For a starting deck or cross-template migration, also render and open the source deck PNGs before mapping objects. `pptx_inventory.py` supplies structure, not visual understanding. Compare target template layouts/example renders as needed. SmartArt, OLE, groups, equations, animations and embedded content need specific review.

## 3. Freeze the page story and create current-case `deck_spec.json`

For a real academic case, explicitly cover `question`, `method`, `result`, `limitation`, and `conclusion` in `story.coverage`; roles may share pages and need not impose generic section titles or a rigid outline. Bind the conclusion to named results in the result role and give limitations sourced owners. Only actual case metadata with `synthetic_only: true` and a nonempty `synthetic_label` permits the synthetic exception. If the current case description itself shows the task is not a research-paper narrative (for example pure template adaptation), set `story.case_kind: "non_research"` and copy the proving sentence into `story.justification.quote`; the quoted text must occur in `case.json`, every role you still declare is validated in full, and omitted research roles are recorded as a warning. Never use this to skip a paper's results or limitations. Allocate per-slide time, notes and exact slide count. Each substantive page has a defensible takeaway rather than copied paragraphs.

Create `/app/work/deck_spec.json` following `build-spec.md`, with:

- stable unique page `id`, new page `layout`, or `source_slide` for in-place source editing;
- title, concise bullets with local `claim_ids`, optional structured takeaway, notes, duration and uncertainties;
- `story.key_results` and conclusion `uses_results` dependencies that resolve to sourced claims assigned to the result role;
- `notes_beats` when structured narration is required: unique `beat_id`, nonempty text, positive duration, local `claim_ids`/`visual_ids`, and optional `transition_to`; beat durations sum to the slide duration and every beat must compile into actual reopened PPTX notes;
- independent sourced images using real `figures[].path`, `fit=contain` unless an intentional crop is reviewed; assign page-local visual IDs when beats reference them;
- native `tables[]` and `charts[]` when editable business data is available; register each actual chart numeric point and each table data row in `data_points`, with the source-page quote and real Agent review described in `evidence-spec.md`; provide per-object `native_visual_review` separately after checking object structure, units and labels;
- `mapped_existing_text` for retained/rebuilt body/table text not already covered by bullets/takeaway;
- every evidence item's `claim_id`, claim, input-relative source, positive page, actual quote, optional actual source SHA-256, and exact Agent semantic review record.

Once the research question, method framework and result locations are established, create a complete deck specification early. A first draft must still use only already verified source excerpts/objects or explicitly marked unresolved limitations; do not invent placeholder research to fill pages. Run its mechanical pipeline once, reserve later passes for consolidated scientific/story refinement and correction rather than repeatedly rebuilding one object at a time. A complete-looking PPTX with pending claims or unfinished scientific review remains `partial`.

For in-place `replace_content`, remember that it removes unretained page objects; it does **not** semantically migrate old content. Retain only reviewed IDs and map all remaining scientific content. Unspecified source pages retained by default still need review; never prune just to hide errors.

### Per-claim semantic attestation is real work

Only after comparing the claim and quote with original context write:

```json
{
  "status": "reviewed",
  "reviewer": "agent",
  "claim_supported": true
}
```

as `evidence[].semantic_review`. Text matching is not entailment. Keep author interpretation, Agent inference and estimated read-offs distinct. Every evidence item needs this review and at least one local bullet, structured-takeaway or speaker-beat reference; every referenced claim ID must resolve in that page's evidence.

A scanned/no-text PDF quote can use `human_visual_source_review` only after the Agent actually opens and reads the real source page image. The tool does not perform or prove that viewing. Record a specific reason and optional numeric region; unreadable or uncertain text stays partial. Full rules are in `evidence-spec.md`.

## 4. Choose the correct construction path

### New deck from one template

Use `--template`; builder opens that actual file and adds slides from its layouts. Template example slides are excluded by default unless explicitly required.

### In-place adaptation of the supplied starting deck

Use `--starting-deck` and `source_slide`. Source layout/canvas stay in the same package. Specified pages are reordered; all retained original content still needs evidence.

The builder records both `source_deck` and `target_template` with the starting deck's actual path/SHA-256, explicitly identifying the inherited target base. Independent audit still recomputes the required target identity and checks every slide's target layout/placeholders/theme; it does not infer correctness from the builder's claim. Rebuild and repeat this audit after any input change.

### Cross-template starting deck A → target template B

Provide **both** `--starting-deck A` and `--template B`, causing pipeline to call `migrate_deck.py`. This creates new pages on B; it does not copy A's slide XML/master/theme. Each source page in the spec needs `source_review.status=reviewed` and one decision for every actual source shape: `rebuild`, `retain_text`, `preserve_notes`, or `omit`, with target where required and specific omission reason.

Use `figures[].source_shape_id` to export the raw source picture blob losslessly. This does not automatically copy crop/effects or source scientific provenance. Manually rebuild business text/native visuals; unresolved required SmartArt/OLE/formula equivalents mean `partial`. Follow the full dual-input JSON and notes behavior in `cross-template-migration.md`.

## 5. Run the mechanical full pipeline; do not confuse it with final success

For one-template creation:

```bash
python "$SKILL_DIR/scripts/run_pipeline.py" \
  --case /input/case.json --input-dir /input \
  --output-dir /app/output --work-dir /app/work \
  --spec /app/work/deck_spec.json \
  --template /input/actual-template.pptx \
  --requirements /app/work/run_requirements.json \
  --deadline-epoch "$RUN_DEADLINE_EPOCH"
```

For in-place adaptation replace `--template` with `--starting-deck /input/actual-start.pptx`; for cross-template provide both. Keep paths/args stable for resume.

The controller refreshes inventory on every non-full-cache path, then runs build/migrate → audit with template/requirements → evidence verification → story validation → real PDF/PNG rendering → render-fidelity diagnostics → visual-review initialization. A normal full-run finish prints and preserves **`partial`** with next-step instructions. A returned zero at this stage is not final success.

`work/mechanical_cache.json` permits full mechanical reuse only when case, spec, requirements, target/starting deck, every input file, every runtime Python script, all independent reports and current PPTX/PDF/PNG hashes agree. It never skips actual visual review or final validation and does not clear existing observations. Any content/script change invalidates this cache. `--no-reuse` forces a fresh mechanical run for a partial workflow, never a visual-review bypass. Full invocations preserve an already completed success; use distinct output/work directories for a new case version.

After a later-stage failure, `work/build_stage_cache.json` may reuse only an unchanged, hash-validated editable build. Independent template/requirements audit, source and native-data verification, story validation, rendering and fidelity diagnostics all rerun. `build/run_metrics.json` records actual command durations and cache events; `request_count` stays `null` without Harness telemetry, and no baseline-Agent gain is inferred.

If running tools manually instead, use the exact commands in `build-spec.md`/`cross-template-migration.md`, including `verify_story.py`, `render_deck.py` and `render_fidelity.py`, then `review_slides.py` and `check_result.py`. Never claim PDF/PNG or template inheritance without the actual files/reports.

## 6. Actually inspect every current slide PNG

Open `/app/output/rendered/contact_sheet.png` first for whole-deck consistency, then open dense, figure/table-heavy, warning-bearing or otherwise illegible/contact-ambiguous pages at full resolution. Retain a unique, truthful visual judgment for **every** current page; a contact-sheet overview alone does not justify a blanket font/readability claim. If the sheet is insufficient for a page, open its `rendered/slides/slide-*.png` rather than guessing. An already Agent-viewed detailed PNG may support the same observation again only when the current page has the identical PNG SHA-256; record this relationship explicitly and still bind the review to the current PPTX/PDF. Changed pixels require another inspection. `/app/output/review/slide_reviews.json` starts pending. For each actual page fill:

- `status=reviewed`, `reviewer=agent`, real `reviewed_utc`; retain the current PNG path/hash;
- all six booleans: `no_clipping`, `no_unintended_overlap`, `text_legible`, `figures_legible`, `fonts_verified`, `target_appearance_verified`;
- page-specific `observations`, `issues`, and `release_recommendation=release` only after a fully clean reviewed page; otherwise use `partial`.

Any false check or issue requires `release_recommendation=partial`; a clean reviewed page must explicitly use `release`, not leave the initial pending `partial`. Every current audit/render warning requires a matching agent disposition, reason and `visual_confirmation=true` after inspection. `accepted_after_inspection` can resolve a false-positive/benign warning; `residual_limitation` means final partial. Stale hashes or dispositions are rejected.

PDF text extraction misses are inspection cues, not automatic clipping: reading order and table/chart interleaving can split otherwise visible paragraphs. Check the exact object in the PNG. Reconcile requested fonts through `fc-match` and actual PDF fonts through `pdffonts`, inspect glyph and line-wrap effects, and review native chart labels directly because ordinary PDF text coverage does not prove their readability. Native table/chart font-size and cropped-pixel/display-inch DPI diagnostics are warnings to resolve visually, not substitutes for that review. `render_text_color_matches_background` marks text whose rendered colour matches the colour behind it, typically a dark cover title inheriting the master style; set `title_color`/`subtitle_color`, rebuild, and inspect the PNG.

The initialized manifest marks each slide `full_png_required` (visuals or a current warning) or `contact_sheet_permitted_if_legible`; open the former individually and use the contact sheet for the latter only when every text item is legible there. One disposition may cover the same warning code on several slides through `"slides": [...]`; each covered slide still needs its own reviewed record.

The review script validates records and hashes; it does not see images. Pending, incomplete checks, unresolved issues or residual limitations cannot be converted to success by writing generic observations or by an exit code.

## 7. Resume only after review, then enforce every success gate

Once the unchanged deck has complete actual visual review and all original contract fields are finalized, rerun the **same full command plus**:

```bash
  --resume-after-review
```

This validates review then runs `check_result.py`; any final error restores `partial`. It does not update science or fix PPTX content. If spec/PPTX changed, run the full pipeline again and rebuild/render/review the new version.

`success` requires all of the following, not just result paths:

1. Original output contract and case ID pass, actual PPTX exists, recognized artifact paths exist inside output root, no output symlinks/secrets.
2. Build `success`; audit `pass/review` with independent case requirements and target-template checks performed; render `rendered/rendered_with_warnings` with actual PDF and matching PNG count.
3. Build/audit/render/evidence/story/review hashes all target the current PPTX; fidelity additionally binds the current PDF and its report SHA-256.
4. Evidence report is `pass` and accepted: no pending claim or per-native-object/data review; every chart series point is bound to its actual cached PPTX value and source quote, and every table data row agrees with actual cells and its source/review record. Source/page/hash/figure association/body registration must also pass.
5. Story report is `pass` and accepted: real academic cases have all five research roles, conclusion-to-result dependencies, local claim/visual references, beat-duration closure and actual reopened-PPTX notes. This establishes structure, not scientific entailment.
6. Render fidelity has available text coverage and current PPTX/PDF identities. Every audit, extraction, bounds, font or other render warning has a real Agent PNG disposition.
7. Review report is `pass` and accepted: every current PNG truly reviewed, no residual limitation or unacknowledged issue, all warnings dispositioned.
8. Cross-template runs additionally have migration report `success` and builder return code 0, with no unresolved required source objects/equivalents.
9. Final `result_validation.json` has no errors and check_result returns 0. Review any generic warning honestly; if completeness cannot be proven, retain partial.

## 8. Failure and budget recovery

- **Missing material**: name the missing file and affected claim/page; never substitute invented research.
- **Unreadable/scanned PDF**: render and use actual Agent source-image review if readable; otherwise unresolved partial.
- **Missing layout/placeholder**: use a compatible real layout and editable textbox only with logged substitution; wrong target/theme or no usable layout is partial.
- **Text overflow**: remove repetition, move detail to notes, rebalance or split only if allowed; do not shrink below readable limits.
- **Figure/native data problem**: preserve source provenance and log failure; never stretch or invent data. Native editable objects still need evidence and visual review.
- **Story/beat mismatch**: add the actual sourced result/limitation or correct local IDs and timing; do not delete a conclusion dependency merely to pass.
- **SmartArt/OLE/formula**: do not claim automatic equivalence. Resolve explicitly or identify source shape and limitation in partial.
- **Font/export/fidelity failure**: record observed fonts/tools/stderr and unavailable diagnostics, retain editable PPTX/evidence, do not fabricate renders or text-coverage approval.
- **Repeated failure/deadline**: after two failures with one method, stop retrying it. Preserve partial outputs and reports; never sacrifice the review reserve for more decoration.

Before returning, independently confirm current file paths/hashes, all original fields, precise uncertainties/changes and reproduction commands. Initialization placeholders and controller errors are tracked verbatim; only after every other final gate passes may the controller remove those resolved operational messages from current uncertainties. It must preserve Agent-authored scientific limitations and the failure history in `changes`.

The strongest last check is chronological: editable build → independent audit → per-claim evidence acceptance → story/actual-notes validation → current render and fidelity diagnostics → actual Agent image review → final validation. Any unfinished link means `partial`.
