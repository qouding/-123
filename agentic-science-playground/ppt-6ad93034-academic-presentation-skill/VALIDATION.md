# Final validation record

## Revision control

The final submission starts from the complete file set of attempt 160735, the highest observed platform score at 74.6667/100. Attempts 160074, 162583 and 173657 scored 66.6667, 71.6667 and 69.6667 respectively. Official rubric sub-scores are unavailable, so these observations are not treated as causal attribution.

This revision preserves the highest-scoring CLI, JSON schemas, evidence model, artifact set and budgeted delivery schedule. It does not import the later mandatory final-hash/provenance chain. Changes are limited to narrative guidance and four concrete failure modes: stale render reuse, JSON-relative input paths, null PDF-report handling and fallback away from an invalid explicit artifact path.

## Real end-to-end test

The reusable test uses synthetic software fixtures only, not organizer cases or scientific answers. It was run on 2026-12-21 with python-pptx 1.0.2, LibreOffice and Poppler:

```bash
PYTHONDONTWRITEBYTECODE=1 python tests/smoke_test.py --skill-dir . --work-dir <temporary-directory>
```

Observed results:

- built and locally edited a two-slide PPTX with real speaker notes;
- resolved template, initial visual and replacement visual paths relative to their JSON files;
- exported a custom-named PDF and two full-size PNG pages;
- repeated rendering in the same work/output directories without retaining an injected stale page PNG;
- produced valid structural, evidence, numeric and version-diff audits;
- rejected an unsupported synthetic scientific number;
- handled a render report whose PDF value was null without crashing the package audit;
- rejected an explicitly missing PPTX instead of auditing another deck.

The final test status was `passed_except_intentional_visual_pending`; the only initial package failure was the deliberately pending visual inspection. Both final 1440×1080 PNG pages were subsequently viewed directly. No clipping, overlap, missing text or image distortion was observed in these synthetic pages. This observation does not automate visual QA for future runs.

## Rubric alignment and evidence limits

The refreshed task assigns 40 points to actual effect, 25 to use gain, 15 to innovation, 10 to reliability and 10 to ecosystem contribution, plus up to 5 GitHub points. Three fixed cases and three repetitions per condition determine the platform comparison. Local synthetic tests establish software behavior only; they do not establish scientific slide quality, base-Agent gains or a predicted score.
