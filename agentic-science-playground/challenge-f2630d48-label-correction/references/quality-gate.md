# Final quality gate

Apply this checklist to the actual final image and the original source. Record failures rather than silently accepting them.

## A. Text and symbols

- [ ] Every target label is present once and matches its authoritative string character for character.
- [ ] Digits, decimal separators, signs, capitalization, spaces, and punctuation are correct.
- [ ] Greek letters, mathematical operators, superscripts, subscripts, degree signs, and unit symbols are not substituted or flattened.
- [ ] No unauthorized spelling correction, abbreviation, translation, or omitted qualifier was introduced.
- [ ] Every non-target label remains unchanged.

## B. Language edition

- [ ] Chinese-only, English-only, or bilingual output matches the case exactly.
- [ ] Bilingual labels use the supplied pairs and specified order, without extra translations.
- [ ] The request language did not override the case's required figure language.
- [ ] No unrequested second image or language version was delivered.

## C. Layout and readability

- [ ] All glyphs render; there are no tofu boxes, clipped strokes, corrupted characters, or unintended fallback fonts.
- [ ] Labels are legible at the delivered image size and retain the original hierarchy and required typography.
- [ ] Lines break only at authorized or semantically safe positions; no characters changed as a result of wrapping.
- [ ] No target or non-target text overlaps, touches, or obscures other text or key graphics.
- [ ] Label placement preserves an unambiguous association with the referenced object.

## D. Graphical preservation

- [ ] Canvas, aspect ratio, view, and composition are unchanged unless the contract says otherwise; actual output pixel dimensions were measured.
- [ ] For deterministic raster edits, the saved-file changed-pixel mask is confined to the authorized label rectangles, and those rectangles contain no unauthorized graphics.
- [ ] Curves, data geometry, axes, ticks, icons, shapes, and markers retain their original positions and forms.
- [ ] Colors, fills, strokes, line widths, and visual style are unchanged outside the authorized text edit.
- [ ] Arrows, leaders, connectors, and other relationships remain present and unchanged.
- [ ] No watermark, border, extra caption, new decoration, or global image-processing artifact was introduced.

## E. Artifacts and metadata

- [ ] The final image exists in the required location and format and can be reopened.
- [ ] The label audit reflects observed final-image content, not intended prompt content.
- [ ] `result.json` parses as UTF-8 JSON, has the exact `case_id`, and satisfies every field in the case `output_contract`.
- [ ] All metadata paths resolve to final artifacts, and status/limitations statements are truthful.
- [ ] No draft is substituted for the final image and no credentials are included.

A label plan, model prompt, or successful generation response is not a substitute for any visual check above.
