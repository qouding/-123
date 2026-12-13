#!/usr/bin/env python3
"""Render PPTX to real PDF and per-slide PNGs with reproducible diagnostics."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    from pptx import Presentation
    from PIL import Image, ImageDraw
except ImportError as exc:
    raise SystemExit("python-pptx and Pillow are required: python -m pip install -r requirements.txt") from exc


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def run(command: list[str], timeout: int = 120, cwd: Path | None = None) -> dict[str, Any]:
    started = time.monotonic()
    try:
        completed = subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=timeout, check=False, cwd=cwd)
        return {
            "command": command,
            "returncode": completed.returncode,
            "stdout": completed.stdout[-20000:],
            "stderr": completed.stderr[-20000:],
            "duration_sec": round(time.monotonic() - started, 3),
        }
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {
            "command": command,
            "returncode": None,
            "error": f"{type(exc).__name__}: {exc}",
            "duration_sec": round(time.monotonic() - started, 3),
        }


def version(executable: str, arguments: list[str] | None = None) -> dict[str, Any]:
    path = shutil.which(executable)
    if not path:
        return {"available": False, "path": None, "version": None}
    result = run([path, *(arguments or ["--version"])], timeout=20)
    text = (result.get("stdout") or result.get("stderr") or result.get("error") or "").strip()
    return {"available": True, "path": path, "version": text[:1000], "check": result}


def normalize_text(text: str) -> str:
    return "".join(unicodedata.normalize("NFKC", text).casefold().split())


def slide_title(slide: Any) -> str:
    title = slide.shapes.title
    if title is not None and title.has_text_frame and title.text.strip():
        return title.text.strip()
    fallback = next((shape for shape in slide.shapes if shape.name.startswith("Title-") and getattr(shape, "has_text_frame", False)), None)
    return fallback.text.strip() if fallback is not None else ""


def pdf_page_count(path: Path) -> tuple[int | None, dict[str, Any]]:
    result = run(["pdfinfo", str(path)], timeout=30)
    pages = None
    if result.get("returncode") == 0:
        for line in result.get("stdout", "").splitlines():
            if line.startswith("Pages:"):
                try:
                    pages = int(line.split(":", 1)[1].strip())
                except ValueError:
                    pass
    return pages, result


def create_contact_sheet(images: list[Path], out: Path) -> dict[str, Any]:
    if not images:
        return {"status": "skipped", "reason": "No slide PNGs"}
    columns = 3 if len(images) > 2 else min(2, len(images))
    tile_width, tile_height, label_height, gap = 400, 225, 28, 16
    rows = math.ceil(len(images) / columns)
    sheet = Image.new("RGB", (columns * (tile_width + gap) + gap, rows * (tile_height + label_height + gap) + gap), "white")
    draw = ImageDraw.Draw(sheet)
    for index, path in enumerate(images):
        with Image.open(path) as source:
            source = source.convert("RGB")
            source.thumbnail((tile_width, tile_height), Image.Resampling.LANCZOS)
            x = gap + (index % columns) * (tile_width + gap)
            y = gap + (index // columns) * (tile_height + label_height + gap)
            offset_x = x + (tile_width - source.width) // 2
            offset_y = y + (tile_height - source.height) // 2
            sheet.paste(source, (offset_x, offset_y))
            draw.rectangle((x, y, x + tile_width, y + tile_height), outline="#888888", width=1)
            draw.text((x + 4, y + tile_height + 5), f"Slide {index + 1}", fill="black")
    sheet.save(out)
    return {"status": "success", "path": str(out), "width": sheet.width, "height": sheet.height, "sha256": sha256_file(out)}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pptx", type=Path, required=True)
    parser.add_argument("--outdir", type=Path, required=True)
    parser.add_argument("--dpi", type=int, default=144)
    parser.add_argument("--timeout", type=int, default=180)
    return parser.parse_args()


def clear_previous_outputs(outdir: Path, source_stem: str) -> None:
    """Remove only derived files managed by this renderer in its explicit output directory."""
    for derived_file in (outdir / f"{source_stem}.pdf", outdir / "contact_sheet.png", outdir / "rendered_text.txt"):
        if derived_file.is_file():
            derived_file.unlink()
    slides_dir = outdir / "slides"
    if slides_dir.is_dir():
        for old in slides_dir.glob("slide-*.png"):
            if old.is_file():
                old.unlink()


def early_failure(source: Path, outdir: Path, started: str, stage: str, message: str) -> int:
    report = {
        "schema_version": "1.0",
        "status": "failed",
        "started_utc": started,
        "finished_utc": utc_now(),
        "source": {"path": str(source), "sha256": sha256_file(source) if source.is_file() else None, "slide_count": None},
        "output": {"pdf": None, "png_dir": None, "png_count": 0, "contact_sheet": {"status": "skipped"}},
        "errors": [{"stage": stage, "error": message}],
        "warnings": [],
        "visual_review": {"status": "not_performed"},
    }
    report_path = outdir / "render_report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"report": str(report_path), "status": "failed", "error": message}, ensure_ascii=False))
    return 2


def main() -> int:
    args = parse_args()
    source = args.pptx.resolve()
    outdir = args.outdir.resolve()
    started = utc_now()
    outdir.mkdir(parents=True, exist_ok=True)
    clear_previous_outputs(outdir, source.stem)
    if not source.is_file():
        return early_failure(source, outdir, started, "input_validation", f"PPTX does not exist: {source}")
    if args.dpi < 72 or args.dpi > 300:
        return early_failure(source, outdir, started, "input_validation", "DPI must be between 72 and 300")
    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    commands: dict[str, Any] = {}
    try:
        prs = Presentation(str(source))
        slide_count = len(prs.slides)
        slide_titles = [slide_title(slide) for slide in prs.slides]
    except Exception as exc:
        slide_count, slide_titles = None, []
        errors.append({"stage": "open_pptx", "error": f"{type(exc).__name__}: {exc}"})

    tools = {
        "soffice": version("soffice"),
        "pdfinfo": version("pdfinfo", ["-v"]),
        "pdftoppm": version("pdftoppm", ["-v"]),
        "pdftotext": version("pdftotext", ["-v"]),
        "pdffonts": version("pdffonts", ["-v"]),
    }
    pdf_path = outdir / f"{source.stem}.pdf"
    slides_dir = outdir / "slides"
    pngs: list[Path] = []
    pdf_pages = None
    pdf_text_pages: list[str] = []
    contact = {"status": "skipped", "reason": "Rendering did not complete"}

    if not tools["soffice"]["available"]:
        errors.append({"stage": "pptx_to_pdf", "error": "LibreOffice soffice is unavailable"})
    else:
        with tempfile.TemporaryDirectory(prefix="academic-slide-render-") as temporary:
            temp = Path(temporary)
            profile = temp / "libreoffice-profile"
            convert_out = temp / "converted"
            convert_out.mkdir()
            commands["pptx_to_pdf"] = run(
                [
                    tools["soffice"]["path"],
                    "--headless",
                    f"-env:UserInstallation={profile.as_uri()}",
                    "--convert-to",
                    "pdf:impress_pdf_Export",
                    "--outdir",
                    str(convert_out),
                    str(source),
                ],
                timeout=args.timeout,
            )
            generated_pdf = convert_out / f"{source.stem}.pdf"
            if commands["pptx_to_pdf"].get("returncode") == 0 and generated_pdf.is_file() and generated_pdf.stat().st_size > 0:
                shutil.copy2(generated_pdf, pdf_path)
            else:
                errors.append({"stage": "pptx_to_pdf", "error": "LibreOffice did not produce a non-empty PDF", "command": commands["pptx_to_pdf"]})

    if pdf_path.is_file():
        if tools["pdfinfo"]["available"]:
            pdf_pages, commands["pdfinfo"] = pdf_page_count(pdf_path)
            if pdf_pages is None:
                warnings.append({"stage": "pdfinfo", "warning": "PDF page count unavailable"})
            elif slide_count is not None and pdf_pages != slide_count:
                errors.append({"stage": "pdf_page_count", "error": f"PPTX has {slide_count} slides but PDF has {pdf_pages} pages"})
        else:
            warnings.append({"stage": "pdfinfo", "warning": "pdfinfo unavailable; page count not checked"})

        if tools["pdffonts"]["available"]:
            commands["pdffonts"] = run([tools["pdffonts"]["path"], str(pdf_path)], timeout=30)
            (outdir / "pdf_fonts.txt").write_text((commands["pdffonts"].get("stdout") or "") + (commands["pdffonts"].get("stderr") or ""), encoding="utf-8")
        if tools["pdfinfo"]["available"] and shutil.which("fc-list"):
            commands["fc-list"] = run(["fc-list"], timeout=30)
            (outdir / "fonts.txt").write_text(commands["fc-list"].get("stdout", ""), encoding="utf-8")
        else:
            (outdir / "fonts.txt").write_text("fc-list unavailable in this runtime\n", encoding="utf-8")

        if tools["pdftoppm"]["available"]:
            slides_dir.mkdir(parents=True, exist_ok=True)
            for old in slides_dir.glob("slide-*.png"):
                old.unlink()
            with tempfile.TemporaryDirectory(prefix="academic-slide-png-") as temporary:
                prefix = Path(temporary) / "page"
                commands["pdf_to_png"] = run([tools["pdftoppm"]["path"], "-png", "-r", str(args.dpi), str(pdf_path), str(prefix)], timeout=args.timeout)
                generated = sorted(Path(temporary).glob("page-*.png"), key=lambda path: int(path.stem.rsplit("-", 1)[1]))
                for index, generated_png in enumerate(generated, start=1):
                    destination = slides_dir / f"slide-{index:03d}.png"
                    shutil.copy2(generated_png, destination)
                    pngs.append(destination)
            if commands["pdf_to_png"].get("returncode") != 0 or not pngs:
                errors.append({"stage": "pdf_to_png", "error": "No slide PNGs generated", "command": commands["pdf_to_png"]})
            if slide_count is not None and len(pngs) != slide_count:
                errors.append({"stage": "png_count", "error": f"PPTX has {slide_count} slides but {len(pngs)} PNGs generated"})
            contact = create_contact_sheet(pngs, outdir / "contact_sheet.png")
        else:
            errors.append({"stage": "pdf_to_png", "error": "pdftoppm unavailable"})

        if tools["pdftotext"]["available"]:
            text_path = outdir / "rendered_text.txt"
            commands["pdftotext"] = run([tools["pdftotext"]["path"], "-layout", str(pdf_path), str(text_path)], timeout=60)
            if text_path.is_file():
                pdf_text_pages = text_path.read_text(encoding="utf-8", errors="replace").split("\f")
                if pdf_text_pages and not pdf_text_pages[-1].strip():
                    pdf_text_pages.pop()
        else:
            warnings.append({"stage": "pdf_text_check", "warning": "pdftotext unavailable; title visibility not checked"})

    title_checks = []
    for index, title in enumerate(slide_titles):
        record = {"slide": index + 1, "title": title, "normalized_title_found": None}
        if title:
            if index < len(pdf_text_pages):
                found = normalize_text(title) in normalize_text(pdf_text_pages[index])
                record["normalized_title_found"] = found
                if not found:
                    warnings.append({"stage": "title_visibility", "slide": index + 1, "warning": "Slide title not found in extracted PDF page text; inspect PNG (may be vectorized or clipped)"})
        title_checks.append(record)

    image_records = []
    for index, png in enumerate(pngs, start=1):
        try:
            with Image.open(png) as image:
                image_records.append({"slide": index, "path": str(png), "width": image.width, "height": image.height, "bytes": png.stat().st_size, "sha256": sha256_file(png)})
                if image.width < 800 or image.height < 450:
                    warnings.append({"stage": "png_dimensions", "slide": index + 1, "warning": f"Low PNG dimensions {image.width}×{image.height}; increase DPI for inspection"})
        except Exception as exc:
            errors.append({"stage": "png_open", "slide": index, "error": str(exc)})

    status = "failed" if errors else "rendered_with_warnings" if warnings else "rendered"
    report = {
        "schema_version": "1.0",
        "status": status,
        "started_utc": started,
        "finished_utc": utc_now(),
        "source": {"path": str(source), "bytes": source.stat().st_size, "sha256": sha256_file(source), "slide_count": slide_count},
        "output": {
            "pdf": str(pdf_path) if pdf_path.is_file() else None,
            "pdf_sha256": sha256_file(pdf_path) if pdf_path.is_file() else None,
            "pdf_pages": pdf_pages,
            "png_dir": str(slides_dir) if pngs else None,
            "png_count": len(pngs),
            "pngs": image_records,
            "contact_sheet": contact,
        },
        "render_dpi": args.dpi,
        "tools": tools,
        "runtime": {"python": sys.version, "platform": platform.platform()},
        "title_checks": title_checks,
        "commands": commands,
        "warnings": warnings,
        "errors": errors,
        "visual_review": {"status": "not_performed", "required": "Inspect contact sheet and dense individual PNGs; automated checks do not establish visual parity."},
    }
    report_path = outdir / "render_report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"report": str(report_path), "status": status, "pdf": report["output"]["pdf"], "png_count": len(pngs), "errors": len(errors), "warnings": len(warnings)}, ensure_ascii=False))
    return 2 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
