# Preflight report and measurement provenance

`preflight.json` has this general structure:

```json
{
  "file_name": "figure.tiff",
  "all_pass": true,
  "checks": {
    "physical_size": {
      "required": {"width_mm": 85.0, "height_mm": 60.0},
      "measured": {"width_mm": 84.92, "height_mm": 59.94},
      "pass": true
    }
  },
  "artifact_sha256": "sha256-of-the-real-file",
  "measurement_provenance": "All values measured from the saved artifact or its actual render; no external application compatibility is claimed.",
  "preview_file": "preflight_preview.png"
}
```

Every check contains `required`, `measured`, and `pass`; `all_pass` is the logical AND of all checks. Values above are illustrative, not results to copy into a new report.

## Measurement methods

- **Readability and format**: file signature plus complete Pillow, pypdf, or Ghostscript read/render.
- **Physical dimensions**: TIFF pixels and DPI rationals; PDF page MediaBox; EPS BoundingBox/HiResBoundingBox.
- **TIFF properties**: Pillow pixel array, mode, DPI tags, compression tag 259, alpha extrema, and byte count.
- **PDF properties**: pypdf page/content/resources and Poppler `pdffonts`; positive `w` operators are evaluated for visible line-width requirements.
- **EPS properties**: PostScript bounding box, font resources, color/path/image operators, and positive line widths; Ghostscript must render the file.
- **Visual consistency**: actual final-file render compared with the same Matplotlib figure. The report includes normalized MAE, changed-pixel fraction, alpha MAE, foreground-coverage delta, and out-of-canvas text. Preview resampling is only a comparison aid and never replaces the final artifact.
- **Font application in TIFF**: the resolved font file is recorded with fallback disabled and combined with final-render comparison; no claim is made that the raster retains font metadata.

The preview is generated from the final artifact. Inspect it independently for text and edge completeness. Do not state that a person or external application reviewed a file unless that review actually happened.

`result.json` reports `completed` only when `all_pass=true`, otherwise `failed`. It contains the configured file name, preflight and preview paths, artifact list, and the same `all_pass` value. If a case supplies another result contract, map these actual results to that contract rather than replacing the evidence report.
