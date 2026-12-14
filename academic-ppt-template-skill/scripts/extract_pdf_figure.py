#!/usr/bin/env python3
"""Crop a real PDF page region without stretching and record exact provenance.

Coordinates describe the visible rectangle to retain, with a top-left origin.
Use points (1/72 inch) or fractions of page width/height. The crop extracts a
source region; it never synthesizes or modifies chart values.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from PIL import Image


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def run(command: list[str], timeout: int = 120) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=timeout, check=False)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", type=Path, required=True)
    parser.add_argument("--page", type=int, required=True)
    parser.add_argument("--bbox", type=float, nargs=4, required=True, metavar=("X0", "Y0", "WIDTH", "HEIGHT"))
    parser.add_argument("--units", choices=("points", "fraction"), default="points")
    parser.add_argument("--dpi", type=int, default=220)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--metadata", type=Path, required=True)
    parser.add_argument("--timeout", type=int, default=120)
    args = parser.parse_args()
    path = args.pdf.resolve()
    out = args.out.resolve()
    if not path.is_file():
        raise SystemExit(f"PDF not found: {path}")
    if args.page < 1 or out == path or not 72 <= args.dpi <= 400:
        raise SystemExit("Invalid page/output or DPI outside 72..400")
    x0, y0, width, height = args.bbox
    if min(x0, y0) < 0 or width <= 0 or height <= 0 or (args.units == "fraction" and (x0 + width > 1 or y0 + height > 1)):
        raise SystemExit("BBox must be a positive rectangle inside the requested unit bounds")
    if not shutil.which("pdfinfo") or not shutil.which("pdftoppm"):
        raise SystemExit("pdfinfo and pdftoppm are required for source-region cropping")
    info = run(["pdfinfo", "-f", str(args.page), "-l", str(args.page), str(path)], min(args.timeout, 30))
    if info.returncode != 0:
        raise SystemExit(f"Cannot inspect PDF: {info.stderr[-2000:]}")
    page_width = page_height = page_count = None
    for line in info.stdout.splitlines():
        if line.startswith("Pages:"):
            page_count = int(line.split(":", 1)[1])
        if line.startswith("Page") and "size:" in line:
            fields = line.split("size:", 1)[1].strip().split()
            page_width, page_height = float(fields[0]), float(fields[2])
    if page_count is None or not 1 <= args.page <= page_count:
        raise SystemExit(f"Requested page {args.page} outside 1..{page_count}")
    if not page_width or not page_height:
        raise SystemExit("Could not determine source page dimensions in points")
    if args.units == "fraction":
        rectangle = [x0 * page_width, y0 * page_height, width * page_width, height * page_height]
    else:
        rectangle = list(args.bbox)
    left_pt, top_pt, width_pt, height_pt = rectangle
    if left_pt + width_pt > page_width + 0.5 or top_pt + height_pt > page_height + 0.5:
        raise SystemExit(f"BBox {rectangle} exceeds page size {page_width}×{page_height} points")
    with tempfile.TemporaryDirectory(prefix="pdf-source-region-") as temporary:
        prefix = Path(temporary) / "source"
        completed = run(["pdftoppm", "-f", str(args.page), "-l", str(args.page), "-singlefile", "-r", str(args.dpi), "-png", str(path), str(prefix)], args.timeout)
        raster = prefix.with_suffix(".png")
        if completed.returncode != 0 or not raster.is_file():
            raise SystemExit(f"PDF rendering failed: {completed.stderr[-3000:]}")
        with Image.open(raster) as page_image:
            scale_x, scale_y = page_image.width / page_width, page_image.height / page_height
            pixel_box = (
                max(0, round(left_pt * scale_x)),
                max(0, round(top_pt * scale_y)),
                min(page_image.width, round((left_pt + width_pt) * scale_x)),
                min(page_image.height, round((top_pt + height_pt) * scale_y)),
            )
            if pixel_box[2] - pixel_box[0] < 2 or pixel_box[3] - pixel_box[1] < 2:
                raise SystemExit("Crop produces an empty or near-empty raster")
            output_image = page_image.convert("RGBA").crop(pixel_box) if page_image.mode == "RGBA" else page_image.crop(pixel_box)
            out.parent.mkdir(parents=True, exist_ok=True)
            output_image.save(out)
            result = {
                "schema_version": "1.0",
                "source": {"source_file": path.name, "source_path": str(path), "sha256": sha256_file(path), "page": args.page, "page_count": page_count, "page_size_points": [page_width, page_height]},
                "crop": {"units": "points_top_left_origin", "rectangle": rectangle, "pixel_box": pixel_box, "raster_dpi": args.dpi, "meaning": "visible region retained; no data altered or generated"},
                "output": {"path": str(out), "sha256": sha256_file(out), "width_px": output_image.width, "height_px": output_image.height, "aspect_ratio": output_image.width / output_image.height},
                "tool": {"command": completed.args, "returncode": completed.returncode},
                "created_utc": datetime.now(timezone.utc).isoformat(),
            }
    args.metadata.parent.mkdir(parents=True, exist_ok=True)
    args.metadata.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"status": "success", "out": str(out), "width_px": result["output"]["width_px"], "height_px": result["output"]["height_px"], "metadata": str(args.metadata)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
