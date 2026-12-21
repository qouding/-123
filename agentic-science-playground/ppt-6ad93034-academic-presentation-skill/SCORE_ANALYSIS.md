# Submission history and revision analysis

## Scope and evidence limits

Playground attempt history was queried on 2026-12-21. The task statement and scoring rubric were downloaded again as `ppt-6ad93034-current/task.md`; their relevant requirements match the earlier task statement. Attempt totals are final platform observations. The public API exposes no rubric sub-scores, and author-side scoring logs for all three attempts returned HTTP 403. Bundle download endpoints returned 404. Consequently, version-to-score explanations below are source-code-based inferences, not official grader comments or allocated sub-scores.

## Observed submissions

| Attempt | Final score | Outcome | Closest public GitHub version | Confirmed version characteristics |
|---|---:|---|---|---|
| 160074 | 66.6667 | partial | `90e9474d63` / `academic-ppt-skill` | Initial evidence-first workflow; PDF text index, template builder/editor, evidence/render/package audits |
| 160735 | 74.6667 | partial | `674c17c52f` / `academic-ppt-skill` | Adds budgeted early delivery, `pdf_visual.py`, richer local edits, custom PDF names, dynamic package discovery, numeric review dispositions and synthetic smoke tests |
| 162583 | 71.6667 | partial | `f0055cf5ae` / `agentic-science-playground/ppt-6ad93034-academic-presentation-skill` | New three-script architecture; stronger evidence IDs, contract checks and release hashes, but removes several integrated production helpers |

The second submission improved by 8.0000 points over the first. The third was 3.0000 points below the highest submission. These differences do not establish causality because official case outputs and rubric sub-scores are unavailable.

## Rubric comparison

The downloaded rubric assigns 40 points to actual effect, 25 to use gain, 15 to innovation, 10 to reliable experience and 10 to ecosystem contribution, with up to 5 additional points for a valid public GitHub link. The official comparison uses three fixed cases and actual base-Agent/Skill-Agent runs; narrative claims cannot substitute for execution evidence.

### Changes associated with the highest-scoring revision

The 74.6667 version added capabilities directly related to actual completion rather than only adding documentation:

- a complete editable deck is required in `/app/output` by 55% of the execution budget;
- `pdf_visual.py` renders real source pages and records source/page/crop/output provenance;
- local picture replacement/addition, geometry edits, slide operations and alt-text support reduce whole-deck reconstruction;
- custom PDF names and dynamic package discovery align artifacts with the original contract;
- visible-slide numbers are audited against linked evidence pages, with explicit review only for documented non-scientific false positives;
- an end-to-end synthetic smoke test covers create/edit/render/audit behavior.

It is reasonable to infer that these changes reduced incomplete delivery and figure/edit errors. The exact point contribution of each change is unknown.

### Regression risks introduced by the 71.6667 revision

The later architecture added useful strict checks but also introduced costs:

- removed the packaged PDF figure/crop provenance tool;
- replaced the integrated visible-number and derived-value audit with a narrower claim-centric validator;
- removed integrated slide move/delete and some picture operations;
- made finalization depend on a longer chain of auxiliary reports before copying core artifacts into `/app/output`;
- replaced custom-name/dynamic package auditing with a less integrated result validator.

These are concrete code differences. Their contribution to the 3-point decrease remains an inference.

## Revision adopted in this version

This version starts from the complete **74.6667 file set** and selectively ports strict checks from the later revision. It does not mix the two CLI or JSON schemas.

| Area | Revision | Rubric target |
|---|---|---|
| Core delivery | Retain 15%/55%/75% budget gates and first complete deck in `/app/output` | Completion, efficiency |
| Source figures | Retain `pdf_visual.py`, original-figure preference and crop provenance | Correctness, innovation |
| Evidence | Retain visible-number and derived-value checks; add duplicate IDs, slide-link mismatch, visual locator and asset existence/hash checks | Correctness, verifiability |
| Editing | Retain all high-scoring local operations; add relative-path resolution, `expected_old`, required notes and operation evidence IDs | Reliability, edit integrity |
| Rendering | Add final deck hash, per-command timeouts, failure reports, fresh work directories, stale-output removal and independent PDF page count | Reliability, render verification |
| Package audit | Reject invalid explicit paths and ambiguous candidates; strengthen original-contract field/type checks | Completion, contract compliance |
| Version binding | Require deck, evidence, render and visual reports to bind the same final PPTX SHA-256; visual coverage must be exactly `1..N` | Verifiability |
| Tests | Retain the original end-to-end smoke flow and add wrong-hash, wrong-explicit-path and empty-notes negative tests | Reliability, reproducibility |

No new score or quality improvement is claimed before the platform evaluates this version. The public GitHub link remains a directory-level link so reviewers can distinguish this work from other projects in the same repository.
