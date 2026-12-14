# Changelog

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
