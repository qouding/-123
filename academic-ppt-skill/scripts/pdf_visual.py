#!/usr/bin/env python3
"""Render an actual PDF page, optionally cropping a reviewed region, with provenance."""

import argparse
import hashlib
import json
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def box_values(value):
    parts = [float(item) for item in value.split(",")]
    if len(parts) != 4:
        raise argparse.ArgumentTypeError("crop must be x,y,width,height")
    return parts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", required=True)
    parser.add_argument("--page", required=True, type=int, help="1-based PDF page index")
    parser.add_argument("--out", required=True)
    parser.add_argument("--dpi", type=int, default=220)
    parser.add_argument("--crop-pixels", type=box_values, help="Reviewed x,y,width,height in rendered pixels")
    parser.add_argument("--crop-normalized", type=box_values, help="Reviewed x,y,width,height as 0..1 page fractions")
    parser.add_argument("--report")
    args = parser.parse_args()
    pdf = Path(args.pdf).expanduser().resolve()
    out = Path(args.out).expanduser().resolve()
    if args.page < 1:
        parser.error("--page must be >= 1")
    if args.crop_pixels and args.crop_normalized:
        parser.error("Use only one crop mode")
    executable = shutil.which("pdftoppm")
    if not executable:
        raise SystemExit("pdftoppm unavailable; use the supplied PDF render tool and record the limitation")
    if not pdf.is_file():
        raise SystemExit(f"PDF not found: {pdf}")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="pdf-visual-") as temp:
        prefix = Path(temp) / "page"
        command = [executable, "-f", str(args.page), "-l", str(args.page), "-singlefile", "-png", "-r", str(args.dpi), str(pdf), str(prefix)]
        proc = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=False)
        rendered = prefix.with_suffix(".png")
        if proc.returncode != 0 or not rendered.is_file():
            raise SystemExit(f"Page render failed: {proc.stderr[-2000:]}")
        with Image.open(rendered) as source:
            image = source.convert("RGB")
            full_size = list(image.size)
            crop = None
            if args.crop_pixels:
                x, y, w, h = args.crop_pixels
                crop = [round(x), round(y), round(x + w), round(y + h)]
            elif args.crop_normalized:
                x, y, w, h = args.crop_normalized
                if x < 0 or y < 0 or w <= 0 or h <= 0 or x + w > 1 or y + h > 1:
                    raise SystemExit("Normalized crop must lie within the page and have positive size")
                crop = [round(x * image.width), round(y * image.height), round((x + w) * image.width), round((y + h) * image.height)]
            if crop:
                if crop[0] < 0 or crop[1] < 0 or crop[2] > image.width or crop[3] > image.height or crop[2] <= crop[0] or crop[3] <= crop[1]:
                    raise SystemExit(f"Invalid crop {crop} for rendered size {full_size}")
                image = image.crop(crop)
            image.save(out)
    record = {
        "source_file": str(pdf),
        "source_sha256": sha256(pdf),
        "pdf_page": args.page,
        "dpi": args.dpi,
        "full_page_pixels": full_size,
        "crop_box_pixels": crop,
        "output": str(out),
        "output_sha256": sha256(out),
        "status": "rendered_requires_visual_review",
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    report = Path(args.report).expanduser().resolve() if args.report else out.with_suffix(".json")
    report.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"out": str(out), "report": str(report), "page": args.page, "crop": crop}, ensure_ascii=False))


if __name__ == "__main__":
    main()
