# Acceptance gates and failure handling

## Gate A — Contract and provenance

- [ ] Actual `/input/case.json` and task instructions were read; required operation, audience, language, time, slide count, template, and edit scope are explicit.
- [ ] Every input has a path, role, size, and SHA-256 hash in `input_manifest.json`.
- [ ] `result.json` retains the actual `case_id` and all original output-contract fields.
- [ ] No scientific content comes from filenames, domain labels, memory, or an example in this Skill.

## Gate B — Scientific and evidence correctness

- [ ] One source-bounded sentence connects research question, method/argument, main evidence and bounded conclusion; every slide has a role in that storyline.
- [ ] Research question, method/argument, main results, and limitations reflect the source rather than a generic paper outline.
- [ ] Each nondecorative slide has a source-linked claim; every figure has its original identifier, caption context, and PDF page.
- [ ] Numeric values, signs, units, sample sizes, uncertainty, and comparison direction match the source. No unannounced rounding.
- [ ] Derived values have inputs, formula, units, and rounding; translated claims retain the original quote.
- [ ] Causal language is used only when the design supports it. Source limitations are not converted into strengths.
- [ ] `evidence_audit.py` passes, and a reader has checked that each matched passage supports the whole claim rather than merely sharing keywords.

## Gate C — Narrative and communication

- [ ] Slide count is exact and the sequence responds to the research question; results are not a mechanical tour of figures.
- [ ] Each slide has one narrative role and a specific, evidence-bounded message; results follow research questions rather than figure order.
- [ ] Each result slide uses either its title or one takeaway to state the answer without duplicating the same conclusion across page elements.
- [ ] Visible content fits the audience and duration; details needed only for oral explanation are in notes.
- [ ] Actual PPTX notes cover page purpose, explanation sequence, concrete figure/table pointers and transition, and are synchronized with visible edits.
- [ ] A theory or review paper uses assumptions/argument/synthesis structures instead of being forced into an experimental-results template.

## Gate D — Template and edit integrity

- [ ] Supplied master/layouts/theme/footer survive; master and layout counts are not reduced.
- [ ] New slides use actual template layouts; local edits preserve unrelated slides and shape formatting.
- [ ] Figures are editable movable objects, not whole-slide rasterizations; aspect ratios and evidence labels are intact.
- [ ] No text or visual covers page numbers, footers, or another content object.
- [ ] Every revision has before/after information and a reason; a known-good prior version can be restored.

## Gate E — Rendered delivery

- [ ] PPTX opens and remains editable; PDF export and one valid PNG per slide exist.
- [ ] PNG page count equals PPTX slide count and PDF page count.
- [ ] Contact sheet and every full-size page were inspected; `visual_qa.json` records actual inspection.
- [ ] Text, equations, fonts, symbols, figures, captions, and footers survive export without clipping or overlap.
- [ ] Structural audit and package audit pass. Warnings have a disposition rather than being silently ignored.
- [ ] `result.json` references existing artifacts and accurately reports remaining uncertainty.

## Failure classification and recovery

| Condition | Required handling | Permitted final status |
|---|---|---|
| Required paper/template/starting deck absent | Record `MISSING_MATERIAL`, name the missing role, produce only supportable partial artifacts | `partial` or `failed` |
| PDF has no page text | Render pages and use supplied OCR; record OCR scope and uncertain labels | `partial` until checked |
| Figure is bitmap or data unavailable | Insert original figure; do not digitize by guessing or fabricate a redraw | May still be `success` with source image |
| Figure/caption cannot be located | Omit unsupported figure, use source-backed text if appropriate, record `MISSING_EVIDENCE` | `partial` if required |
| Quote not found or number absent | Return to the actual page; correct claim/location rather than weakening the audit | Not `success` |
| Template placeholders insufficient | Select another real layout or add a theme-consistent aligned object; preserve master | May be `success` after render |
| Requested local edit conflicts with facts | Preserve source fact, explain conflict in run log/result uncertainty | Depends on required scope |
| Fonts missing or substituted | Use an available template-compatible fallback, record actual substitution, rerender and inspect symbols | May be `success` if output is faithful and disclosed |
| Content exceeds slide count | Re-rank/merge messages or move detail to notes; do not shrink to unreadable text | `partial` if constraints remain unresolved |
| Export fails | Preserve editable PPTX and evidence; record command/error and failed stage | `partial` |
| Renderer unavailable | Do not create fake previews or claim visual QA; preserve structural audit | `partial` |
| One run/tool fails transiently | Diagnose, retry only with a changed condition, retain logs | Determined by recovered artifacts |

## Efficiency and comparison discipline

Use helpers to avoid repeated manual inspection of placeholders, hashes, notes, bounds, and version diffs. Reuse the source index and evidence ledger across revisions; rerender changed slides and any slides affected by reordering. Do not spend the budget on decorative restyling after acceptance gates pass.

The platform supplies the formal base-Agent comparison. Do not fabricate a baseline, improvement percentage, or score. If a local comparison is explicitly requested, use the same source inputs, template, task constraints, model/runtime conditions, and evaluation checklist for both arms; save native logs and report only observed differences.
