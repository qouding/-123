# Validation record

## Scope

Validation uses synthetic software fixtures only. It does not include organizer cases, prepared scientific answers, base-Agent comparisons or a predicted platform score. Historical platform scores and their evidence limits are documented separately in `SCORE_ANALYSIS.md`.

## End-to-end smoke test

Command:

```bash
PYTHONDONTWRITEBYTECODE=1 python tests/smoke_test.py --skill-dir . --work-dir <temporary-directory>
```

Observed on 2026-12-21 with python-pptx 1.0.2 and the available LibreOffice/Poppler tools:

- created a real two-page PDF source and extracted its page text and a reviewed figure region;
- built and locally edited a two-slide PPTX with real speaker notes and a replaced source image;
- preserved observable text/image/geometry changes in the version diff;
- exported a custom-named PDF and two full-size PNG pages with an isolated Office profile;
- produced matching deck, evidence and render hashes;
- passed all package checks except the intentionally pending visual inspection;
- rejected an unsupported synthetic page number, a stale visual-review hash, an explicitly missing PPTX path, and empty speaker notes.

The final machine result was `passed_except_intentional_visual_pending`. The two rendered 1440×1080 PNG pages were subsequently viewed directly. No clipping, overlap, missing text or image distortion was observed in these synthetic pages. This manual observation does not turn the reusable test into an automatic visual-QA claim; each real run must inspect its own final pages.

## Additional isolated checks

The hardening changes were also checked for custom filenames, contract field forms, boolean/numeric type distinction, explicit-path fallback rejection, ambiguous deck rejection, stale-output cleanup, work-directory reuse, independent PDF page counts, and external-command timeout/failure reporting. The authoritative end-to-end verification for this submission is the real smoke test above rather than a software stub.

## Package checks

Before submission, verify YAML frontmatter, UTF-8 decoding, the 50-file/500 KB-per-file/2 MB-total limits, absence of symlinks, credentials, bytecode caches and binary documents. Formal scientific quality and base-Agent gains remain for the organizer's fixed cases to establish.
