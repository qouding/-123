# Failure playbook

Record the failed operation, attempted fallback, consequence, and remaining uncertainty in `run_record.json`. Never silently replace source facts or claim success after a fallback did not run.

## JudgeUnavailable after many rendered images

The evaluator truncates cross-run image sets beyond 32. Keep all per-slide PNGs under `/app/work/rendered` for inspection and deliver exactly one `/app/output/rendered/contact-sheet.png` per run. Do not treat this failure as a missing Skill file or reduce scientific/visual review coverage.

## PDF encrypted, damaged, or has no text layer

1. Run `pdfinfo`/`pdftotext` and record the actual error.
2. If permitted and readable, render pages and use the supplied OCR tool; retain PDF page indices.
3. Check visual pages for figures and image-only equations even when text extraction succeeds.
4. Mark OCR-derived quotations/numbers for visual verification. If essential evidence remains unreadable, omit the claim and return partial status.

## Figure/table cannot be isolated

Use the entire figure or full relevant PDF page at sufficient resolution. Preserve caption and labels. Record why an exact crop was not possible. Do not invent a figure from a caption or use an unrelated image. If a table is too dense, show only exact relevant rows/columns as an editable table and cite the full source table; label the selection explicitly.

## Equation is an image

Keep a high-resolution crop with source/page/equation number and alt text. Do not pretend it is editable LaTeX. Transcribe only when every symbol can be visually verified; otherwise record the editability limitation.

## Template has too few or unsuitable placeholders

Inventory layouts and select the closest actual layout. Use its theme and dimensions, then add aligned editable shapes within safe content bounds. Do not delete the master, footer, logos, or required placeholder content. If no layout supports the required content, use the least invasive extension and record the adaptation.

## Starting deck must be adapted

Use `--mode adapt`; never clear the whole deck. Read the existing slide inventory and task to identify targets. Preserve required slides and notes, use `edit_deck.py` for local text/table/image/notes/move/delete operations, and append/build only genuinely new or rebuilt pages. Keep `edit_operations.json`, map every retained final slide in `unchanged_slide_evidence`, and remap final slide numbers after moves/deletions. The builder itself never deletes existing slides in adapt mode.

## Fonts are missing

Discover fonts before rendering. Prefer a template-approved installed font. Do not download unlicensed fonts. If substitution is unavoidable, record requested and actual fonts, rerender all slides, and inspect glyphs/wrapping. Missing CJK or mathematical glyphs require explicit review.

## Slide limit is exceeded

Remove secondary related work, repeated background, implementation trivia, and redundant result slides before removing primary evidence or limitations. Merge only slides with a shared claim. Do not reduce font size indiscriminately or hide slides to appear compliant. If mandatory content cannot fit, return partial status with the exact conflict.

## Overflow or collisions persist

Shorten visible prose while retaining the supported claim; move detail to notes; enlarge the content region within template constraints; split only if the limit permits. For large tables, select source-supported rows/columns or create a continuation slide if allowed. Rerender after each repair. Never suppress the QA warning without viewing the result.

## LibreOffice export fails

Capture the error, verify the PPTX opens with `python-pptx`, and try the documented available Office renderer once with an isolated user profile. If export still fails, retain PPTX and any source-page assets, set partial status, and state that PDF/visual verification is unavailable. Do not create placeholder PNGs and call them slide renders.

## Output contract is unfamiliar

Preserve all original fields recursively and populate them with actual artifact paths/status as required by their existing structure. Add standard fields without deleting unknown ones. If a required field cannot be meaningfully populated, use an explicit null/empty value plus uncertainty rather than fabricated content.

## Time is nearly exhausted

Save the current PPTX, spec, evidence map, run record, and a partial `result.json`. Prioritize a real render and scientific check of the strongest claims over optional visual effects. List uninspected slides and unverified claims specifically.
