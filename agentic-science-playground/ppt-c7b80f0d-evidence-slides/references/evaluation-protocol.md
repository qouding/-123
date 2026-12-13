# Reusable comparison and self-check protocol

This protocol measures improvement without inventing benchmark results. The platform's frozen cases and whiteboard remain authoritative; local synthetic checks establish only software behavior.

## Fair paired comparison

Run baseline and skill-assisted agents on the same actual input, template/starting deck, audience/time/slide constraints, model, software versions, and request/time budgets. Randomize run order when practical and repeat to expose instability. Do not give the assisted condition a cleaner source layer or more manual editing.

Record per run:

- wall-clock time to first valid deck and to final accepted deck;
- model/tool failures and retries;
- number of slides requiring manual scientific or layout correction;
- final slide count, editable object counts, notes coverage, export success, and missing-font events;
- claim/evidence pairs and their independent verification outcomes.

## Quality measures

Use slide-level binary or ordinal judgments with a short rationale and source locator:

1. **Claim correctness:** value/unit/method/result ownership and qualifier match the source.
2. **Evidence correctness:** cited figure/table/section/page exists and supports the exact claim.
3. **Narrative necessity:** slide advances problem → method → evidence → bounded conclusion rather than section copying.
4. **Completeness:** required task elements and the paper's strongest evidence/limitations are present within the limit.
5. **Template/render compliance:** required master/layout/footer retained; no clipping, overlap, missing glyphs, or unreadable evidence.
6. **Notes utility:** notes add interpretation, transition, or backup evidence without duplicating visible text.

Report the denominator and unresolved judgments. A structural script can count mappings and overflows but cannot certify measures 1–3 or visual quality. Independent review should be blinded to condition when feasible.

## Efficiency measures

Compare median end-to-end time and manual correction count across paired runs, alongside quality. Faster generation with more scientific errors is not an improvement. If only one condition fails to produce a valid deck, record the failure rather than discarding the pair.

## Regression checks

For each code change, rerun the synthetic interface test plus at least one authorized local source/template pair when available. Check:

- template layouts and slide size survive;
- adapt mode retains existing slides;
- all evidence IDs resolve and source images retain aspect ratio;
- notes survive save/reopen;
- PPTX/PDF/PNG counts agree;
- partial status is forced when visual inspection or required files are absent.

Store actual tool versions and reports. Do not convert these checks into claims of scientific quality on unseen official cases.
