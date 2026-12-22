# Quality gates and audit records

Pass gates in this order: contract, science, evidence, delivery, rendering. A visually polished deck does not compensate for a failed earlier gate.

## Gate A — Task and template

- Slide count, language, audience, duration, mandatory sections, and requested edit/adapt behavior match the actual task.
- The required template/starting deck is the base of the output. Slide dimensions, master/layout names, theme, and required footer objects are retained.
- Existing required content is not deleted in adapt mode. New content follows the template's visual hierarchy rather than overriding it arbitrarily.
- Output paths and every original `output_contract` field are present. A contract-valid partial `result.json` is created before source interpretation and replaced as artifacts become real.

## Gate B — Scientific correctness

For each slide, compare title, claim, visible text, and notes with the cited passage/figure/table. Check:

- result ownership (this paper versus cited work);
- evidence type (experiment, observation, simulation, schematic, proposal);
- figure/table/panel and dataset/condition identity;
- numerical value, sign, precision, unit, denominator, uncertainty, and comparator;
- causal versus associational language and qualitative versus quantitative support;
- limitations and negative findings that materially change interpretation.

Record corrections in `change_records`. Do not change the source's scientific meaning to make a shorter title. Then rehearse the whole deck: ordered titles must reconstruct the contribution, page durations must fit the talk, terminology must be defined before use, notes must add delivery value, and the conclusion must not introduce a new result. Record this as `narrative_audit` in `run_record.json`.

## Gate C — Evidence and notes

- Every final PPTX slide has a nonempty evidence list, including title, agenda, conclusion, and retained starting-deck slides. Missing or duplicate final slide numbers are audit failures.
- Every non-navigational scientific statement maps to a precise page plus figure/table/section/equation or quote.
- Evidence IDs are unique and all references resolve. Source IDs resolve to actual supplied files.
- Visible source labels agree with the mapping.
- Notes are nonempty, do not duplicate all visible text, and contain interpretation/transition or backup evidence.
- Uncertainties are explicit and localized.
- `evidence_audit.py` finds supplied quotes on their cited pages and reconciles visible numbers/units with those pages or a validated derivation. Any failure is corrected or recorded; matching alone does not establish scientific validity.

## Gate D — Editable deliverables

Open the PPTX package and confirm:

- the file is a valid ZIP/PPTX and can be reopened by `python-pptx`;
- slide count and slide order match the spec;
- body text and tables are real editable objects, not full-slide screenshots;
- speaker notes exist and correspond to the correct slides;
- images have valid relationships and reasonable aspect ratios;
- no embedded credentials, local absolute paths, or unrelated source material were introduced.

Raster source figures and image-only equations are acceptable when their provenance and editability limits are recorded.

## Gate E — Rendering and visual inspection

`render_check.py` performs technical checks and, when LibreOffice and Poppler are available, exports PDF and PNGs. It does **not** certify scientific correctness or aesthetic quality.

Open `/app/work/rendered/contact-sheet.png` and all full-size per-slide pages in that work directory. Deliver only one contact-sheet PNG under `/app/output/rendered`; do not deliver per-slide PNGs because the evaluator truncates cross-run image sets beyond 32. Inspect:

1. text clipping, overflow, unexpected wrapping, tiny fonts, and placeholder residue;
2. object overlap, off-slide objects, distorted images, and unreadable tables;
3. figure axes, legends, units, panel labels, and citation labels at presentation scale;
4. missing-glyph boxes, font substitution, formula rendering, and special characters;
5. consistent title/body/footer hierarchy and intact template elements;
6. blank or duplicated slides and correspondence between PDF/PNG and PPTX page count.

Recommended minimums when the template does not dictate otherwise: body text 18 pt, captions/source labels 10–12 pt, and titles 24 pt. These are review triggers, not permission to override a required template. Never solve overflow by silently shrinking all text below legibility; shorten content, split a slide if allowed, or enlarge/rearrange the content area.

After repairs, rerender and inspect again. Only after actual image viewing, record the complete inspected range with `finalize_result.py --visual-inspected-pages`; use `--scientific-audited-pages` for the source comparison. Both ranges must exactly match all final slides. Do not manually assert an unperformed review. Record renderer version and any font substitutions honestly.

## Result status

- `complete`: required deck, evidence, source/export/previews, and inspection are all present; unresolved uncertainties do not invalidate required claims.
- `partial`: usable artifacts exist but a required extraction, template, citation, export, or visual check is incomplete.
- `failed`: no usable presentation/evidence deliverable could be produced.

Do not report a numeric quality score. Platform comparisons and scores belong to the evaluator.
