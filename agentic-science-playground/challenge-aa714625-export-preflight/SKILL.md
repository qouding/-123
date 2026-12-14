---
name: scientific-artwork-export-preflight
description: Export matplotlib make_figure() artwork to specification-compliant TIFF, PDF, or EPS and verify the real saved files. Use for physical dimensions, DPI, color mode, compression, fonts, transparency, vector preservation, line widths, file-size limits, render checks, and truthful preflight.json reporting.
---

# Scientific artwork export and preflight

Produce the actual requested artifact and reports. Do not stop at code, a suggested command, or a visual preview of the source figure.

## 1. Inspect inputs and environment

1. Read the requirements JSON and supplied plotting script completely. Confirm that `make_figure()` returns a matplotlib `Figure`; do not replace the scientific data, analysis, or figure design.
2. Read `references/configuration.md` and map every requirement to an implemented export/preflight option. If a meaningful field or value is unsupported, extend the deterministic implementation or report that limitation in the failed preflight. Never silently drop a requirement and still claim `all_pass=true`.
3. Check the required runtime: Python packages `matplotlib`, `numpy`, `Pillow`, and `pypdf`; executables `gs` and `pdffonts`. Use the environment's documented installation route if something is missing. If a required check cannot run, record it as failed or unsupported rather than inventing a measurement.
4. Preserve the original plotting script. Apply only export-related figure settings: canvas size, verified font selection, required line-width limits, background, transparency, and output format.

## 2. Run the authoritative entry point

Place final artifacts in `/app/output/` (or the case-specified output directory) and run exactly:

```bash
python /skills/weekly-skill/export_artwork.py \
  /path/to/requirements.json \
  /path/to/plot_script.py \
  /app/output
```

The three positional arguments are mandatory: requirements JSON, plotting script, output directory. The script loads `make_figure()`, exports the configured `file_name`, renders the saved artifact, and writes:

- the requested TIFF, PDF, or EPS;
- `/app/output/preflight.json`;
- `/app/output/preflight_preview.png` for visual inspection;
- `/app/output/result.json`.

A zero exit status means all implemented checks passed. Exit status 1 means the artifact exists but at least one preflight check failed. Exit status 2 means export or measurement failed; inspect the generated failure report instead of treating an old or partial file as valid.

## 3. Respect format-specific constraints

### TIFF

- Render at the configured figure size and DPI, then save actual pixels in the required RGB, RGBA, CMYK, or grayscale mode with the required TIFF compression.
- Verify the file signature, reload all pixels, pixel dimensions, DPI tags, physical dimensions, color mode, compression tag, alpha when requested, and file size.
- Do not describe DPI-tag changes or interpolated enlargement as recovering native detail. CMYK conversion is generic device-mode conversion, not an ICC press-profile certification.

### PDF

- Export vector content directly where required. Set PDF Type 42 font output, verify the real page box and page count, inspect embedded fonts with `pdffonts`, and read color, path, image, alpha, and line-width operators from the final PDF.
- Use Ghostscript color conversion only when required and rerun every check on the converted final file. Preserve vectors and embedded fonts; do not accept unexpected rasterization merely because the PDF opens.
- Judge rendering from the actual Ghostscript render. Do not claim compatibility with Acrobat, Illustrator, or another application that was not actually run.

### EPS

- Verify the EPSF signature, real bounding box, Ghostscript rendering, font resources, vector paths, image operators, and line widths.
- EPS has no general alpha transparency model. Reject an unsupported alpha-transparency request rather than claiming it was preserved.
- Vector-only CMYK conversion may translate literal RGB color operators while retaining paths and embedded Type 42 fonts. For raster-containing or otherwise unsupported conversions, use a documented fallback and fail any preservation requirement that is not actually met.

## 4. Inspect the real artifact and report

1. Open `/app/output/preflight_preview.png` with the image-reading tool. Compare it with the source figure for missing text, corrupted symbols, clipping at every edge, layout changes, and unexpected rasterization. The preview is generated from the final TIFF/PDF/EPS, not from a substitute plot.
2. Read `preflight.json`. Every check must contain `required`, `measured`, and a boolean `pass`. Verify that measured values agree with independent spot checks where practical: file name, bytes, page/pixel size, DPI, mode, compression, font embedding, and vector status.
3. Confirm `all_pass` is exactly the logical AND of every check's `pass`. A successful export command alone is insufficient. The script computes this field from the actual check results; never edit it to true to obtain a superficial pass.
4. If a check fails, diagnose the export or the measurement parser separately. Fix the export when the artifact is wrong; fix the parser only when independent evidence proves a false reading. Rerun the full command and repeat final-file inspection.
5. Read `result.json` and confirm it points to the actual final files and reports the same status as `preflight.json`. If the case supplies an additional result schema or `output_contract`, adapt the result fields to that contract without changing measured preflight evidence.

## 5. Required truthfulness and limits

- Base all reported values on the final saved file or its actual render. Do not copy intended settings into `measured` without verification.
- Do not claim unrun external-software compatibility, ICC certification, native detail recovery, or manual visual review that did not occur.
- Keep the generated preview and reports available to the evaluator. Do not submit a different figure, a source preview, or an earlier draft under the configured `file_name`.
- If a requirement is impossible or mutually inconsistent, leave a truthful failed status and identify the exact conflict. Scientific content and requirements take precedence over obtaining an artificial all-green report.
