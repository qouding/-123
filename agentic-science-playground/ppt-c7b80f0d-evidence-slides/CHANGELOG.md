# Changelog

## 1.6.0 — 2026-12-22

- Recorded the final verified score of 75.6667 for attempt 174334, 4.0000 above the previous best; preserved the v1.5 evaluator image-budget fix.
- Added title-only rehearsal so the ordered titles alone reconstruct problem, approach, strongest evidence and bounded conclusion.
- Added the evidence-slide sequence comparison/question → real visual → bounded result → consequence, with first-use terminology definitions.
- Added notes-and-time rehearsal for audience fit, total duration, nonduplicative spoken notes, transitions, forward references and unsupported closing claims.
- Added `narrative_audit` run records for these checks and actual corrections without changing the 33-check software interface suite.

## 1.5.0 — 2026-12-21

- Addressed the confirmed scoring blocker: 36 delivered PNGs exceeded the evaluator's 32-image cross-run limit, causing inconsistent truncation and `JudgeUnavailable`.
- Added `render_check.py --delivery-dir`: all per-slide PNGs remain in the work directory for full visual inspection, while only one contact-sheet PNG is copied to final output.
- Updated finalization to require exactly one `rendered/contact-sheet.png` and reject delivered per-slide or additional PNGs.
- Preserved editable PPTX, real PDF, full-page visual/scientific review coverage, evidence mapping, and efficiency records.
- Expanded the synthetic suite to 33 checks; all passed, including single-contact-sheet delivery and extra-PNG rejection.

## 1.4.0 — 2026-12-21

- Rechecked the standalone submission root, frontmatter, UTF-8 resources and bundle contents; all 28 packaged files matched the local Skill.
- Treated attempt 173637 as unscored `evaluation_error`/`JudgeUnavailable`, not as a scientific-quality score.
- Added explicit `--visual-inspected-pages` and `--scientific-audited-pages` attestations to remove manual review-status JSON editing.
- Required exact final-slide coverage in evidence mapping, visual inspection and scientific audit before `complete`; missing pages now produce actionable `partial` reasons.
- Added expected/mapped final-page fields to the verification record.
- Expanded the synthetic regression suite to 31 checks; all passed, including complete-review acceptance and incomplete visual/evidence coverage rejection.

## 1.3.0 — 2026-12-21

- Preserved the science-first path that improved the official score from 65.3333/66.3333 to 71.6667; no new mandatory tool stages were added.
- Added paper-type evidence hierarchies for experimental, theory/method, and review papers.
- Added a per-slide release contract: supported takeaway title, one primary visual, at most three concise supports, and two-to-four spoken note sentences.
- Added automatic first-deck and total-runtime records, build events, and actual edited-page reporting in `efficiency_record` without relabeling them as human corrections.
- Limited optional-helper debugging to 60 seconds before using an available alternative or an honest partial result.
- Expanded the synthetic regression suite to 28 checks; all passed after correcting the test's expected edited-page set to include the deleted third slide.

## 1.2.0 — 2026-12-14

- Refocused the Skill on one measurable problem: preserving page-level claim–evidence alignment during paper-to-talk restructuring.
- Rewrote the runtime path around contribution reading, a small evidence ledger, claim-led page planning, and one scientific/evidence audit before rendering.
- Removed mandatory all-reference reading and all-tools execution; local editing and specialized references are now case-triggered.
- Retained early partial delivery and required template/editability/render gates while reserving more of the 900-second budget for scientific content.
- Rewrote the submission narrative so synthetic regression results support reliability only, not unmeasured scientific or baseline-comparison gains.
- Reused the existing 25-check software regression suite without changing runtime script interfaces.

## 1.1.0 — 2026-12-14

- Required a contract-valid partial `result.json` within the first 90 seconds and moved the first complete deck target to 360 seconds.
- Added auditable local starting-deck edits for text runs, table cells, pictures, notes, slide moves, and authorized deletions without rebuilding masters.
- Added retained-slide evidence coverage and final-deck missing/duplicate evidence rejection.
- Multi-block layouts now use actual template body-placeholder geometry.
- Added text-first PDF indexing, selective evidence-page rendering, and more robust quote normalization for line-break hyphenation and dash extraction differences.
- Expanded the executable synthetic regression suite to 25 checks; all passed.
- Added explicit Skill registration to the submission packaging checklist.

## 1.0.0 — 2026-12-13

- Added claim-led, evidence-mapped academic slide workflow and agent instructions.
- Added input/template/PDF inventory, page extraction, source-asset cropping, editable PPTX generation, speaker notes, PDF/PNG rendering, and result finalization.
- Added template-new and starting-deck-adapt modes, with template title/body placeholder style inheritance by default.
- Added separate scientific and visual audit gates with automatic partial-status fallback.
- Added page-quote, visible-number/unit, and safely recomputed derivation audits against indexed PDF evidence.
- Added synthetic examples, regression tests, fair comparison protocol, failure playbook, and reusable documentation.
- Fixed multi-block placeholder/table overlap, table row sizing, bullet indentation, and nested JSON-Schema value propagation found by actual tests.
