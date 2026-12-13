---
name: scientific-figure-label-correction
description: Correct supplied scientific-figure labels and produce the requested Chinese, English, or bilingual edition while preserving every non-target graphical element and relationship. Use for typo, number, unit, math-symbol, long-label, and bilingual-layout edits with an original figure and authoritative replacement text.
---

# Scientific figure label correction and bilingual layout

Edit the actual figure and deliver the required artifacts. Do not answer with instructions or a rewritten prompt alone.

## 1. Read the case before editing

1. Read `/input/case.json` and the supplied `task.md` in full. Locate the original image, target labels, object/location descriptions, authoritative replacement text or bilingual table, typography requirements, requested language edition, and `output_contract`.
2. Resolve input paths relative to the case file and inspect every source image with the available image-reading tool. If the source or an authoritative replacement is missing, report that specific blocker; never invent text or translate a term yourself.
3. Follow the case's `output_contract` for file names, fields, formats, and audit structure. Write final artifacts under `/app/output/`; use `/app/work/` for drafts. Always create `/app/output/result.json` with the case's exact `case_id`.
4. Produce only the requested language edition and required files. Do not create an extra Chinese, English, or bilingual variant merely for comparison.

## 2. Establish an exact label plan before generation

Create `/app/work/label_plan.json` using the format in `references/label-audit.md`. For each in-scope label record:

- a stable ID and the corresponding object or location;
- the source text, when visible, and the **authoritative target text copied verbatim**;
- the language role (`zh`, `en`, `zh-en`, or `en-zh`) and intended line breaks;
- font, size, color, alignment, and placement requirements;
- which nearby graphics and relationships must remain unchanged.

Copy target strings programmatically from structured input when practical. Do not retype scientific notation from memory, autocomplete wording, correct the provided terminology, or shorten a long label. Preserve Greek letters, accents, capitalization, digits, signs, superscripts, subscripts, spaces, and unit punctuation exactly. Compatibility normalization is forbidden because it can change scientific characters. A line break may change only when the case leaves layout open; it must not delete or reorder any character.

Determine the scope from the case, not from the language of the user prompt. In particular:

- `Chinese`: render every in-scope label in its supplied Chinese form.
- `English`: render every in-scope label in its supplied English form, even when the request is written in Chinese.
- `Bilingual`: render both supplied forms in the specified order and pairing; do not translate missing terms or add a third version.
- Leave non-target text unchanged, including apparent mistakes that the case does not authorize you to fix.

## 3. Choose the least destructive editing route

### Raster source: choose the safest local-edit route

For targets on uniform rectangular label areas, prefer `scripts/raster_label_edit.py` when Pillow and a suitable font are available. Follow `references/raster-editing.md`: edit only explicit flat rectangles, render exact lines with real font metrics, reject overflow, and preserve the source canvas and all pixels outside those rectangles. Never use a flat fill over curves, arrows, textures, gradients, photographs, or other non-target content.

For non-flat backgrounds, uncertain label boundaries, or cases where the deterministic route is unavailable, use the provided image-generation/editing tool (`generate_image` when available) in **edit mode**. Put the original image path in `reference_images`; do not generate from a text-only prompt. Save to the required output path and format. Use `detail: fine` for final edits because label accuracy and preservation of reference details are essential.

Build one complete prompt from `references/prompt-template.md`. Specify the source pixel dimensions and aspect ratio, each target string in explicit quotes, permitted line breaks, exact label locations, font requirements, and the preservation constraints. Ask for a local edit, not a redesign, enhancement, redraw, or style transfer.

### SVG or other editable vector source

Prefer deterministic text-object replacement when the source structure permits it. For uniquely identified SVG `<text>` nodes, use `scripts/svg_replace_text.py` as described in `references/vector-editing.md`. Preserve object IDs, geometry, viewBox, colors, strokes, markers, groups, and non-target nodes. Embed no raster screenshot in place of the vector artwork. Keep the required output format; if raster output is required, render only after the vector edit and verify the rendered result.

### Fallback after a failed model edit

If the model repeatedly corrupts exact text, use `scripts/raster_label_edit.py`, deterministic vector replacement, or a tightly bounded text-layer overlay only where the background and source structure make it safe. Do not paint over data, arrows, markers, textures, or other labels. Do not claim this fallback preserves the figure until the final image has been inspected. If neither route can make a required correction safely, record the unresolved issue truthfully.

## 4. Layout rules

1. Preserve the original visual hierarchy and font requirements. Match the existing typeface, weight, color, and alignment unless the case specifies otherwise. Use fonts with all required Chinese and scientific glyphs; inspect for missing-glyph boxes and accidental fallback.
2. Fit long labels by using available whitespace, reducing only the edited label's font size within the case's allowed range, or breaking at a semantic boundary. Never truncate, abbreviate, hyphenate a technical term, reduce line spacing until glyphs touch, or cover graphical content.
3. For bilingual labels, keep each language intact as a readable unit. Follow the specified language order; use consistent separation and align paired labels with their objects. Do not allow one language to become illegibly smaller than the other.
4. Move a label only as much as needed and keep its association unambiguous. Do not add, delete, or reroute arrows, leaders, axes, connectors, or other relationship-encoding marks unless the case explicitly authorizes it.
5. Keep the original canvas and composition. Do not crop, rotate, recolor, restyle, sharpen, denoise, or beautify unrelated content.

## 5. Inspect and correct the actual output

After every generation or edit, open the resulting image itself with the image-reading tool. A successful tool call is not evidence that the text is correct.

Inspect at native size and zoom into each edited region when possible. Compare against the original and the label plan using `references/quality-gate.md`:

- compare output pixel dimensions and aspect ratio with the source; a prompt requesting the original canvas is not proof that the tool preserved it;
- transcribe each rendered target label character by character, including digits and scientific symbols;
- verify language edition, pairing, order, line breaks, and non-target text;
- check glyph completeness, legibility, overlap, clipping, spacing, and association with the referenced object;
- compare curves, shapes, colors, arrows, markers, axes, legends, and other non-target content against the source.

If correction is needed, edit the **current candidate** in reference mode and enumerate only the remaining defects, quoting the exact replacement strings. Preserve all areas already correct. If non-target graphics drifted, discard the candidate and restart from the original with a tighter single-pass local-edit prompt rather than accumulating drift. Use no more than three model-edit rounds unless the case budget explicitly allows more; reserve time for final verification.

## 6. Label audit and result metadata

1. Record each target's observed text exactly as rendered. Mark `text_pass`, `layout_pass`, and `preservation_pass` only after actually inspecting the image. Run `scripts/audit_labels.py` as a mechanical supplement, or adapt the audit to the case's required structure. The script cannot see the image and therefore cannot replace visual inspection.
2. Save the final image and label audit at the locations and in the formats required by `output_contract`. Ensure paths in metadata point to existing final files, not drafts.
3. Write `/app/output/result.json` last. Include the exact `case_id` and every mandatory field, with no fabricated checks or scores. Do not replace the case contract with a generic schema from this Skill. For a compatible JSON-Schema contract, run `scripts/validate_result.py` with `--check-files` as described in `references/result-contract.md`; if the script reports unsupported constructs, manually check those constructs instead of treating the result as valid.
4. Reopen the final image and parse `result.json` once more. Confirm requested language edition, exact labels, preservation, required artifacts, JSON validity, and paths. If an unresolved defect remains, report it accurately in the contract-supported status/notes field rather than asserting success.
