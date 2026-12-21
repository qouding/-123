#!/usr/bin/env python3
"""Render PPTX to PDF and page PNGs with an isolated LibreOffice profile."""

import argparse
import hashlib
import json
import math
import re
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image, ImageDraw


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def run(command, timeout=180):
    try:
        proc = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=timeout, check=False)
        return {"command": command, "returncode": proc.returncode, "stdout": proc.stdout[-4000:], "stderr": proc.stderr[-4000:]}
    except subprocess.TimeoutExpired as exc:
        return {"command": command, "returncode": 124, "stdout": str(exc.stdout)[-1000:], "stderr": "TIMEOUT"}


def contact_sheet(images, output, columns=3):
    if not images:
        return
    thumb_w, thumb_h, label_h = 480, 270, 28
    rows = math.ceil(len(images) / columns)
    sheet = Image.new("RGB", (columns * thumb_w, rows * (thumb_h + label_h)), "#d9dde3")
    draw = ImageDraw.Draw(sheet)
    for index, path in enumerate(images):
        with Image.open(path) as source:
            image = source.convert("RGB")
            image.thumbnail((thumb_w - 12, thumb_h - 12))
        x = (index % columns) * thumb_w
        y = (index // columns) * (thumb_h + label_h)
        sheet.paste(image, (x + (thumb_w - image.width) // 2, y + (thumb_h - image.height) // 2))
        draw.text((x + 8, y + thumb_h + 5), f"Slide {index + 1}", fill="#111827")
    sheet.save(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--deck", required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--work-dir", required=True)
    parser.add_argument("--pdf-name", default="presentation.pdf", help="Output PDF basename; defaults to presentation.pdf")
    parser.add_argument("--dpi", type=int, default=144)
    args = parser.parse_args()
    if Path(args.pdf_name).name != args.pdf_name or not args.pdf_name.lower().endswith(".pdf"):
        parser.error("--pdf-name must be a simple .pdf basename")
    deck = Path(args.deck).expanduser().resolve()
    out_dir = Path(args.out_dir).expanduser().resolve()
    work = Path(args.work_dir).expanduser().resolve()
    slides_dir = out_dir / "slides"
    out_dir.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    slides_dir.mkdir(parents=True, exist_ok=True)
    final_pdf = out_dir / args.pdf_name
    sheet = out_dir / "contact_sheet.png"
    for stale in [final_pdf, sheet, *slides_dir.glob("slide-*.png"), *slides_dir.glob("page-*.png")]:
        if stale.is_file() or stale.is_symlink():
            stale.unlink()
    report = {
        "deck": str(deck),
        "status": "failed",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "commands": [],
        "pdf": None,
        "previews": [],
        "contact_sheet": None,
        "visual_inspection": "not_performed_by_this_script",
    }
    office = shutil.which("libreoffice") or shutil.which("soffice")
    rasterizer = shutil.which("pdftoppm")
    if not deck.is_file():
        report["error"] = "DECK_NOT_FOUND"
    elif not office:
        report["error"] = "LIBREOFFICE_UNAVAILABLE"
    elif not rasterizer:
        report["error"] = "PDFTOPPM_UNAVAILABLE"
    else:
        run_work = Path(tempfile.mkdtemp(prefix="render-", dir=str(work)))
        profile = run_work / "libreoffice-profile"
        command = [office, "--headless", f"-env:UserInstallation={profile.as_uri()}", "--convert-to", "pdf", "--outdir", str(run_work), str(deck)]
        conversion = run(command)
        report["commands"].append(conversion)
        converted = run_work / f"{deck.stem}.pdf"
        if conversion["returncode"] != 0 or not converted.is_file():
            report["error"] = "PDF_EXPORT_FAILED"
        else:
            shutil.copy2(converted, final_pdf)
            report["pdf"] = {"path": str(final_pdf), "sha256": sha256(final_pdf), "bytes": final_pdf.stat().st_size}
            prefix = slides_dir / "page"
            raster = run([rasterizer, "-png", "-r", str(args.dpi), str(final_pdf), str(prefix)])
            report["commands"].append(raster)
            generated = list(slides_dir.glob("page-*.png"))
            generated.sort(key=lambda p: int(re.search(r"-(\d+)\.png$", p.name).group(1)))
            previews = []
            for index, source in enumerate(generated, 1):
                target = slides_dir / f"slide-{index:03d}.png"
                source.replace(target)
                with Image.open(target) as image:
                    dimensions = list(image.size)
                previews.append({"slide": index, "path": str(target), "pixels": dimensions, "sha256": sha256(target)})
            report["previews"] = previews
            report["page_count"] = len(previews)
            if raster["returncode"] != 0 or not previews:
                report["error"] = "PNG_RENDER_FAILED"
            else:
                contact_sheet([Path(item["path"]) for item in previews], sheet)
                report["contact_sheet"] = str(sheet)
                report["status"] = "rendered_requires_visual_inspection"
    report_path = out_dir / "render_report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"out": str(report_path), "status": report["status"], "pages": len(report["previews"])}, ensure_ascii=False))
    raise SystemExit(0 if report["status"] == "rendered_requires_visual_inspection" else 1)


if __name__ == "__main__":
    main()
