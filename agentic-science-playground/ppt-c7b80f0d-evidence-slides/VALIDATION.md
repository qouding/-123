# Validation record

## Scope

Tests below are local synthetic software tests performed during development. They are not official cases, scientific benchmarks, baseline comparisons, or claims of a platform score. No formal test paper or whiteboard was available in the downloaded package.

## Environment actually used

- Python 3.12
- `python-pptx` 1.0.2
- PyMuPDF 1.28.2
- LibreOffice 24.2.7.2 (build 420)
- Poppler text/render tools and Fontconfig available in the development environment

Runtime environments may differ; `inspect_inputs.py` records actual versions and font availability per run.

## Version 1.6.0 narrative-quality iteration

Attempt 174334 received a final score of 75.6667 with completed execution and zero Harbor errors, exceeding the previous best by 4.0000 points. This confirms that the image-budget fix removed the scoring blocker; it does not isolate the contribution of each earlier scientific or audit change.

This revision targets the remaining rubric areas of mainline coherence, page-order deliverability and presentation logic. It adds title-only rehearsal, explicit evidence-page logic, notes/time rehearsal, and a `narrative_audit` record. No runtime interface or image-delivery behavior changed. The existing 33-check regression report remains applicable to the unchanged code; no new platform score is available for v1.6.

## Version 1.5.0 evaluator image-budget fix

Evaluation operations staff identified the root cause of attempts 173637 and 173820: 36 retained images across three rounds exceeded the evaluator's 32-image limit. Inconsistent truncation led the Judge to reference removed image indices and eventually report `JudgeUnavailable`. Both attempts completed 9/9 runs and generated PPTX/PDF; no structural deliverable was missing.

The renderer now keeps every per-slide PNG under the work directory for complete visual inspection and copies exactly one contact sheet to final output. The finalizer requires that single PNG and rejects any additional delivered PNG. This preserves actual PDF/PNG previews and scientific/visual review while preventing cross-run image truncation.

The regression suite expanded from 31 to 33 checks and all passed. New checks verify work-only full-page PNGs with one delivered contact sheet and rejection of an extra delivered slide PNG. These tests establish interface compliance with the confirmed image constraint, not scientific quality or a predicted score.

## Version 1.4.0 review-coverage iteration

Attempt 173637 remained `evaluation_error`/`pending_review` with null final and Harbor scores. Its standalone log stated `JudgeUnavailable`; this was not treated as a valid score or a demonstrated Skill defect. A separate structural check found a valid root and frontmatter, 28 locally readable UTF-8 files, and 28 matching bundle `outputs/` files. The sole extensionless file was `LICENSE`; the verifier's reported count of 27 was not used as evidence of a missing file.

The rubric was reviewed again, especially result completeness and page-level verifiability. The finalizer now accepts explicit page-range attestations for visual and scientific reviews and requires exact final-page coverage in evidence mapping, visual inspection and scientific audit. This replaces manual review-status JSON editing and emits actionable downgrade reasons.

The regression suite expanded from 28 to 31 checks and all passed. New tests verify that full explicit reviews permit `complete`, incomplete visual coverage downgrades to `partial`, and incomplete evidence-map coverage downgrades to `partial`. These are synthetic interface tests, not scientific-quality measurements. No valid v1.3/v1.4 platform score is available.

## Version 1.3.0 measured iteration

The task statement and scoring rubric were downloaded again on 2026-12-21. Final platform records show 66.3333 for attempt 160134, 65.3333 for 160732, and 71.6667 for 160892. All three completed with zero Harbor errors and remained partial. The 5.3334-point increase over the initial version supports retaining the focused scientific path; no per-dimension breakdown or case-specific causal attribution is available.

This revision adds paper-type evidence selection, a per-slide release contract, bounded optional-helper debugging, and automatic `efficiency_record` values. The record includes first-deck generation timestamp/time, total runtime, build events, and actual edited slide numbers. It explicitly does not equate edited pages with human correction pages.

The regression suite now contains 28 checks. The first run passed 27 and exposed an incorrect test expectation: edit operations touched slides 1, 2, and 3, while the new assertion expected only slides 1 and 2. The assertion was corrected to the actual operation set; the statistical implementation was not changed. The rerun passed all 28 checks, including three new checks for first-deck timestamps, elapsed-time records, and changed-page reporting. No new platform score is available yet.

## Version 1.2.0 focused-path revision

The Skill was narrowed to claim–evidence alignment and no longer requires all-reference reading or all-tools execution. Comparing the previous submitted `outputs/SKILL.md` with this version, character count decreased from 14,411 to 10,360 (28.1%). The runtime script interfaces were unchanged.

After restoring the declared dependencies in a reset development environment, the full 25-check suite was rerun and every check was `true`. This establishes regression compatibility of the focused instructions with the existing tools; it does not measure hidden-case scientific quality or predict a new platform score.

## Synthetic end-to-end regression

Command:

```bash
python3 scripts/self_test.py --report /tmp/ppt-skill-self-test.json
```

Version 1.1.0 observed 25 checks, all recorded as `true` in the JSON report:

1. early partial `result.json` exists before deck generation;
2. early custom output-contract field is preserved;
3. generated PPTX reopens with two slides;
4. table remains a native PowerPoint table;
5. speaker notes survive save/reopen;
6. synthetic evidence IDs resolve;
7. LibreOffice produces a real PDF;
8. two real per-slide PNGs are produced;
9. unaudited `complete` is downgraded to `partial`;
10. final custom contract field is preserved;
11. contract presentation path is populated;
12. cross-run replacement preserves text formatting and handles all occurrences without recursion;
13. picture replacement preserves geometry and crop;
14. native table-cell edit persists;
15. slide move/delete and notes update persist;
16. master count is unchanged and seven local change records are written;
17. multi-block content uses the template body-placeholder bounds;
18. targeted plus unchanged records cover every final adapted slide;
19. adapted title inherits template size/color without explicit overrides;
20. quote normalization handles line-break hyphenation and dash variants;
21. safe arithmetic derivation is recomputed;
22. initial PDF extraction is text-only;
23. selective rendering produces only the requested evidence page;
24. full quote/number/unit/derivation audit passes on a real synthetic PDF;
25. a deliberately inserted unsupported `3.0 arbitrary-unit` is rejected.

The script explicitly reports that it neither assesses scientific quality nor performs visual inspection. The version 1.1.0 two-slide contact sheet was additionally opened and inspected; its technical report contained no errors or warnings.

## Additional branch tests

A separate synthetic two-page PDF and PPTX fixture were used to exercise:

- actual input inventory and source hashes;
- PDF page text and page-image extraction;
- figure cropping with PDF-point clip provenance;
- new deck generation from a 13.333 × 7.5 inch template;
- one-slide targeted adaptation of a starting deck without wholesale slide deletion;
- template title font size/color inheritance when no explicit override is supplied;
- notes generation and PPTX reopening;
- plain-object and nested JSON-Schema output contracts;
- required-field population and honest partial status.

Assertions for template dimensions, slide counts, adapted title/body/notes, nested `verification.technical_status`, evidence path, and partial status passed.

## Visual inspection and repairs

The synthetic decks were exported and their contact sheets/full-size PNGs were opened. The first render exposed overlap between a template body placeholder and a native table. Automatic placeholder use was therefore restricted to a single text block; multi-block slides now use separate columns. Content-collision checks were extended to include text versus table/picture/chart/media objects.

A subsequent full-size render exposed excessive table row heights and insufficient bullet spacing. Compact row sizing and DrawingML bullet margins were added, followed by another export and image inspection. The final synthetic two-slide render had no reported technical warnings; this observation is limited to that fixture.

## Quote, number/unit, and derivation audit

Using the actual two-page synthetic PDF index:

- an exact extracted quote was found on its cited page;
- a deliberately inserted `2.0 arbitrary-unit` on a slide citing page 1 was rejected as an unsupported visible number and number/unit combination, with errors assigned to slide 1;
- a separate synthetic slide citing the two page-2 values `1.0` and `2.0` recorded `(after - before) / before`, its named inputs, result, units, and rounding; the auditor recomputed the expression and accepted the displayed `100%`;
- the ordinary one-slide source mapping without inserted unsupported values passed with zero errors and zero warnings.

These checks demonstrate traceability and failure interception on controlled fixtures, not scientific validity.

## Negative-path behavior

The finalizer was asked for `complete` while required audits were absent. It returned `partial` and identified the missing visual inspection, scientific audit, and—in the first minimal fixture—missing run record. A later fixture with the run record present reported only the two absent audits. This demonstrates that file existence alone cannot produce a complete status.

## Not established here

- scientific correctness on the three hidden official cases;
- stable relative quality/time gain over the official baseline;
- rendering with every institution-specific template or font;
- human presentation quality or a numeric score.

Those questions require the organizer's paired runs or an equivalent authorized evaluation under `references/evaluation-protocol.md`.
