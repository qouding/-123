#!/usr/bin/env python3
"""Crop a source-pdf region at high resolution with explicit provenance."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from deck_tools import dump_json, sha256_file


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", required=True)
    parser.add_argument("--page", required=True, type=int, help="1-based PDF page")
    parser.add_argument("--clip", help='PDF-point rectangle "x0,y0,x1,y1"; omit for full page')
    parser.add_argument("--out", required=True)
    parser.add_argument("--label", required=True)
    parser.add_argument("--dpi", type=int, default=220)
    args = parser.parse_args()
    import fitz
    pdf = Path(args.pdf).resolve()
    output = Path(args.out).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    document = fitz.open(pdf)
    if document.needs_pass:
        raise RuntimeError("Encrypted PDF requires an authorized readable input")
    if not 1 <= args.page <= len(document):
        raise ValueError(f"Page {args.page} outside 1..{len(document)}")
    page = document[args.page - 1]
    if args.clip:
        values = [float(value.strip()) for value in args.clip.split(",")]
        if len(values) != 4:
            raise ValueError("clip requires four comma-separated PDF-point coordinates")
        rectangle = fitz.Rect(values)
        if rectangle.is_empty or rectangle.x0 < 0 or rectangle.y0 < 0 or rectangle.x1 > page.rect.width or rectangle.y1 > page.rect.height:
            raise ValueError(f"clip {rectangle} outside page bounds {page.rect}")
    else:
        rectangle = page.rect
    page.get_pixmap(dpi=args.dpi, clip=rectangle, alpha=False).save(output)
    provenance = {
        "asset": str(output),
        "asset_sha256": sha256_file(output),
        "source_pdf": str(pdf),
        "source_sha256": sha256_file(pdf),
        "page": args.page,
        "label": args.label,
        "clip_pdf_points": [rectangle.x0, rectangle.y0, rectangle.x1, rectangle.y1],
        "page_size_pdf_points": [page.rect.width, page.rect.height],
        "dpi": args.dpi,
        "crop_note": "Verify axes, units, legend, panels, and necessary caption context against the rendered source page.",
    }
    dump_json(output.with_suffix(output.suffix + ".json"), provenance)
    document.close()
    print(f"Wrote {output} and {output.with_suffix(output.suffix + '.json')}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ImportError, RuntimeError, ValueError, OSError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise SystemExit(2)
