# Configuration and export behavior

The entry point accepts a JSON object and a Python file containing `make_figure()`. `file_name` is mandatory and must stay inside the output directory. The extension and declared format must agree: `.tif`/`.tiff` → TIFF, `.pdf` → PDF, `.eps` → EPS.

## Accepted requirement forms

Common flat keys are preferred. The loader also checks dictionaries named `export`, `output`, `requirements`, `technical_requirements`, `figure`, and `image`.

| Requirement | Accepted forms and behavior |
|---|---|
| File name | `file_name`, `filename`, `output_file` |
| Format | `format`, `file_format`, `output_format`; inferred from the extension when omitted |
| Physical size | `width_mm`/`height_mm`, corresponding `cm`, `in`, or `pt` pairs; `size_mm`/`size_cm`/`size_in`/`size_pt` two-element arrays; `physical_size`, `page_size`, `figure_size`, `dimensions`, `size`, or `figsize` with unit information; top-level `width`, `height`, `unit` |
| Resolution | `dpi`, `resolution_dpi`, or numeric `resolution`; a resolution dictionary with `dpi` or `x` is also accepted |
| Color | `color_mode`, `colour_mode`, `color_space`, `colour_space`, `mode`; TIFF supports RGB, RGBA, CMYK, and L; PDF/EPS conversion supports RGB, CMYK, and L |
| TIFF compression | `compression`, `tiff_compression`, `compression_method`: `none`, `lzw`, `deflate`, `packbits`, or `jpeg` |
| Font | `font_family`, `font_name`, or `font`; a font dictionary may specify `family`/`name` and `embed` |
| Font embedding | `embed_fonts`, `font_embedding`, `embedded_fonts`, `embed_font`; Type 42 is the PDF/EPS default |
| Transparency | `transparent`, `transparency`, `preserve_transparency`, `alpha`; booleans and common `preserve`/`flatten` strings are recognized |
| Background | `background`, `background_color`, `facecolor`; used consistently for reference and final export |
| Vector preservation | `preserve_vector`, `vector`, `keep_vector`, `vector_graphics`; defaults to true for PDF/EPS |
| Line width | Exact `line_width_pt`/`stroke_width_pt`, or minimum/maximum forms such as `min_line_width_pt` and `max_line_width_pt` |
| File size | `max_file_size_bytes`, `max_file_size_kb`, `max_file_size_mb` and corresponding `file_size_limit_*` forms; nested `file_size` with `bytes`, `kb`, or `mb` |

If physical size is absent, the source figure size is retained. TIFF defaults to 300 DPI, RGB, and LZW unless specified otherwise. Transparent TIFF defaults to RGBA only when no explicit color mode is supplied. Conflicting requests such as explicit RGB plus alpha transparency fail instead of being silently rewritten.

## Export rules

- Canvas size is set in physical units; `bbox_inches="tight"` is not used to change the requested page dimensions.
- A required font is resolved with Matplotlib fallback disabled. Missing fonts cause an execution failure rather than an unnoticed substitution.
- If text lies outside the canvas, one layout adjustment is attempted. Persistent out-of-canvas text causes `visual_consistency` to fail.
- PDF/EPS use Type 42 font output and direct vector export. Required color conversions are followed by full final-file preflight.
- TIFF is rendered at the requested DPI before conversion to the final color mode and compression. No claim is made that interpolation restores native detail.

## Limitations requiring attention

Generic CMYK conversion does not certify an ICC profile or press condition. EPS cannot represent general alpha transparency. Complex nested PDF Form XObjects, unconventional PostScript, or plots with custom rasterized artists may require additional parser support. Raster files do not retain a directly recoverable font-family or vector-line-width resource; their report identifies font application and line-width evidence as export settings plus final-render comparison rather than pretending to recover vector metadata.

When the input uses another meaningful schema, adapt the implementation before execution and add a test. Do not ignore the field merely because the common cases pass.
