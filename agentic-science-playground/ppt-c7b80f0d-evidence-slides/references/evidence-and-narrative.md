# Evidence and narrative method

## 1. Establish the paper's own contribution

Read the title, abstract, final introduction paragraphs, method overview, results with captions and surrounding prose, and discussion/conclusion. Extract four separate layers:

1. **Problem and gap:** what was unresolved and why it matters in the paper's stated scope.
2. **Approach:** what the authors actually did, including essential datasets, systems, controls, and comparators.
3. **Evidence:** which figures/tables support each claimed result, under what conditions, and with what numerical/qualitative outcome.
4. **Boundary:** limitations, assumptions, threats to validity, negative results, and future work stated by the authors.

Write a throughline in the form: “To address [specific gap], the authors [approach]; [strongest evidence] supports [bounded conclusion], subject to [material limitation].” This is an organizing synthesis, not a new scientific claim.

Do not equate the largest figure, first result, or most familiar topic with the main contribution. Use the authors' stated objectives and the evidence that directly answers them. Related work and extensive architecture details belong on slides only when needed to understand that contribution.

## 2. Convert the throughline into claim-led slides

A slide title should normally convey the slide's scientific message, not merely “Results” or “Method.” The `claim` field is the full defensible proposition; a shorter title may express its main point. Each slide must answer why it appears at that position.

Useful evidence-slide sequence:

- state the comparison or question addressed by the experiment;
- show the actual source figure/table with legible axes and conditions;
- state the supported result without enlarging its scope;
- identify the consequence for the paper's main question;
- transition to the next necessary piece of evidence.

Under a tight limit, merge only slides sharing the same claim and evidence logic. Do not merge unrelated experiments into a dense “Results” page. Keep mandatory title/closing slides within the stated count unless explicitly exempted.

## 3. Evidence ledger requirements

Every content slide has one or more structured evidence entries. Use the most precise available locator:

```json
{
  "evidence_id": "E03",
  "source_id": "paper",
  "kind": "figure",
  "page": 7,
  "label": "Fig. 3b",
  "section": "3.2 Ablation",
  "quote": "Exact short source sentence when it supports the claim",
  "supports": "The specific on-slide statement supported",
  "caveat": "Condition or limitation needed for interpretation",
  "asset": "assets/fig3b.png",
  "verification": "verified_against_source"
}
```

`page` is the 1-based PDF page. Add printed page numbers or section labels when useful, but do not confuse them with PDF indices. For tables, include row/column or panel. For formulas, include equation number and page. For prose, include section and a short exact quote. For external supplied material, use its actual filename/source identifier and locator. For a title slide, evidence may point to title/authors/venue; a purely navigational agenda can cite the task plus the source sections represented.

An evidence entry does not validate a claim merely by existing. Check that the cited source supports the exact comparison, direction, population, and conditions. Keep prior-work results attributed to prior work. Never treat a conceptual diagram, graphical abstract, or architecture sketch as numerical evidence.

## 4. Numerical and visual fidelity

- Copy numbers and units together; retain `%` versus percentage points, sign, decimal precision, confidence intervals, and uncertainty where relevant.
- Verify metric direction and comparator before writing “better,” “higher,” or “faster.”
- Preserve dataset/model/condition identity and sample size. Do not generalize one benchmark to all settings.
- Distinguish reported values from values calculated for the presentation. If calculating a difference, record inputs and formula in evidence and label it derived.
- Do not redraw a quantitative chart from estimated pixel positions. Use the original crop or exact source data. If source data are supplied and a native editable chart is created, record the data mapping.
- Keep figure number, panel, caption context, axis labels, scale, legends, and units. Do not mirror, selectively crop, recolor, or annotate in a way that changes interpretation.
- Image-only equations may remain images; mark editability limits rather than inventing a transcription.

## 5. Visible citation and evidence map

Use compact visible labels such as `Source: paper, p. 7, Fig. 3b` on content slides. The complete ledger remains in `evidence_map.json`. A footer source label is not a substitute for full evidence mapping. If several claims on a slide have different sources, place labels near their corresponding content or use distinguishable evidence IDs.

Title/authorship, agenda, and closing-summary slides also need mapping. If a conclusion synthesizes several results, cite all necessary evidence entries and avoid introducing a new unsupported claim on the closing slide.

## 6. Speaker notes and transitions

Notes should help a presenter deliver the slide, not provide a second copy of it. Include, as appropriate:

- a one-sentence spoken opening or interpretation;
- what to direct the audience to look at in the figure;
- conditions, comparator, or limitation not prominent on the slide;
- the logical transition to the next slide;
- one backup detail and its source locator for likely questions.

Keep notes proportional to the time allocation. Do not read every bullet, add unsupported claims, or hide essential qualifications only in notes. The `transition` field records how this slide leads to the next; the final slide may state the closing takeaway or Q&A invitation required by the task.

## 7. Narrative rehearsal

Perform three concrete reviews on the final spec and actual deck:

1. **Title-only:** the ordered titles alone must reconstruct the paper's problem, approach, strongest evidence and bounded conclusion. Revise generic, duplicated or section-copying titles before changing visual styling.
2. **Evidence logic:** every evidence page must make the comparison/question, real visual, supported result and consequence mutually consistent. Define abbreviations and symbols at first use; do not require information from a later slide.
3. **Notes and time:** spoken notes add interpretation, attention guidance, qualifiers and transitions rather than repeating visible text. Sum page durations against the required talk time. The conclusion synthesizes presented evidence and introduces no new result.

Record these checks and actual corrections in `run_record.json` → `narrative_audit`. A narrative pass does not replace source verification; a source-matching slide can still be unnecessary, badly ordered or impossible to deliver within the allotted time.

## 8. Final scientific audit

Audit each slide independently against the source and then audit the whole sequence:

- Does the deck's main claim match the authors' actual contribution?
- Is every principal claim supported by the attached source rather than general plausibility?
- Are figure/table/panel references real and correctly assigned?
- Are numerical strings and units identical to the evidence, or transparently derived?
- Are controls, conditions, negative findings, and limitations retained where consequential?
- Does the conclusion stay within the demonstrated systems, datasets, and methods?
- Can a reviewer start from any slide and find the exact supporting location without asking the author?

Record unresolved ambiguity in `uncertainties`; do not silently resolve it with domain intuition.
