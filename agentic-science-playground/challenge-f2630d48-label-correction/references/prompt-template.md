# Reference-edit prompt template

Use this as a checklist when constructing one complete edit prompt. Replace every bracketed field with case-specific information; do not leave placeholders in the model request.

```text
Edit the supplied reference image locally. Do not regenerate, redesign, crop, rotate, resize, restyle, clean up, or enhance it. Deliver exactly [SOURCE WIDTH] × [SOURCE HEIGHT] pixels, preserving the original canvas, aspect ratio, all non-target text, and every graphical element and relationship: curves, data positions, shapes, colors, fills, strokes, arrows, leaders, axes, tick marks, markers, legends, icons, and spatial arrangement.

Change only the following labels:
[LABEL 1 — object and precise location]
Render exactly: "[AUTHORITATIVE TARGET TEXT]"
Line layout: "[EXACT LINE 1]" / "[EXACT LINE 2]"
Language and order: [zh / en / zh-en / en-zh]
Typography: [family, size or allowed range, weight, color, alignment]
[Repeat for every target label.]

Requirements:
- Reproduce every quoted character exactly, including capitalization, digits, spaces, Greek letters, minus signs, superscripts, subscripts, degree signs, and unit punctuation.
- Do not add, remove, translate, abbreviate, paraphrase, or autocorrect any wording.
- Keep all non-target text exactly as in the reference.
- Fit the labels in the available label space without overlap, clipping, missing glyphs, or covering data and relationship marks.
- Keep the edited labels associated with the same objects and preserve all non-target pixels or vector geometry as closely as the editing method permits.
- Add no caption, watermark, border, logo, extra label, or additional language version.
```

## Repair prompt after inspection

Use the current candidate as the reference only when its non-target graphics remain faithful. Name every observed defect and its exact correction. Example structure:

```text
Edit this candidate only in [PRECISE REGION]. Replace the currently rendered text "[OBSERVED TEXT]" with exactly "[AUTHORITATIVE TARGET TEXT]". Use these exact lines: "[LINE 1]" / "[LINE 2]". Correct [SPECIFIC OVERLAP/GLYPH/PLACEMENT DEFECT]. Keep every other label and all graphics, colors, dimensions, and relationships unchanged. Do not make any additional edit.
```

If the candidate has changed non-target graphics, use the original image as the reference instead and request the complete authorized label set in one tighter local edit. Do not stack repairs on a drifted candidate.

## Practical generation settings

- Call the image tool in edit mode with `reference_images` containing the selected source image.
- Save directly to the intended draft or final path; use the case-required extension.
- Use `detail: fine` for final edits, Chinese text, dense labels, and detail-preserving modifications.
- Generate one requested edition, not a contact sheet or side-by-side before/after composition.
- Inspect the saved file, not merely the tool's success message.
