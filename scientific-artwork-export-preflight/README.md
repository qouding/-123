# Scientific artwork export and preflight Skill

This package exports an existing Matplotlib figure and checks the generated
file rather than the requested configuration. Its only runtime entry point is:

```bash
python export_artwork.py <requirements.json> <figure_script.py> <output_dir>
```

The figure script must define a no-argument `make_figure()` that returns one
`matplotlib.figure.Figure`. The exporter does not alter scientific arrays or
perform analysis.

## Outputs

- `<output_dir>/<file_name>`: TIFF, PDF, or EPS selected by the JSON;
- `<output_dir>/preflight.json`: structured measurements and pass/fail reasons;
- `<output_dir>/result.json`: status, artifact paths, and failed-check names.

Every preflight item in `checks` contains `required`, `measured`, `pass`, and a
`method`. `all_pass` is the conjunction of all performed checks. Export or
verification failures still produce both JSON reports and normally return exit
status 2. The reports do not claim tests in external publishing software.

## Configuration examples

Flat and nested forms are accepted for common fields. Extension names are case
insensitive, and physical units can be `mm`, `cm`, `in`, or `pt`.

```json
{
  "file_name": "figure.tiff",
  "format": "TIFF",
  "width_mm": 85,
  "height_mm": 60,
  "dpi": 600,
  "color_mode": "CMYK",
  "compression": "LZW",
  "font_family": "DejaVu Sans",
  "min_line_width_pt": 0.5,
  "transparent_background": false,
  "max_file_size_mb": 20
}
```

```json
{
  "file": {"name": "figure.pdf", "format": "PDF"},
  "page": {"width_mm": 170, "height_mm": 110},
  "resolution": {"dpi": 300},
  "color": {"mode": "RGB"},
  "font": {"family": "DejaVu Sans"},
  "embed_fonts": true,
  "preserve_vector": true,
  "min_line_width_pt": 0.5,
  "flatten_transparency": true
}
```

Important fields and common aliases:

| Requirement | Accepted fields |
|---|---|
| Output name | `file_name`, `filename`, `output_file`, `output_name` |
| Format | `format`, `file_format`, `output_format`, or filename extension |
| Dimensions | `width_mm` / `height_mm`, `width_cm` / `height_cm`, `width_in` / `height_in`, nested `page`, or `physical_size` plus units |
| Resolution | `dpi`, `resolution_dpi`, `raster_dpi`, nested `resolution.dpi` |
| Color | `color_mode`, `color_space`, nested `color.mode`; RGB, RGBA, CMYK, grayscale |
| TIFF compression | `compression`, `tiff_compression`; none, LZW, Deflate, JPEG, PackBits |
| Font | `font_family`, nested `font.family`, optional `font_path`, `font_size_pt`, `min_font_size_pt`, `embed_fonts`, `allow_font_substitution` |
| Transparency | `transparent_background`, `transparent`, `flatten_transparency` |
| Vector quality | `preserve_vector`, `min_line_width_pt`, `min_source_image_dpi` |
| Size limit | `max_file_size_bytes`, `max_file_size_kb`, `max_file_size_mb`, or `max_file_size` with units |

Set `allow_font_substitution` only when an actual substitute is acceptable. For
PDF/EPS, `dpi` is treated as a raster-source requirement because vector paths
have no intrinsic DPI. `min_source_image_dpi` separately documents and checks
native array detail; resampling is never called detail recovery.

## What is actually measured

- **TIFF:** full Pillow decode, magic bytes, pixel matrix, TIFF resolution tags
  and unit, photometric mode, compression tag 259, file bytes, and alpha pixels.
- **PDF:** page MediaBox, content-stream operators, XObjects, graphics states,
  font descriptors and `FontFile*`, page dimensions, and file bytes. Ghostscript
  must also render the resulting page for visual comparison.
- **EPS:** PostScript header, integer and high-resolution DSC bounding boxes,
  font programs, stroke-width and color operators, and file bytes. Ghostscript
  renders the actual EPS for visual comparison.
- **Layout:** artist bounds are measured before export, and the actual output
  render is compared with that canvas. Major text overlaps, missing-glyph
  warnings, and unresolved fonts cause failure.

Raster comparison intentionally uses a common resolution; this is only a visual
check, not an assertion that interpolation creates native detail. Tolerances
are stored in the report alongside measured errors. TIFF physical-size
comparison permits one indivisible output pixel while independently enforcing
DPI tags.

## Dependencies

Install Python dependencies from `requirements.txt` when the execution
environment permits installation. Ghostscript (`gs`) is an external executable,
not a Python package. It is required for rendering PDF/EPS and for CMYK or
grayscale vector conversion. The runtime does not require Poppler, MuPDF,
ImageMagick, Adobe software, or proprietary fonts unless the input specifically
requests an unavailable font without allowing substitution.

## Reusable self-test

Keep generated images outside the submission package. Run:

```bash
python tests/self_test.py /absolute/path/to/disposable-validation
```

The harness covers TIFF RGB/LZW, CMYK/Deflate, transparent RGBA and grayscale
JPEG; RGB PDF, transparent PDF, CMYK/flattened PDF; RGB and CMYK EPS; and nested
configuration synonyms. Negative controls verify truthful failures for an
impossible byte limit, unavailable font, transparent-background EPS, unresolved
text overlap, and inadequate native raster resolution. It writes
`self_test_summary.json` in the disposable validation directory and returns
nonzero if any observed behavior differs from its expected behavior.

## Boundaries

The exporter handles one figure/page per invocation. It does not perform
scientific data analysis, OCR, bleed generation, ICC proofing, overprint review,
separation preview, or journal-specific application testing. Severe typography
constraints and complex transparency involving image data can require an
explicit human decision. In those cases the intended result is a precise failed
preflight, not a fabricated `all_pass=true`.
