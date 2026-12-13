---
name: scientific-artwork-export-preflight
description: Export an existing Matplotlib make_figure() figure to specification-compliant TIFF, PDF, or EPS, then inspect and render the actual output to verify dimensions, DPI, color, compression, vector content, fonts, transparency, strokes, layout, and file size, with truthful preflight.json and result.json reports.
---

# Scientific artwork export and preflight

Use this Skill when the input is a JSON requirements file and a Python script
whose `make_figure()` returns a Matplotlib `Figure`. Do not redesign the science
or regenerate the underlying data.

## Required procedure

1. Read the JSON and identify `file_name`, target format, physical dimensions,
   DPI, color mode, compression, fonts, transparency, vector preservation,
   minimum line width, and file-size constraints. Preserve unknown requirements
   in the input; do not silently ignore a requirement that the script cannot
   represent.
2. Use the bundled exporter directly from this Skill directory:

   ```bash
   python export_artwork.py <requirements.json> <figure_script.py> <output_dir>
   ```

   The script imports the supplied figure module and calls `make_figure()` once.
   If its imports include sibling modules, keep the original directory intact.
3. Do not replace the command with `savefig(..., bbox_inches="tight")` and do
   not crop the saved file. Layout repair occurs before export at a fixed page
   size. TIFF output is rendered at the required pixel matrix and resolution;
   PDF/EPS remain vector unless the original figure itself contains an image.
4. Let the script complete both export and preflight. It writes the configured
   artwork, `<output_dir>/preflight.json`, and `<output_dir>/result.json`. A zero
   exit status means every performed check passed. Exit status 2 means an input,
   export, or verification requirement failed; inspect the reports rather than
   hiding the error.
5. Confirm that `preflight.json` has `all_pass`, that every item in `checks`
   contains `required`, `measured`, and boolean `pass`, and that `result.json`
   has the same `all_pass` value. Confirm that the artwork path is exactly the
   requested `file_name`. The `method` field records how each measurement was
   obtained.
6. If a check fails, correct the input environment or the figure only when that
   change is permitted. Never edit `measured`, `pass`, `all_pass`, or the file's
   resolution tag alone to manufacture compliance. Do not report compatibility
   with Adobe Illustrator, Acrobat, a journal submission system, or another
   external application unless it was actually run.

## Export and verification rules

- Never pad, crop, or resize a PDF/EPS page after export to change the reported
  dimensions. EPS color conversion restores the original DSC page extents.
- Font scaling preserves the source figure's relative typography when the
  physical page shrinks. Explicit `font_size_pt` and `min_font_size_pt` take
  precedence. A requested unavailable font causes failure unless substitution
  is explicitly allowed.
- PDF/EPS font type 42 is used when font embedding is required. Full-page
  raster substitution is a vector-preservation failure, not a valid way to
  satisfy color conversion or transparency flattening.
- Ordinary vector alpha is composited over the configured background before a
  flattening export. EPS cannot supply a transparent background. Requesting
  transparent EPS therefore produces a truthful failed preflight.
- DPI is an intrinsic TIFF property, not an intrinsic property of paths and
  fonts in PDF/EPS. For embedded rasters, report their original array samples
  per final displayed inch. Upscaling a small array does not restore detail.
- Visual checking decodes TIFF pixels and renders PDF/EPS with Ghostscript.
  The output is compared with the pre-export canvas at a common comparison
  resolution. Transparent RGB values are compared after alpha premultiplication.
- Artist bounds must lie within the page, and significant overlaps among titles,
  axis labels, and annotations are reported. A highly constrained figure may be
  unrecoverable without violating its typography; such a case must not pass.

## Dependencies and limitations

Python requires Matplotlib, NumPy, Pillow, and—for PDF object inspection—pypdf.
Ghostscript must be on `PATH` for PDF/EPS rendering and CMYK/grayscale vector
conversion. The exporter supports one figure and one output page per invocation.
It does not perform scientific analysis, OCR, ICC proofing, preseparation,
overprint review, bleed creation, or validation in proprietary applications.
See `README.md` for configuration examples and `tests/self_test.py` for the
repeatable integration checks.
