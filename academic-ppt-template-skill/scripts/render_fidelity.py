#!/usr/bin/env python3
"""Compare actual PPTX content with its rendered PDF and record font diagnostics.

Text-extraction ambiguity is not called clipping. Warnings are merged into the
current render report so the existing Agent PNG-disposition gate must resolve
them. This script does not inspect or approve images itself.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import time
import unicodedata
import zipfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable
from xml.etree import ElementTree as ET

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE


FIDELITY_STAGES = frozenset({
    "pdf_text_coverage_unavailable", "pdf_text_coverage_failed", "render_text_not_found", "render_text_ambiguous",
    "pdf_bounds_unavailable", "pdf_text_out_of_bounds", "pdf_text_metrics_unavailable", "font_substitution",
    "pdf_font_mapping_unresolved", "font_resolution_unavailable", "pdf_fonts_unavailable", "text_contrast_unavailable",
    "render_text_color_matches_background",
})


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name("." + path.name + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, path)


def read_object(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise TypeError(f"Expected JSON object: {path}")
    return value


def normalize(text: str) -> str:
    return "".join(unicodedata.normalize("NFKC", text).casefold().split())


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def execute(command: list[str], timeout: int = 60) -> dict[str, Any]:
    started = time.monotonic()
    try:
        completed = subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=timeout, check=False)
        return {"command": command, "returncode": completed.returncode, "stdout": completed.stdout, "stderr": completed.stderr[-4000:], "duration_sec": round(time.monotonic() - started, 3)}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"command": command, "returncode": None, "stdout": "", "stderr": f"{type(exc).__name__}: {exc}", "duration_sec": round(time.monotonic() - started, 3)}


def command_metadata(record: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in record.items() if key != "stdout"} | {"stdout_characters": len(record.get("stdout", ""))}


def iter_shapes(shapes: Any, prefix: str = "") -> Iterable[tuple[Any, str]]:
    for shape in shapes:
        path = f"{prefix}/{shape.name}" if prefix else shape.name
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from iter_shapes(shape.shapes, path)
        else:
            yield shape, path


def text_frames(shape: Any) -> Iterable[tuple[Any, dict[str, Any]]]:
    if getattr(shape, "has_text_frame", False):
        yield shape.text_frame, {}
    if getattr(shape, "has_table", False):
        for row_index, row in enumerate(shape.table.rows):
            for column_index, cell in enumerate(row.cells):
                yield cell.text_frame, {"row": row_index, "column": column_index}


def expected_text(deck: Any) -> tuple[list[dict[str, Any]], dict[str, list[str]], int]:
    records: list[dict[str, Any]] = []
    fonts: dict[str, list[str]] = defaultdict(list)
    native_charts = 0
    for slide_number, slide in enumerate(deck.slides, start=1):
        title = slide.shapes.title
        for shape, shape_path in iter_shapes(slide.shapes):
            if getattr(shape, "has_chart", False):
                native_charts += 1
            role = "table_cell" if getattr(shape, "has_table", False) else "title" if title is not None and shape.shape_id == title.shape_id else "takeaway" if shape.name.startswith("Takeaway-") else "caption" if shape.name.startswith(("FigureCaption-", "SourceNote-")) else "body"
            for frame, cell in text_frames(shape):
                for paragraph_index, paragraph in enumerate(frame.paragraphs):
                    value = paragraph.text.strip()
                    if value and normalize(value):
                        records.append({
                            "slide": slide_number, "shape_path": shape_path, "shape_id": shape.shape_id,
                            "role": role, **cell, "paragraph": paragraph_index, "text": value,
                            "normalized": normalize(value), "status": "not_checked",
                        })
                    for run in paragraph.runs:
                        if run.font.name and run.font.name.strip():
                            fonts[run.font.name.strip()].append(str(slide_number))
    return records, fonts, native_charts


def theme_fonts(pptx: Path) -> set[str]:
    names: set[str] = set()
    with zipfile.ZipFile(pptx) as archive:
        for member in archive.namelist():
            if not member.startswith("ppt/theme/") or not member.endswith(".xml"):
                continue
            root = ET.fromstring(archive.read(member))
            for element in root.iter():
                if local_name(element.tag) in {"latin", "ea", "cs"}:
                    value = element.attrib.get("typeface", "").strip()
                    if value and not value.startswith("+"):
                        names.add(value)
    return names


def font_key(value: str) -> str:
    cleaned = re.sub(r"(?i)\b(book|regular|bold|italic|light|medium|semibold|demi|roman)\b", "", value)
    return re.sub(r"[^a-z0-9]", "", cleaned.casefold())


def equivalent_font(first: str, second: str) -> bool:
    left, right = font_key(first), font_key(second)
    return bool(left and right and (left in right or right in left))


def pdf_base_fonts(pdffonts: Path, pdf: Path) -> tuple[list[str], dict[str, Any]]:
    if not pdffonts:
        return [], {"status": "unavailable", "tool": "pdffonts"}
    result = execute([str(pdffonts), str(pdf)], timeout=30)
    fonts: list[str] = []
    if result.get("returncode") == 0:
        for line in result["stdout"].splitlines():
            parts = line.split()
            if parts and not parts[0].startswith(("name", "---")) and len(parts) >= 7:
                fonts.append(re.sub(r"^[A-Z]{6}\+", "", parts[0]))
    return fonts, {"status": "available" if result.get("returncode") == 0 else "failed", "command": command_metadata(result)}


def font_diagnostics(pptx: Path, pdf: Path, explicit: dict[str, list[str]], tools: dict[str, Path | None]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    requested = sorted(set(explicit) | theme_fonts(pptx))
    pdf_fonts, pdf_command = pdf_base_fonts(tools.get("pdffonts"), pdf)
    records: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    commands = [pdf_command]
    fc_match = tools.get("fc-match")
    for name in requested:
        resolved_family = None
        resolved_file = None
        check: dict[str, Any] = {"status": "unavailable"}
        if fc_match:
            result = execute([str(fc_match), "--format=%{family}\n%{file}\n", name], timeout=15)
            lines = result["stdout"].splitlines()
            if result.get("returncode") == 0 and lines:
                resolved_family = lines[0].strip()
                resolved_file = lines[1].strip() if len(lines) > 1 else None
                check = {"status": "available", "command": command_metadata(result)}
            else:
                check = {"status": "failed", "command": command_metadata(result)}
            commands.append(check)
        substitution = equivalent_font(name, resolved_family) is False if resolved_family else None
        candidates = [font for font in pdf_fonts if resolved_family and equivalent_font(font, resolved_family)]
        record = {
            "requested": name, "source": "explicit_run" if name in explicit else "theme",
            "slides": sorted({int(value) for value in explicit.get(name, [])}),
            "fontconfig": {"family": resolved_family, "file": resolved_file, "check": check},
            "substitution_suspected": substitution,
            "pdf_base_fonts_matching_resolved_family": sorted(set(candidates)),
        }
        records.append(record)
        if substitution:
            slides = record["slides"] or [None]
            for slide in slides:
                warning = {"stage": "font_substitution", "warning": f"Requested font {name!r} resolves to {resolved_family!r}; inspect actual glyph coverage and readability", "requested_font": name, "resolved_font": resolved_family}
                if slide is not None:
                    warning["slide"] = slide
                warnings.append(warning)
        if resolved_family and not candidates:
            warnings.append({"stage": "pdf_font_mapping_unresolved", "warning": f"Resolved font {resolved_family!r} was not matched to a pdffonts base-font name; inspect the affected text", "requested_font": name, "resolved_font": resolved_family})
    if not fc_match and requested:
        warnings.append({"stage": "font_resolution_unavailable", "warning": "fc-match is unavailable; requested-to-resolved font mapping was not measured"})
    if pdf_command["status"] != "available":
        warnings.append({"stage": "pdf_fonts_unavailable", "warning": "pdffonts did not provide actual PDF font records"})
    return records, warnings, commands, pdf_fonts


def pdf_text_coverage(pdf: Path, records: list[dict[str, Any]], slide_count: int, pdftotext: Path | None) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any]]:
    if not pdftotext:
        return {"status": "unavailable", "expected_span_count": len(records)}, [{"stage": "pdf_text_coverage_unavailable", "warning": "pdftotext is unavailable; PPTX-to-PDF text coverage was not measured"}], {"status": "unavailable"}
    result = execute([str(pdftotext), "-layout", str(pdf), "-"], timeout=60)
    metadata = command_metadata(result)
    if result.get("returncode") != 0:
        return {"status": "failed", "expected_span_count": len(records)}, [{"stage": "pdf_text_coverage_failed", "warning": "pdftotext failed; text coverage is unresolved, not automatically clipping"}], metadata
    pages = result["stdout"].split("\f")
    if pages and not pages[-1].strip():
        pages.pop()
    normalized_pages = [normalize(page) for page in pages]
    expected_counts: dict[int, Counter[str]] = defaultdict(Counter)
    for record in records:
        expected_counts[record["slide"]][record["normalized"]] += 1
    missing: dict[int, list[dict[str, Any]]] = defaultdict(list)
    ambiguous: dict[int, list[dict[str, Any]]] = defaultdict(list)
    matched = 0
    for record in records:
        slide = record["slide"]
        if slide > len(normalized_pages):
            record["status"] = "missing_page"
            missing[slide].append(record)
            continue
        token = record["normalized"]
        occurrences = normalized_pages[slide - 1].count(token)
        record["pdf_occurrences"] = occurrences
        if occurrences >= expected_counts[slide][token]:
            record["status"] = "matched"
            matched += 1
        elif len(token) < 8:
            record["status"] = "ambiguous_short_or_duplicate_text"
            ambiguous[slide].append(record)
        else:
            record["status"] = "not_found_in_extracted_page_text"
            missing[slide].append(record)
    warnings: list[dict[str, Any]] = []
    for slide in sorted(set(missing) | set(ambiguous)):
        if missing[slide]:
            warnings.append({"stage": "render_text_not_found", "slide": slide, "warning": f"{len(missing[slide])} PPTX text paragraph(s) were not found in this PDF page's extracted text; inspect whether this is reading order, vectorization or actual clipping", "objects": [item["shape_path"] for item in missing[slide][:12]]})
        if ambiguous[slide]:
            warnings.append({"stage": "render_text_ambiguous", "slide": slide, "warning": f"{len(ambiguous[slide])} short/duplicate PPTX text item(s) have ambiguous PDF coverage; inspect the actual PNG", "objects": [item["shape_path"] for item in ambiguous[slide][:12]]})
    public_records = [{key: value for key, value in record.items() if key != "normalized"} for record in records]
    return {
        "status": "available", "pdf_text_page_count": len(pages), "expected_span_count": len(records),
        "matched_span_count": matched, "not_found_span_count": sum(len(items) for items in missing.values()),
        "ambiguous_span_count": sum(len(items) for items in ambiguous.values()), "records": public_records,
        "method": "NFKC/case/whitespace-normalized paragraph and table-cell occurrence counts per actual PDF page; short or duplicate misses are ambiguous",
    }, warnings, metadata


def pdf_bounds(pdf: Path, slide_count: int, pdftotext: Path | None) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    if not pdftotext:
        return {"status": "unavailable"}, []
    result = execute([str(pdftotext), "-bbox-layout", str(pdf), "-"], timeout=60)
    metadata = command_metadata(result)
    if result.get("returncode") != 0:
        return {"status": "failed", "command": metadata}, [{"stage": "pdf_bounds_unavailable", "warning": "PDF word-bounding-box extraction failed; off-page text was not measured"}]
    try:
        root = ET.fromstring(result["stdout"])
        pages = [element for element in root.iter() if local_name(element.tag) == "page"]
        outside: dict[int, list[dict[str, Any]]] = defaultdict(list)
        for number, page in enumerate(pages, start=1):
            width, height = float(page.attrib["width"]), float(page.attrib["height"])
            for word in page.iter():
                if local_name(word.tag) != "word":
                    continue
                box = {key: float(word.attrib[key]) for key in ("xMin", "yMin", "xMax", "yMax")}
                if box["xMin"] < -0.5 or box["yMin"] < -0.5 or box["xMax"] > width + 0.5 or box["yMax"] > height + 0.5:
                    outside[number].append({"text": "".join(word.itertext()), "box_pt": box, "page_pt": [width, height]})
        warnings = [{"stage": "pdf_text_out_of_bounds", "slide": slide, "warning": f"{len(words)} extracted PDF word box(es) extend beyond the page by >0.5 pt; inspect actual clipping", "examples": words[:10]} for slide, words in sorted(outside.items())]
        return {"status": "available", "page_count": len(pages), "out_of_bounds_word_count": sum(len(words) for words in outside.values()), "command": metadata, "records": {str(key): value for key, value in outside.items()}}, warnings
    except (ET.ParseError, KeyError, TypeError, ValueError) as exc:
        return {"status": "failed", "command": metadata, "error": str(exc)}, [{"stage": "pdf_bounds_unavailable", "warning": "PDF bounding-box XML could not be parsed; this is an unresolved diagnostic, not an automatic clipping verdict"}]


def pdf_text_metrics(pdf: Path, executable: Path | None) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    if not executable:
        return {"status": "unavailable"}, [{"stage": "pdf_text_metrics_unavailable", "warning": "pdftohtml is unavailable; rendered text font sizes were not measured"}]
    # pdftohtml otherwise defaults to zoom=1.5; its size field would then be
    # 1.5 times the PDF-point size and must not be labelled as points directly.
    result = execute([str(executable), "-xml", "-i", "-zoom", "1.0", "-stdout", str(pdf)], timeout=60)
    metadata = command_metadata(result)
    if result.get("returncode") != 0:
        return {"status": "failed", "command": metadata}, [{"stage": "pdf_text_metrics_unavailable", "warning": "pdftohtml XML extraction failed; rendered text font sizes remain unresolved"}]
    try:
        root = ET.fromstring(result["stdout"])
        fonts = {element.attrib.get("id"): element.attrib for element in root.iter() if local_name(element.tag) == "fontspec"}
        page_records = []
        for number, page in enumerate((element for element in root.iter() if local_name(element.tag) == "page"), start=1):
            sizes: list[float] = []
            families: set[str] = set()
            colored_text: list[dict[str, str]] = []
            for text in page.iter():
                if local_name(text.tag) != "text" or not "".join(text.itertext()).strip():
                    continue
                spec = fonts.get(text.attrib.get("font"), {})
                if spec.get("color"):
                    colored_text.append({"text": "".join(text.itertext()).strip(), "color": spec["color"], **{key: text.attrib.get(key) for key in ("left", "top", "width", "height")}})
                try:
                    size = float(spec.get("size"))
                    if size > 0:
                        sizes.append(size)
                except (TypeError, ValueError):
                    pass
                if spec.get("family"):
                    families.add(spec["family"])
            page_records.append({"slide": number, "page_width_pt": page.attrib.get("width"), "page_height_pt": page.attrib.get("height"), "minimum_text_size_pt": min(sizes) if sizes else None, "maximum_text_size_pt": max(sizes) if sizes else None, "families": sorted(families), "colored_text": colored_text})
        return {"status": "available", "units": "PDF points at pdftohtml zoom=1.0", "pages": page_records, "font_specs": list(fonts.values()), "command": metadata, "note": "pdftohtml XML text sizes at zoom=1.0; no universal minimum is imposed on intentional footers/captions"}, []
    except ET.ParseError as exc:
        return {"status": "failed", "command": metadata, "error": str(exc)}, [{"stage": "pdf_text_metrics_unavailable", "warning": "pdftohtml XML could not be parsed; rendered text metrics are unresolved"}]


def text_contrast(render: dict[str, Any], metric_pages: list[dict[str, Any]], slide_count: int) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Flag rendered text whose PDF colour is (almost) the colour behind it.

    A title that inherits a dark master colour on a dark cover renders in the
    page colour: extractable, in bounds, and invisible. The local background is
    the most frequent colour inside the text's own PDF box in the page PNG, so
    white text on a dark table header is not mistaken for invisible text. The
    result is a prompt to open the PNG, not a verdict on legibility.
    """
    try:
        from PIL import Image
    except ImportError:
        return {"status": "unavailable"}, [{"stage": "text_contrast_unavailable", "warning": "Pillow is unavailable; rendered text colours were not compared with their local background"}]
    pngs = render.get("output", {}).get("pngs", [])
    if not isinstance(pngs, list) or len(pngs) != slide_count:
        return {"status": "unavailable"}, [{"stage": "text_contrast_unavailable", "warning": "Render report lacks one PNG per slide; rendered text colours were not compared with their local background"}]
    metric_by_slide = {item.get("slide"): item for item in metric_pages}
    pages: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    for record in pngs:
        if not isinstance(record, dict):
            continue
        number = record.get("slide")
        metric = metric_by_slide.get(number, {})
        try:
            page_width, page_height = float(metric["page_width_pt"]), float(metric["page_height_pt"])
            with Image.open(str(record.get("path", ""))) as image:
                rgb = image.convert("RGB")
                width, height = rgb.size
                scale_x, scale_y = width / page_width, height / page_height
                flagged: list[dict[str, str]] = []
                for item in metric.get("colored_text", []):
                    value = str(item.get("color", "")).lstrip("#")
                    if len(value) != 6:
                        continue
                    try:
                        channels = [int(value[index:index + 2], 16) for index in (0, 2, 4)]
                        left = max(0, int(float(item["left"]) * scale_x)); top = max(0, int(float(item["top"]) * scale_y))
                        right = min(width, int((float(item["left"]) + float(item["width"])) * scale_x) + 1)
                        bottom = min(height, int((float(item["top"]) + float(item["height"])) * scale_y) + 1)
                    except (KeyError, TypeError, ValueError):
                        continue
                    if right <= left or bottom <= top:
                        continue
                    region = rgb.crop((left, top, right, bottom))
                    counts = region.getcolors(region.width * region.height) or []
                    background = max(counts, key=lambda entry: entry[0])[1] if counts else None
                    if max(abs(channel - base) for channel, base in zip(channels, background)) <= 24:
                        flagged.append({"text": str(item.get("text", ""))[:80], "color": "#" + value, "local_background_rgb": list(background)})
        except Exception as exc:
            warnings.append({"stage": "text_contrast_unavailable", "slide": number, "warning": f"Page PNG or PDF text box could not be sampled: {type(exc).__name__}"})
            continue
        pages.append({"slide": number, "flagged_text_count": len(flagged)})
        if flagged:
            warnings.append({"stage": "render_text_color_matches_background", "slide": number, "warning": f"{len(flagged)} rendered text item(s) use (almost) the colour behind them; inspect the PNG for invisible or illegible text", "text": flagged[:8]})
    return {"status": "available", "method": "pdftohtml text colour versus the most frequent PNG colour inside each text box; max channel difference <= 24", "pages": pages}, warnings


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pptx", type=Path, required=True)
    parser.add_argument("--render-report", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    pptx = args.pptx.resolve()
    render_path = args.render_report.resolve()
    out = args.out.resolve()
    started = utc_now()
    render = read_object(render_path)
    pdf_value = render.get("output", {}).get("pdf")
    if not isinstance(pdf_value, str) or not pdf_value:
        raise SystemExit("Render report lacks an actual PDF path")
    pdf = Path(pdf_value)
    if not pdf.is_absolute():
        pdf = render_path.parent / pdf
    pdf = pdf.resolve()
    errors: list[dict[str, Any]] = []
    if not pptx.is_file() or render.get("source", {}).get("sha256") != sha256_file(pptx):
        errors.append({"code": "stale_pptx", "message": "Render report does not target the current PPTX"})
    if not pdf.is_file() or render.get("output", {}).get("pdf_sha256") != sha256_file(pdf):
        errors.append({"code": "stale_pdf", "message": "Render report does not target the current PDF"})
    deck = Presentation(str(pptx))
    records, explicit_fonts, native_charts = expected_text(deck)
    if render.get("output", {}).get("pdf_pages") != len(deck.slides):
        errors.append({"code": "pdf_page_count_mismatch", "message": "PDF page count does not match actual PPTX slide count"})
    tools = {name: shutil.which(name) for name in ("pdftotext", "pdffonts", "pdftohtml", "fc-match")}
    tools = {name: Path(value) if value else None for name, value in tools.items()}
    coverage, coverage_warnings, coverage_command = pdf_text_coverage(pdf, records, len(deck.slides), tools["pdftotext"])
    bounds, bounds_warnings = pdf_bounds(pdf, len(deck.slides), tools["pdftotext"])
    metrics, metrics_warnings = pdf_text_metrics(pdf, tools["pdftohtml"])
    fonts, font_warnings, font_commands, actual_pdf_fonts = font_diagnostics(pptx, pdf, explicit_fonts, tools)
    contrast, contrast_warnings = text_contrast(render, metrics.get("pages", []) if isinstance(metrics, dict) else [], len(deck.slides))
    warnings = coverage_warnings + bounds_warnings + metrics_warnings + font_warnings + contrast_warnings
    status = "failed" if errors else "review" if warnings else "pass"
    report = {
        "schema_version": "1.0", "created_utc": utc_now(), "started_utc": started, "finished_utc": utc_now(), "status": status,
        "source": {"pptx": str(pptx), "pptx_sha256": sha256_file(pptx), "pdf": str(pdf), "pdf_sha256": sha256_file(pdf), "slide_count": len(deck.slides)},
        "text_coverage": coverage, "pdf_text_bounds": bounds, "pdf_text_metrics": metrics, "text_contrast": contrast,
        "fonts": {"requested_records": fonts, "actual_pdf_base_fonts": sorted(set(actual_pdf_fonts))},
        "native_chart_count": native_charts,
        "commands": {"text_coverage": coverage_command, "font_resolution": font_commands},
        "warnings": warnings, "errors": errors,
        "visual_review": {"status": "required", "warning_dispositions": "Merged into render_report.json; Agent must inspect actual current PNGs before accepting or retaining any warning"},
        "not_established": [
            "PDF text extraction can reflect reading order or vectorization; a miss is not automatically clipping.",
            "Font substitution and text-size diagnostics do not establish aesthetic quality or glyph legibility.",
            "Local-background comparison samples the text box only; gradients, images behind text and anti-aliased glyphs need direct PNG inspection.",
            "Native chart text coverage still requires actual PNG inspection; chart XML values are checked separately by verify_evidence.py.",
        ],
    }
    write_json(out, report)
    retained = [item for item in render.get("warnings", []) if isinstance(item, dict) and item.get("stage") not in FIDELITY_STAGES]
    render["warnings"] = retained + warnings
    if errors:
        render["status"] = "failed"
        render.setdefault("errors", []).extend(errors)
    elif render.get("status") != "failed":
        render["status"] = "rendered_with_warnings" if render["warnings"] else "rendered"
    render["render_fidelity"] = {"path": str(out), "sha256": sha256_file(out), "status": status}
    write_json(render_path, render)
    print(json.dumps({"out": str(out), "status": status, "expected_text_spans": len(records), "warnings": len(warnings), "errors": len(errors)}, ensure_ascii=False))
    return 2 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
