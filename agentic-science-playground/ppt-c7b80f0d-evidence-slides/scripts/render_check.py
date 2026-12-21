#!/usr/bin/env python3
"""Export PPTX to PDF/PNG and run non-scientific structural/layout checks."""
from __future__ import annotations

import argparse
import math
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from deck_tools import dump_json, load_json, sha256_file


def weighted_length(text: str) -> float:
    return sum(1.0 if ord(char) > 255 else 0.55 for char in text)


def estimate_overflow(shape: Any) -> dict[str, Any] | None:
    if not getattr(shape, "has_text_frame", False) or not shape.text.strip():
        return None
    frame = shape.text_frame
    sizes = [run.font.size.pt for paragraph in frame.paragraphs for run in paragraph.runs if run.font.size is not None]
    size = min(sizes) if sizes else 18.0
    width_points = max(1.0, shape.width / 12700 - 8)
    height_points = max(1.0, shape.height / 12700 - 6)
    chars_per_line = max(1.0, width_points / size)
    needed_lines = 0.0
    for paragraph in frame.paragraphs:
        needed_lines += max(1.0, math.ceil(weighted_length(paragraph.text) / chars_per_line))
        needed_lines += paragraph.level * 0.1
    available_lines = height_points / (size * 1.2)
    if needed_lines > available_lines * 1.08:
        return {"shape": shape.name, "estimated_lines": round(needed_lines, 1), "estimated_capacity": round(available_lines, 1), "minimum_explicit_font_pt": size}
    return None


def overlap_area(first: Any, second: Any) -> float:
    left = max(first.left, second.left)
    top = max(first.top, second.top)
    right = min(first.left + first.width, second.left + second.width)
    bottom = min(first.top + first.height, second.top + second.height)
    return max(0, right - left) * max(0, bottom - top)


def inspect_pptx(path: Path, spec: dict[str, Any]) -> tuple[dict[str, Any], list[str], list[str]]:
    prs = Presentation(path)
    errors: list[str] = []
    warnings: list[str] = []
    expected_count = len(spec.get("slides", []))
    if len(prs.slides) != expected_count:
        # Adapt mode may include pre-existing slides; mapped targets are checked separately.
        targets = [slide.get("target_slide") for slide in spec.get("slides", [])]
        if not any(target is not None for target in targets) and len(prs.slides) < expected_count:
            errors.append(f"PPTX slide count {len(prs.slides)} smaller than spec count {expected_count}")
    report: dict[str, Any] = {"slide_count": len(prs.slides), "slide_width_inches": prs.slide_width / 914400, "slide_height_inches": prs.slide_height / 914400, "slides": [], "fonts": {}}
    requested_fonts: set[str] = set()
    for index, slide in enumerate(prs.slides, 1):
        slide_record: dict[str, Any] = {"slide_number": index, "layout": slide.slide_layout.name, "out_of_bounds": [], "possible_overflow": [], "potential_text_collisions": [], "potential_content_collisions": [], "small_text": [], "image_aspect_warnings": [], "placeholder_residue": []}
        text_shapes = []
        visual_shapes = []
        for shape in slide.shapes:
            if shape.left < -12700 or shape.top < -12700 or shape.left + shape.width > prs.slide_width + 12700 or shape.top + shape.height > prs.slide_height + 12700:
                slide_record["out_of_bounds"].append(shape.name)
            if getattr(shape, "has_text_frame", False) and shape.text.strip():
                text_shapes.append(shape)
                overflow = estimate_overflow(shape)
                if overflow:
                    slide_record["possible_overflow"].append(overflow)
                lowered = shape.text.casefold()
                if any(marker in lowered for marker in ("click to add", "单击此处", "lorem ipsum")):
                    slide_record["placeholder_residue"].append(shape.name)
                for paragraph in shape.text_frame.paragraphs:
                    for run in paragraph.runs:
                        if run.font.name:
                            requested_fonts.add(run.font.name)
                        if run.font.size and run.font.size.pt < 12 and not any(token in shape.name for token in ("Source", "Caption", "Footer")):
                            slide_record["small_text"].append({"shape": shape.name, "font_pt": run.font.size.pt, "text": run.text[:80]})
            if shape.shape_type in {MSO_SHAPE_TYPE.PICTURE, MSO_SHAPE_TYPE.TABLE, MSO_SHAPE_TYPE.CHART, MSO_SHAPE_TYPE.MEDIA}:
                visual_shapes.append(shape)
            if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
                try:
                    crop = max(abs(shape.crop_left), abs(shape.crop_right), abs(shape.crop_top), abs(shape.crop_bottom))
                    native_w, native_h = shape.image.size
                    displayed_ratio = shape.width / shape.height
                    native_ratio = native_w / native_h
                    if crop < 0.005 and abs(displayed_ratio / native_ratio - 1) > 0.03:
                        slide_record["image_aspect_warnings"].append(shape.name)
                except Exception:
                    pass
        for first_index, first in enumerate(text_shapes):
            for second in text_shapes[first_index + 1:]:
                area = overlap_area(first, second)
                smaller = max(1, min(first.width * first.height, second.width * second.height))
                if area / smaller > 0.2:
                    slide_record["potential_text_collisions"].append([first.name, second.name])
        for text_shape in text_shapes:
            for visual_shape in visual_shapes:
                area = overlap_area(text_shape, visual_shape)
                smaller = max(1, min(text_shape.width * text_shape.height, visual_shape.width * visual_shape.height))
                if area / smaller > 0.2:
                    slide_record["potential_content_collisions"].append([text_shape.name, visual_shape.name])
        notes = slide.notes_slide.notes_text_frame.text.strip()
        slide_record["notes_characters"] = len(notes)
        if not notes:
            errors.append(f"Slide {index} has no speaker notes")
        for key in ("out_of_bounds", "possible_overflow", "potential_text_collisions", "potential_content_collisions", "small_text", "image_aspect_warnings", "placeholder_residue"):
            if slide_record[key]:
                warnings.append(f"Slide {index}: {key}={slide_record[key]}")
        report["slides"].append(slide_record)
    for font in sorted(requested_fonts):
        match = None
        if shutil.which("fc-match"):
            result = subprocess.run(["fc-match", "-f", "%{family}", font], capture_output=True, text=True, timeout=8)
            match = result.stdout.strip()
        report["fonts"][font] = {"fontconfig_match": match, "exact_family_match": bool(match and font.casefold() in match.casefold())}
        if match and font.casefold() not in match.casefold():
            warnings.append(f"Font {font!r} resolves to {match!r}; inspect glyph and wrapping substitutions")
    return report, errors, warnings


def render_pdf(pptx: Path, destination: Path) -> dict[str, Any]:
    executable = shutil.which("libreoffice") or shutil.which("soffice")
    if not executable:
        return {"status": "unavailable", "error": "LibreOffice/soffice not found"}
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="eg-slides-lo-") as profile:
        command = [executable, f"-env:UserInstallation={Path(profile).as_uri()}", "--headless", "--convert-to", "pdf", "--outdir", str(destination.parent), str(pptx)]
        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=150)
            produced = destination.parent / (pptx.stem + ".pdf")
            if produced.exists() and produced != destination:
                produced.replace(destination)
            return {"status": "passed" if result.returncode == 0 and destination.is_file() else "failed", "returncode": result.returncode, "stdout": result.stdout[-2000:], "stderr": result.stderr[-2000:], "command": command}
        except subprocess.TimeoutExpired:
            return {"status": "failed", "error": "LibreOffice export exceeded 150 seconds"}


def render_pages(pdf: Path, out: Path, dpi: int) -> tuple[list[str], int | None, str | None]:
    out.mkdir(parents=True, exist_ok=True)
    paths: list[str] = []
    try:
        import fitz
        document = fitz.open(pdf)
        for index, page in enumerate(document, 1):
            target = out / f"slide-{index:03d}.png"
            page.get_pixmap(dpi=dpi, alpha=False).save(target)
            paths.append(str(target))
        count = len(document)
        document.close()
        return paths, count, None
    except ImportError:
        executable = shutil.which("pdftoppm")
        if not executable:
            return [], None, "Neither PyMuPDF nor pdftoppm is available for PNG rendering"
        result = subprocess.run([executable, "-png", "-r", str(dpi), str(pdf), str(out / "raw")], capture_output=True, text=True, timeout=120)
        if result.returncode:
            return [], None, result.stderr[-2000:]
        raw = sorted(out.glob("raw-*.png"), key=lambda p: int(re.search(r"(\d+)$", p.stem).group(1)))
        for index, source in enumerate(raw, 1):
            target = out / f"slide-{index:03d}.png"
            source.replace(target)
            paths.append(str(target))
        return paths, len(paths), None


def contact_sheet(paths: list[str], target: Path) -> None:
    if not paths:
        return
    thumb_width, thumb_height, label_height = 360, 203, 28
    columns = min(3, len(paths))
    rows = math.ceil(len(paths) / columns)
    sheet = Image.new("RGB", (columns * thumb_width, rows * (thumb_height + label_height)), "#D9DDE3")
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default()
    for index, path in enumerate(paths):
        with Image.open(path) as source:
            image = source.convert("RGB")
            image.thumbnail((thumb_width - 12, thumb_height - 12))
            x = (index % columns) * thumb_width + (thumb_width - image.width) // 2
            y = (index // columns) * (thumb_height + label_height) + 6
            sheet.paste(image, (x, y))
            draw.text(((index % columns) * thumb_width + 10, y + thumb_height - 2), f"Slide {index + 1}", fill="#111111", font=font)
    sheet.save(target)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pptx", required=True)
    parser.add_argument("--spec", required=True)
    parser.add_argument("--out", required=True, help="Work directory for all per-slide PNGs used in visual inspection")
    parser.add_argument("--delivery-dir", help="Optional final-output directory receiving only contact-sheet.png, not per-slide PNGs")
    parser.add_argument("--report", required=True)
    parser.add_argument("--dpi", type=int, default=140)
    args = parser.parse_args()
    pptx = Path(args.pptx).resolve()
    spec = load_json(args.spec)
    out = Path(args.out).resolve()
    report_path = Path(args.report).resolve()
    technical, errors, warnings = inspect_pptx(pptx, spec)
    pdf_path = pptx.parent / "presentation.pdf"
    export = render_pdf(pptx, pdf_path)
    page_paths: list[str] = []
    pdf_page_count = None
    page_error = None
    delivered_contact_sheet = None
    if export["status"] == "passed":
        page_paths, pdf_page_count, page_error = render_pages(pdf_path, out, args.dpi)
        if page_error:
            errors.append(page_error)
        if pdf_page_count != technical["slide_count"]:
            errors.append(f"PDF page count {pdf_page_count} differs from PPTX slide count {technical['slide_count']}")
        if page_paths:
            contact_path = out / "contact-sheet.png"
            contact_sheet(page_paths, contact_path)
            if args.delivery_dir:
                delivery_dir = Path(args.delivery_dir).resolve()
                delivery_dir.mkdir(parents=True, exist_ok=True)
                delivered_contact_sheet = delivery_dir / "contact-sheet.png"
                shutil.copy2(contact_path, delivered_contact_sheet)
    else:
        errors.append("PDF export unavailable or failed; visual rendering checks incomplete")
    report = {
        "pptx": str(pptx),
        "pptx_sha256": sha256_file(pptx),
        "pdf": str(pdf_path) if pdf_path.is_file() else None,
        "pdf_page_count": pdf_page_count,
        "png_pages": [str(Path(path).relative_to(out)) for path in page_paths],
        "contact_sheet": str(out / "contact-sheet.png") if page_paths else None,
        "delivered_contact_sheet": str(delivered_contact_sheet) if delivered_contact_sheet else None,
        "delivered_png_count": 1 if delivered_contact_sheet else 0,
        "technical": technical,
        "export": export,
        "errors": errors,
        "warnings": warnings,
        "technical_status": "passed" if not errors and export["status"] == "passed" and not page_error else "failed",
        "visual_inspection": {"status": "not_performed", "inspected_pages": [], "issues": [], "note": "An agent must open the contact sheet and individual PNGs, then update this record. Export success is not visual approval."},
        "scientific_inspection": {"status": "not_certified_by_this_tool"},
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    dump_json(report_path, report)
    print(f"technical_status={report['technical_status']}; slides={technical['slide_count']}; png_pages={len(page_paths)}; warnings={len(warnings)}")
    print(f"Report: {report_path}")
    return 0 if report["technical_status"] == "passed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
