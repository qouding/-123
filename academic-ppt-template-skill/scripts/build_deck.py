#!/usr/bin/env python3
"""Build or adapt an editable PPTX from a real template and slide specification."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

try:
    import pptx
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE_TYPE, PP_PLACEHOLDER
    from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
    from pptx.oxml.xmlchemy import OxmlElement
    from pptx.util import Inches, Pt
except ImportError as exc:
    raise SystemExit("python-pptx is required: python -m pip install -r requirements.txt") from exc

from story_model import beat_schema_errors, compile_speaker_notes, effective_slide_duration, slide_key


TITLE_TYPES = {PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE, PP_PLACEHOLDER.VERTICAL_TITLE}
BODY_TYPES = {PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT, PP_PLACEHOLDER.VERTICAL_BODY, PP_PLACEHOLDER.VERTICAL_OBJECT}
SKIP_BODY_TYPES = TITLE_TYPES | {
    PP_PLACEHOLDER.SUBTITLE,
    PP_PLACEHOLDER.DATE,
    PP_PLACEHOLDER.FOOTER,
    PP_PLACEHOLDER.SLIDE_NUMBER,
    PP_PLACEHOLDER.PICTURE,
    PP_PLACEHOLDER.CHART,
    PP_PLACEHOLDER.TABLE,
    PP_PLACEHOLDER.MEDIA_CLIP,
}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def dump_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def all_layouts(prs: Any) -> list[Any]:
    return [layout for master in prs.slide_masters for layout in master.slide_layouts]


def layout_identity(prs: Any, layout: Any) -> dict[str, Any]:
    for master_index, master in enumerate(prs.slide_masters):
        for local_index, candidate in enumerate(master.slide_layouts):
            if candidate.part.partname == layout.part.partname:
                global_index = all_layouts(prs).index(layout)
                return {
                    "name": layout.name,
                    "master_index": master_index,
                    "master_layout_index": local_index,
                    "global_layout_index": global_index,
                    "part": str(layout.part.partname),
                }
    return {"name": layout.name, "part": str(layout.part.partname)}


def resolve_layout(prs: Any, requested: Any, warnings: list[str], substitutions: list[dict[str, Any]], slide_number: int) -> Any:
    layouts = all_layouts(prs)
    if not layouts:
        raise ValueError("The selected base has no slide layouts; cannot inherit a template layout.")
    requested_name = None
    requested_index = None
    if isinstance(requested, str) and requested.strip():
        requested_name = requested.strip()
    elif isinstance(requested, int) and not isinstance(requested, bool):
        requested_index = requested
    elif isinstance(requested, dict):
        requested_name = requested.get("name")
        requested_index = requested.get("index")
    if requested_name:
        exact = [layout for layout in layouts if layout.name == requested_name]
        if len(exact) == 1:
            return exact[0]
        folded = [layout for layout in layouts if layout.name.strip().casefold() == requested_name.casefold()]
        if len(folded) == 1:
            return folded[0]
        matches = exact or folded
        if len(matches) > 1:
            raise ValueError(f"Slide {slide_number}: ambiguous layout name {requested_name!r}; use global zero-based index.")
    if requested_index is not None:
        if isinstance(requested_index, int) and 0 <= requested_index < len(layouts):
            return layouts[requested_index]
        raise ValueError(f"Slide {slide_number}: layout index {requested_index!r} outside 0..{len(layouts) - 1}")

    # Missing layout: choose a compatible real layout, never a default blank presentation.
    with_body = [
        layout for layout in layouts
        if any(shape.is_placeholder and shape.placeholder_format.type in BODY_TYPES for shape in layout.placeholders)
    ]
    fallback = with_body[0] if with_body else layouts[0]
    message = f"Slide {slide_number}: requested layout {requested!r} unavailable; used {fallback.name!r}."
    warnings.append(message)
    substitutions.append({"slide": slide_number, "requested": requested, "used": layout_identity(prs, fallback), "reason": message})
    return fallback


def find_title(slide: Any) -> Any | None:
    try:
        if slide.shapes.title is not None:
            return slide.shapes.title
    except Exception:
        pass
    return next(
        (shape for shape in slide.placeholders if shape.placeholder_format.type in TITLE_TYPES), None
    )


def find_placeholder(slide: Any, wanted_types: Iterable[Any], body_index: int = 0) -> Any | None:
    wanted = set(wanted_types)
    candidates = [shape for shape in slide.placeholders if shape.placeholder_format.type in wanted]
    candidates.sort(key=lambda shape: (shape.placeholder_format.idx, shape.top, shape.left))
    return candidates[body_index] if 0 <= body_index < len(candidates) else None


def find_body(slide: Any, body_index: int = 0) -> Any | None:
    candidates = [
        shape for shape in slide.placeholders
        if shape.placeholder_format.type not in SKIP_BODY_TYPES
    ]
    candidates.sort(key=lambda shape: (shape.top, shape.left, shape.placeholder_format.idx))
    return candidates[body_index] if 0 <= body_index < len(candidates) else None


def remove_shape(shape: Any) -> None:
    element = shape._element
    element.getparent().remove(element)


def replace_slide_content(slide: Any, page: dict[str, Any], position: int, changes: list[dict[str, Any]]) -> str:
    """Remove unretained content objects before rebuilding an in-place source page.

    Title/subtitle and one body placeholder remain as editable template anchors.
    Any other object—including an old picture, textbox, table or group—must be
    explicitly retained by shape id. Slide-master decoration is unaffected.
    """
    previous_notes = get_notes(slide)
    retained = set(page.get("retain_shape_ids", []))
    title = find_title(slide)
    if title is not None:
        retained.add(title.shape_id)
    subtitle = find_placeholder(slide, {PP_PLACEHOLDER.SUBTITLE})
    if subtitle is not None:
        retained.add(subtitle.shape_id)
    body = find_body(slide, int(page.get("body_placeholder_index", 0)))
    if body is not None:
        retained.add(body.shape_id)
    for shape in list(slide.shapes):
        if shape.shape_id in retained:
            if shape.shape_id in set(page.get("retain_shape_ids", [])):
                changes.append({"position": position, "action": "retain_shape", "shape_id": shape.shape_id, "name": shape.name})
            continue
        changes.append({
            "position": position,
            "action": "remove_unretained_shape_for_replace",
            "shape_id": shape.shape_id,
            "name": shape.name,
            "shape_type": str(shape.shape_type),
        })
        remove_shape(shape)
    return previous_notes


def set_alt_text(shape: Any, text: str | None) -> None:
    if not text:
        return
    try:
        shape._element.nvPicPr.cNvPr.set("descr", text)
    except AttributeError:
        try:
            shape._element.nvSpPr.cNvPr.set("descr", text)
        except AttributeError:
            pass


def normalize_bullets(raw: Any) -> list[dict[str, Any]]:
    if raw is None:
        return []
    if isinstance(raw, str):
        return [{"text": raw, "level": 0, "claim_ids": []}]
    normalized = []
    for item in raw:
        if isinstance(item, str):
            normalized.append({"text": item, "level": 0, "claim_ids": []})
        elif isinstance(item, dict):
            normalized.append(
                {
                    "text": str(item.get("text", "")),
                    "level": max(0, min(4, int(item.get("level", 0)))),
                    "claim_ids": list(item.get("claim_ids", [])),
                    "bullet": item.get("bullet", True),
                }
            )
        else:
            normalized.append({"text": str(item), "level": 0, "claim_ids": []})
    return normalized


def text_weight(text: str) -> float:
    if not text:
        return 0.01
    wide = sum(1 for char in text if ord(char) > 0x2E7F)
    other = len(text) - wide
    return (wide + 0.55 * other) / len(text)


def estimate_lines(bullets: list[dict[str, Any]], width_in: float, font_pt: float) -> float:
    lines = 0.0
    for item in bullets:
        text = item["text"]
        weighted_chars = sum((1.0 if ord(char) > 0x2E7F else 0.55) for char in text)
        usable_width = max(0.2, width_in - 0.25 - 0.22 * item["level"])
        capacity = max(1.0, usable_width * 72.0 / font_pt)
        lines += max(1.0, math.ceil(weighted_chars / capacity))
    return lines


def choose_font_size(bullets: list[dict[str, Any]], width_in: float, height_in: float, requested: float, minimum: float) -> tuple[float, bool]:
    if not bullets:
        return requested, True
    size = requested
    while size >= minimum - 0.01:
        lines = estimate_lines(bullets, width_in, size)
        if lines * size * 1.28 <= height_in * 72:
            return size, True
        size -= 1.0
    return minimum, False


def add_bullet_xml(paragraph: Any, enabled: bool) -> None:
    properties = paragraph._p.get_or_add_pPr()
    for child in list(properties):
        if child.tag.endswith("buChar") or child.tag.endswith("buNone"):
            properties.remove(child)
    node = OxmlElement("a:buChar" if enabled else "a:buNone")
    if enabled:
        node.set("char", "•")
    properties.append(node)


def fill_text_frame(shape: Any, bullets: list[dict[str, Any]], font_pt: float) -> None:
    frame = shape.text_frame
    frame.clear()
    frame.word_wrap = True
    frame.auto_size = MSO_AUTO_SIZE.NONE
    frame.vertical_anchor = MSO_ANCHOR.TOP
    for index, item in enumerate(bullets):
        paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        paragraph.text = item["text"]
        paragraph.level = item["level"]
        paragraph.space_after = Pt(max(2, font_pt * 0.25))
        paragraph.line_spacing = 1.08
        add_bullet_xml(paragraph, item.get("bullet", True) and len(bullets) > 1)
        for run in paragraph.runs:
            run.font.size = Pt(font_pt)


def set_plain_text(shape: Any, text: str, font_pt: float | None = None, bold: bool | None = None, align: Any | None = None) -> None:
    frame = shape.text_frame
    frame.clear()
    frame.word_wrap = True
    frame.auto_size = MSO_AUTO_SIZE.NONE
    paragraph = frame.paragraphs[0]
    paragraph.text = text
    if align is not None:
        paragraph.alignment = align
    for run in paragraph.runs:
        if font_pt is not None:
            run.font.size = Pt(font_pt)
        if bold is not None:
            run.font.bold = bold


def set_text_color(shape: Any, color: str) -> None:
    """Project layout extension: set an explicit RGB color on every existing run."""
    rgb = RGBColor.from_string(str(color).lstrip("#"))
    if not getattr(shape, "has_text_frame", False):
        return
    for paragraph in shape.text_frame.paragraphs:
        for run in paragraph.runs:
            run.font.color.rgb = rgb


def add_textbox(slide: Any, left: int, top: int, width: int, height: int, text: str, font_pt: float, bold: bool = False) -> Any:
    shape = slide.shapes.add_textbox(left, top, width, height)
    shape.text_frame.margin_left = Inches(0.04)
    shape.text_frame.margin_right = Inches(0.04)
    shape.text_frame.margin_top = Inches(0.03)
    shape.text_frame.margin_bottom = Inches(0.03)
    set_plain_text(shape, text, font_pt, bold)
    return shape


def content_region(slide: Any, prs: Any, body: Any | None, takeaway_height: int = 0) -> tuple[int, int, int, int]:
    if body is not None:
        left, top, width, height = body.left, body.top + takeaway_height, body.width, body.height - takeaway_height
    else:
        title = find_title(slide)
        left = Inches(0.55)
        top = (title.top + title.height + Inches(0.18)) if title is not None else Inches(0.55)
        width = prs.slide_width - Inches(1.1)
        height = prs.slide_height - top - Inches(0.5)
    footer_tops = [
        shape.top for shape in slide.placeholders
        if shape.placeholder_format.type in {PP_PLACEHOLDER.FOOTER, PP_PLACEHOLDER.SLIDE_NUMBER, PP_PLACEHOLDER.DATE}
        and shape.top > top
    ]
    bottom = prs.slide_height - Inches(0.2)
    if footer_tops:
        bottom = min(bottom, min(footer_tops) - Inches(0.08))
    height = max(Inches(0.5), min(height, bottom - top))
    return int(left), int(top), int(width), int(height)


def add_figure_contain(slide: Any, path: Path, box: tuple[int, int, int, int], fit: str, alt_text: str | None) -> Any:
    left, top, width, height = box
    picture = slide.shapes.add_picture(str(path), left, top)
    source_width, source_height = picture.width, picture.height
    if source_width <= 0 or source_height <= 0:
        raise ValueError(f"Figure has invalid native dimensions: {path}")
    source_ratio = source_width / source_height
    target_ratio = width / height
    if fit == "contain":
        if source_ratio >= target_ratio:
            new_width = width
            new_height = int(width / source_ratio)
        else:
            new_height = height
            new_width = int(height * source_ratio)
        picture.left = int(left + (width - new_width) / 2)
        picture.top = int(top + (height - new_height) / 2)
        picture.width = int(new_width)
        picture.height = int(new_height)
    elif fit == "crop":
        picture.left, picture.top, picture.width, picture.height = left, top, width, height
        if source_ratio > target_ratio:
            total_crop = max(0.0, 1.0 - target_ratio / source_ratio)
            picture.crop_left = total_crop / 2
            picture.crop_right = total_crop / 2
        else:
            total_crop = max(0.0, 1.0 - source_ratio / target_ratio)
            picture.crop_top = total_crop / 2
            picture.crop_bottom = total_crop / 2
    else:
        raise ValueError(f"Unsupported fit {fit!r}; use contain or crop.")
    set_alt_text(picture, alt_text)
    return picture


def add_native_table(slide: Any, item: dict[str, Any], box: tuple[int, int, int, int]) -> tuple[Any, dict[str, Any]]:
    left, top, width, height = box
    columns = [str(value) for value in item.get("columns", [])]
    rows = item.get("rows", [])
    if len(columns) < 1 or not isinstance(rows, list) or not rows:
        raise ValueError("Native table requires columns and at least one data row")
    if not all(isinstance(row, list) and len(row) == len(columns) for row in rows):
        raise ValueError("Every native table row must match the columns length")
    frame = slide.shapes.add_table(len(rows) + 1, len(columns), left, top, width, height)
    table = frame.table
    requested_widths = item.get("column_width_ratios")
    ratios = requested_widths if isinstance(requested_widths, list) and len(requested_widths) == len(columns) else [1.0] * len(columns)
    total_ratio = sum(float(value) for value in ratios)
    if total_ratio <= 0:
        raise ValueError("Table column width ratios must be positive")
    for index, ratio in enumerate(ratios):
        table.columns[index].width = int(width * float(ratio) / total_ratio)
    table.first_row = True
    values = [columns, *rows]
    for row_index, row_values in enumerate(values):
        for column_index, value in enumerate(row_values):
            cell = table.cell(row_index, column_index)
            cell.text = str(value)
            cell.margin_left = cell.margin_right = Inches(0.05)
            cell.margin_top = cell.margin_bottom = Inches(0.03)
            for paragraph in cell.text_frame.paragraphs:
                for run in paragraph.runs:
                    run.font.size = Pt(float(item.get("font_pt", 13)))
                    if row_index == 0:
                        run.font.bold = True
    return frame, {"kind": "table", "columns": columns, "rows": rows}


def add_native_chart(slide: Any, item: dict[str, Any], box: tuple[int, int, int, int]) -> tuple[Any, dict[str, Any]]:
    left, top, width, height = box
    categories = item.get("categories")
    series = item.get("series")
    if not isinstance(categories, list) or len(categories) < 1 or not isinstance(series, list) or not series:
        raise ValueError("Native chart requires categories and at least one series")
    data = CategoryChartData()
    data.categories = [str(value) for value in categories]
    for dataset in series:
        if not isinstance(dataset, dict) or not isinstance(dataset.get("values"), list) or len(dataset["values"]) != len(categories):
            raise ValueError("Each chart series must have one value per category")
        values = dataset["values"]
        if not all(isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) for value in values):
            raise ValueError("Chart values must be finite source-supported numbers")
        data.add_series(str(dataset.get("name", "Series")), values)
    chart_types = {
        "line": XL_CHART_TYPE.LINE,
        "column": XL_CHART_TYPE.COLUMN_CLUSTERED,
        "bar": XL_CHART_TYPE.BAR_CLUSTERED,
        "pie": XL_CHART_TYPE.PIE,
    }
    chart_type_name = str(item.get("chart_type", "line")).lower()
    if chart_type_name not in chart_types:
        raise ValueError(f"Unsupported native chart_type {chart_type_name!r}")
    frame = slide.shapes.add_chart(chart_types[chart_type_name], left, top, width, height, data)
    chart = frame.chart
    chart.has_legend = bool(item.get("show_legend", len(series) > 1))
    if chart.has_legend:
        chart.legend.position = XL_LEGEND_POSITION.BOTTOM
        chart.legend.include_in_layout = False
    try:
        chart.font.size = Pt(float(item.get("font_pt", 12)))
    except Exception:
        pass
    return frame, {"kind": "chart", "chart_type": chart_type_name, "categories": categories, "series": series}


def set_notes(slide: Any, text: str) -> None:
    notes_frame = slide.notes_slide.notes_text_frame
    if notes_frame is None:
        raise ValueError("The selected presentation notes layout is not writable.")
    notes_frame.text = text


def slide_title(slide: Any) -> str:
    title = find_title(slide)
    if title is None:
        title = next((shape for shape in slide.shapes if shape.name.startswith("Title-") and getattr(shape, "has_text_frame", False)), None)
    return title.text.strip() if title is not None and title.has_text_frame else ""


def get_notes(slide: Any) -> str:
    try:
        return slide.notes_slide.notes_text_frame.text
    except Exception:
        return ""


def delete_original_slides(prs: Any, original_snapshot: list[dict[str, Any]], keep_slide_ids: set[int], reason: str) -> list[dict[str, Any]]:
    by_id = {record["slide_id"]: record for record in original_snapshot}
    removed = []
    for slide_id in list(prs.slides._sldIdLst):
        numeric_id = int(slide_id.id)
        if numeric_id not in by_id or numeric_id in keep_slide_ids:
            continue  # Never delete pages newly added by this build.
        relationship_id = slide_id.rId
        prs.part.drop_rel(relationship_id)
        prs.slides._sldIdLst.remove(slide_id)
        record = by_id.get(numeric_id, {"slide_id": numeric_id})
        removed.append({**record, "reason": reason})
    return removed


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spec", type=Path, required=True)
    base = parser.add_mutually_exclusive_group(required=True)
    base.add_argument("--template", type=Path)
    base.add_argument("--starting-deck", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--report-dir", type=Path, required=True)
    parser.add_argument("--allow-slide-count-mismatch", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    spec_path = args.spec.resolve()
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    if spec.get("example_only"):
        raise SystemExit("Refusing to build an example-only specification; replace it with actual case content.")
    base_path = (args.template or args.starting_deck).resolve()
    output_path = args.output.resolve()
    if not base_path.is_file():
        raise SystemExit(f"Base presentation not found: {base_path}")
    if base_path == output_path:
        raise SystemExit("Output must not overwrite the immutable template/starting deck.")
    if not isinstance(spec.get("slides"), list):
        raise SystemExit("Specification must contain a slides array.")

    prs = Presentation(str(base_path))
    original_snapshot = [
        {"source_slide": index, "slide_id": slide.slide_id, "title": slide_title(slide), "layout": slide.slide_layout.name}
        for index, slide in enumerate(prs.slides, start=1)
    ]
    originals = {index: slide for index, slide in enumerate(prs.slides, start=1)}
    warnings: list[str] = []
    errors: list[str] = []
    substitutions: list[dict[str, Any]] = []
    changes: list[dict[str, Any]] = []
    evidence_slides: list[dict[str, Any]] = []
    touched_original_ids: set[int] = set()
    explicit_delete_ids: set[int] = set()
    used_source_numbers: Counter[int] = Counter()
    desired_slide_ids: list[int] = []
    has_source_mapping = False
    report_dir = args.report_dir.resolve()
    spec_dir = spec_path.parent
    page_keys = [slide_key(page, position) for position, page in enumerate(spec["slides"], start=1) if isinstance(page, dict)]
    known_page_keys = set(page_keys)
    duplicate_page_keys = sorted(key for key, count in Counter(page_keys).items() if key and count > 1)
    if duplicate_page_keys:
        errors.append(f"Slide ids must be non-empty and unique: {duplicate_page_keys}")
    slide_titles = {
        slide_key(page, position): str(page.get("title", ""))
        for position, page in enumerate(spec["slides"], start=1)
        if isinstance(page, dict)
    }

    for position, page in enumerate(spec["slides"], start=1):
        if not isinstance(page, dict):
            errors.append(f"Spec slide {position} is not an object")
            continue
        page_key = slide_key(page, position)
        if "id" in page and (not isinstance(page.get("id"), str) or not page.get("id", "").strip()):
            errors.append(f"Slide {position}: id must be a non-empty string when supplied")
        for beat_error in beat_schema_errors(page):
            errors.append(f"Slide {position} ({page_key}): {beat_error}")
        declared_visual_ids = [item.get("id") for kind in ("figures", "tables", "charts") for item in (page.get(kind, []) or []) if isinstance(item, dict) and item.get("id") is not None]
        if any(not isinstance(value, str) or not value.strip() for value in declared_visual_ids):
            errors.append(f"Slide {position}: visual id values must be non-empty strings")
        visual_keys = {value.strip() for value in declared_visual_ids if isinstance(value, str)}
        if len(visual_keys) != len(declared_visual_ids):
            errors.append(f"Slide {position}: visual ids must be unique within the slide")
        for beat in page.get("notes_beats", []) or []:
            if not isinstance(beat, dict):
                continue
            unknown_visuals = sorted({value for value in beat.get("visual_ids", []) if isinstance(value, str)} - visual_keys) if isinstance(beat.get("visual_ids", []), list) else []
            if unknown_visuals:
                errors.append(f"Slide {position}: beat {beat.get('beat_id')} references visuals absent from this slide: {unknown_visuals}")
            transition = beat.get("transition_to")
            if isinstance(transition, str) and transition.strip() and transition.strip() not in known_page_keys:
                errors.append(f"Slide {position}: beat {beat.get('beat_id')} has dangling transition_to={transition!r}")
        action = page.get("action", "edit" if page.get("source_slide") is not None else "append")
        source_number = page.get("source_slide")
        if source_number is not None and args.template:
            errors.append(f"Spec slide {position}: source_slide is only valid with --starting-deck")
            continue
        if source_number is not None:
            has_source_mapping = True
            if not isinstance(source_number, int) or source_number not in originals:
                errors.append(f"Spec slide {position}: invalid source_slide {source_number!r}")
                continue
            used_source_numbers[source_number] += 1
            slide = originals[source_number]
            if action == "delete":
                explicit_delete_ids.add(slide.slide_id)
                changes.append({"position": position, "action": "delete", "source_slide": source_number, "title": slide_title(slide)})
                continue
            touched_original_ids.add(slide.slide_id)
            layout = slide.slide_layout
        elif args.starting_deck and action == "keep":
            errors.append(f"Spec slide {position}: keep requires source_slide")
            continue
        else:
            layout = resolve_layout(prs, page.get("layout", spec.get("default_layout")), warnings, substitutions, position)
            slide = prs.slides.add_slide(layout)
            changes.append({"position": position, "action": "append_from_layout", "layout": layout_identity(prs, layout)})

        previous_notes = get_notes(slide) if source_number is not None else ""
        if source_number is not None and (action == "replace" or page.get("replace_content", False)):
            previous_notes = replace_slide_content(slide, page, position, changes)
        for shape_id in page.get("remove_shape_ids", []):
            match = next((shape for shape in slide.shapes if shape.shape_id == shape_id), None)
            if match is None:
                warnings.append(f"Slide {position}: requested shape id {shape_id} not found")
            else:
                name = match.name
                remove_shape(match)
                changes.append({"position": position, "action": "remove_shape", "shape_id": shape_id, "name": name})
        for shape_name in page.get("remove_shape_names", []):
            matches = [shape for shape in slide.shapes if shape.name == shape_name]
            if not matches:
                warnings.append(f"Slide {position}: requested shape name {shape_name!r} not found")
            for match in matches:
                remove_shape(match)
                changes.append({"position": position, "action": "remove_shape", "shape_id": match.shape_id, "name": shape_name})

        title_text = str(page.get("title", ""))
        title = find_title(slide)
        if title_text:
            if title is None:
                title = add_textbox(slide, Inches(0.55), Inches(0.28), prs.slide_width - Inches(1.1), Inches(0.65), title_text, float(page.get("title_font_pt", 30)), True)
                title.name = f"Title-{position:02d}"
                warnings.append(f"Slide {position}: no title placeholder; added editable title textbox")
                substitutions.append({"slide": position, "requested": "title placeholder", "used": "editable textbox"})
            else:
                set_plain_text(title, title_text, page.get("title_font_pt"))
            if page.get("title_color"):
                set_text_color(title, str(page["title_color"]))
            set_alt_text(title, title_text)
        subtitle_text = str(page.get("subtitle", ""))
        if subtitle_text:
            subtitle = find_placeholder(slide, {PP_PLACEHOLDER.SUBTITLE})
            if subtitle is not None:
                set_plain_text(subtitle, subtitle_text, page.get("subtitle_font_pt"))
                if page.get("subtitle_color"):
                    set_text_color(subtitle, str(page["subtitle_color"]))
            else:
                top = title.top + title.height + Inches(0.05) if title is not None else Inches(1.0)
                add_textbox(slide, Inches(0.65), top, prs.slide_width - Inches(1.3), Inches(0.5), subtitle_text, float(page.get("subtitle_font_pt", 18)))
                substitutions.append({"slide": position, "requested": "subtitle placeholder", "used": "editable textbox"})

        bullets = normalize_bullets(page.get("bullets", []))
        body = find_body(slide, int(page.get("body_placeholder_index", 0)))
        takeaway = page.get("takeaway")
        takeaway_text = takeaway.get("text", "") if isinstance(takeaway, dict) else str(takeaway or "")
        takeaway_height = 0
        if takeaway_text:
            left, top, width, height = content_region(slide, prs, body)
            takeaway_height = min(Inches(0.62), max(Inches(0.42), height // 5))
            takeaway_shape = add_textbox(slide, left, top, width, takeaway_height, takeaway_text, float(page.get("takeaway_font_pt", 18)), True)
            takeaway_shape.name = f"Takeaway-{position:02d}"
            if takeaway_shape.fill is not None:
                # Theme inheritance remains intact; the fill is intentionally left unset.
                pass

        left, top, width, height = content_region(slide, prs, body, takeaway_height)
        figures = [dict(figure) for figure in (page.get("figures", []) or [])]
        for table in page.get("tables", []) or []:
            figures.append({**dict(table), "kind": "table"})
        for chart in page.get("charts", []) or []:
            figures.append({**dict(chart), "kind": "chart"})
        mode = page.get("layout_mode", "text_figure" if figures and bullets else "figure" if figures else "text")
        allowed_modes = {"text", "figure", "text_figure", "two_figures", "takeaway"}
        if mode not in allowed_modes:
            errors.append(f"Slide {position}: unknown layout_mode {mode!r}; falling back to content-derived layout")
            mode = "text_figure" if figures and bullets else "figure" if figures else "text"
        if figures and mode == "text":
            errors.append(f"Slide {position}: {len(figures)} figure(s) cannot be placed because layout_mode is 'text'")
        if bullets and mode in {"figure"}:
            errors.append(f"Slide {position}: bullets cannot be placed because layout_mode is 'figure'")
        text_box = (left, top, width, height)
        figure_box = None
        if figures and bullets and mode in {"text_figure", "two_figures", "takeaway"}:
            text_ratio = float(page.get("text_width_ratio", 0.42))
            text_ratio = min(0.65, max(0.25, text_ratio))
            text_width = int(width * text_ratio)
            gap = Inches(0.22)
            text_box = (left, top, text_width, height)
            figure_box = (left + text_width + gap, top, width - text_width - gap, height)
        elif figures:
            figure_box = (left, top, width, height)
            text_box = None

        font_fit = True
        if text_box and bullets:
            if body is None:
                body = slide.shapes.add_textbox(*text_box)
                body.name = f"Body-{position:02d}"
                substitutions.append({"slide": position, "requested": "body placeholder", "used": "editable textbox"})
            else:
                body.left, body.top, body.width, body.height = text_box
            requested_size = float(page.get("body_font_pt", spec.get("default_body_font_pt", 20)))
            minimum_size = float(page.get("min_body_font_pt", spec.get("min_body_font_pt", 16)))
            font_size, font_fit = choose_font_size(bullets, text_box[2] / 914400, text_box[3] / 914400, requested_size, minimum_size)
            fill_text_frame(body, bullets, font_size)
            if not font_fit:
                errors.append(f"Slide {position}: unresolved text overflow at minimum {minimum_size:g} pt; shorten or rebalance content")
        elif body is not None and page.get("clear_body", False) and getattr(body, "has_text_frame", False):
            body.text_frame.clear()

        figure_records = []
        if figure_box and figures:
            columns = 1 if len(figures) == 1 else 2
            rows = math.ceil(len(figures) / columns)
            gap = Inches(0.16)
            cell_width = int((figure_box[2] - gap * (columns - 1)) / columns)
            cell_height = int((figure_box[3] - gap * (rows - 1)) / rows)
            for figure_index, figure in enumerate(figures):
                column = figure_index % columns
                row = figure_index // columns
                cell_left = figure_box[0] + column * (cell_width + gap)
                cell_top = figure_box[1] + row * (cell_height + gap)
                caption = str(figure.get("caption", ""))
                caption_height = Inches(0.38) if caption else 0
                kind = figure.get("kind", "figure")
                figure_record = {
                    "id": figure.get("id"),
                    "kind": kind,
                    "caption": caption,
                    "source": figure.get("source"),
                    "fit": figure.get("fit", "contain") if kind == "figure" else None,
                    "native_visual_review": figure.get("native_visual_review"),
                    "data_points": figure.get("data_points", []),
                }
                requested_height = figure.get("height_in")
                try:
                    visual_box = (cell_left, cell_top, cell_width, max(Inches(0.35), cell_height - caption_height))
                    if requested_height is not None:
                        requested = float(requested_height)
                        if not math.isfinite(requested) or requested <= 0:
                            raise ValueError("height_in must be a finite positive number")
                        height = min(visual_box[3], Inches(requested))
                        alignment = str(figure.get("vertical_align", "center"))
                        if alignment not in {"top", "center"}:
                            raise ValueError("vertical_align must be top or center")
                        top = cell_top if alignment == "top" else cell_top + (visual_box[3] - height) // 2
                        visual_box = (cell_left, top, cell_width, height)
                    if kind == "table":
                        visual_shape, visual_data = add_native_table(slide, figure, visual_box)
                        figure_record.update(visual_data)
                    elif kind == "chart":
                        visual_shape, visual_data = add_native_chart(slide, figure, visual_box)
                        figure_record.update(visual_data)
                    elif kind == "figure":
                        figure_path = Path(figure.get("path", ""))
                        if not figure_path.is_absolute():
                            figure_path = spec_dir / figure_path
                        figure_path = figure_path.resolve()
                        if not figure_path.is_file():
                            raise FileNotFoundError(f"Figure not found: {figure_path}")
                        visual_shape = add_figure_contain(
                            slide,
                            figure_path,
                            visual_box,
                            figure.get("fit", "contain"),
                            figure.get("alt_text") or caption,
                        )
                        figure_record.update({"path": str(figure_path), "sha256": sha256_file(figure_path)})
                    else:
                        raise ValueError(f"Unsupported visual kind {kind!r}")
                    figure_record.update({"shape_id": visual_shape.shape_id, "status": "inserted"})
                    if caption:
                        caption_top = cell_top + cell_height - caption_height
                        if requested_height is not None:
                            caption_top = visual_box[1] + visual_box[3] + Inches(0.03)
                        caption_shape = add_textbox(slide, cell_left, caption_top, cell_width, caption_height, caption, float(figure.get("caption_font_pt", 11)))
                        caption_shape.name = f"FigureCaption-{position:02d}-{figure_index + 1:02d}"
                        caption_shape.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER
                except Exception as exc:
                    figure_record.update({"status": "failed", "error": f"{type(exc).__name__}: {exc}"})
                    errors.append(f"Slide {position} figure {figure_index + 1}: {exc}")
                figure_records.append(figure_record)

        raw_notes = page.get("notes", "")
        if not isinstance(raw_notes, str):
            errors.append(f"Slide {position}: notes must be a string")
            notes = ""
        else:
            notes = raw_notes
        evidence = page.get("evidence", []) or []
        uncertainties = page.get("uncertainties", []) or []
        compiled_notes, duration = compile_speaker_notes(page, slide_titles, previous_notes)
        try:
            if compiled_notes:
                set_notes(slide, compiled_notes)
            elif source_number is not None and previous_notes and not page.get("preserve_source_notes", True):
                set_notes(slide, "")
        except Exception as exc:
            errors.append(f"Slide {position}: notes could not be written: {exc}")

        if bullets and not evidence:
            warnings.append(f"Slide {position}: bullets present but no evidence entries; verify whether claims are navigational only")
        claim_ids = {claim_id for item in bullets for claim_id in item.get("claim_ids", [])}
        for beat in page.get("notes_beats", []) or []:
            if isinstance(beat, dict) and isinstance(beat.get("claim_ids"), list):
                claim_ids.update(value for value in beat["claim_ids"] if isinstance(value, str))
        takeaway_claim_ids = takeaway.get("claim_ids", []) if isinstance(takeaway, dict) else []
        if not isinstance(takeaway_claim_ids, list) or any(not isinstance(value, str) or not value.strip() for value in takeaway_claim_ids):
            errors.append(f"Slide {position}: takeaway claim_ids must be an array of non-empty strings")
            takeaway_claim_ids = []
        claim_ids.update(takeaway_claim_ids)
        evidence_ids = {str(item.get("claim_id")) for item in evidence if isinstance(item, dict)}
        missing_evidence = sorted(claim_ids - evidence_ids)
        if missing_evidence:
            errors.append(f"Slide {position}: claim IDs without evidence: {missing_evidence}")
        desired_slide_ids.append(slide.slide_id)
        evidence_slides.append(
            {
                "id": page_key,
                "position_at_build": position,
                "slide_id": slide.slide_id,
                "source_slide": source_number,
                "title": title_text or slide_title(slide),
                "layout": layout_identity(prs, layout),
                "takeaway": takeaway_text or None,
                "takeaway_claim_ids": takeaway_claim_ids,
                "bullets": bullets,
                "mapped_existing_text": page.get("mapped_existing_text", []),
                "figures": figure_records,
                "evidence": evidence,
                "uncertainties": uncertainties,
                "duration_sec": duration,
                "notes": notes,
                "notes_beats": page.get("notes_beats", []),
                "notes_compilation": "academic-beats-v1" if page.get("notes_beats") else "legacy-notes-v1",
                "actual_notes_sha256": hashlib.sha256(get_notes(slide).encode("utf-8")).hexdigest(),
            }
        )

    duplicates = sorted(number for number, count in used_source_numbers.items() if count > 1)
    if duplicates:
        errors.append(f"Source slides mapped more than once: {duplicates}")
    removed = []
    original_ids = {record["slide_id"] for record in original_snapshot}
    if args.template and not spec.get("preserve_template_slides", False):
        removed = delete_original_slides(prs, original_snapshot, set(), "template example slides excluded from new deck")
    elif args.starting_deck and spec.get("prune_unspecified", False):
        keep = touched_original_ids - explicit_delete_ids
        removed = delete_original_slides(prs, original_snapshot, keep, "prune_unspecified=true")
    elif explicit_delete_ids:
        keep = original_ids - explicit_delete_ids
        removed = delete_original_slides(prs, original_snapshot, keep, "explicit action=delete")
    if removed:
        changes.append({"action": "remove_original_slides", "slides": removed})

    if args.starting_deck and has_source_mapping and desired_slide_ids:
        current_elements = list(prs.slides._sldIdLst)
        by_id = {int(element.id): element for element in current_elements}
        desired_set = set(desired_slide_ids)
        ordered_elements = [by_id[slide_id] for slide_id in desired_slide_ids if slide_id in by_id]
        ordered_elements.extend(element for element in current_elements if int(element.id) not in desired_set)
        for element in current_elements:
            prs.slides._sldIdLst.remove(element)
        for element in ordered_elements:
            prs.slides._sldIdLst.append(element)
        changes.append({"action": "reorder_slides", "specified_slide_ids_in_output_order": desired_slide_ids, "unspecified_originals": "retained after specified slides"})

    # Match evidence to the final package order, including any retained original pages.
    source_by_id = {record["slide_id"]: record["source_slide"] for record in original_snapshot}
    evidence_by_id = {record["slide_id"]: record for record in evidence_slides}
    final_evidence = []
    for output_number, slide in enumerate(prs.slides, start=1):
        record = evidence_by_id.get(slide.slide_id)
        if record is None:
            record = {
                "position_at_build": None,
                "slide_id": slide.slide_id,
                "source_slide": source_by_id.get(slide.slide_id),
                "title": slide_title(slide),
                "layout": layout_identity(prs, slide.slide_layout),
                "takeaway": None,
                "bullets": [],
                "figures": [],
                "evidence": [],
                "uncertainties": ["This retained source slide was not specified; its scientific evidence still requires review."],
                "duration_sec": None,
                "notes": get_notes(slide),
                "mapping_status": "retained_unspecified_source_slide",
            }
            warnings.append(f"Output slide {output_number}: retained source page was unspecified and needs evidence review")
        record["source_slide"] = record.get("source_slide") or source_by_id.get(slide.slide_id)
        record["output_slide"] = output_number
        final_evidence.append(record)
    evidence_slides = final_evidence

    expected = spec.get("slide_count")
    actual = len(prs.slides)
    if expected is not None and actual != expected:
        errors.append(f"Slide count mismatch: expected {expected}, got {actual}")
    if not evidence_slides and spec["slides"]:
        errors.append("No slides were built from a non-empty specification")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(output_path))
    evidence_document = {
        "schema_version": "1.0",
        "example_only": False,
        "case_id": spec.get("case_id"),
        "source_deck": {"path": str(base_path), "sha256": sha256_file(base_path), "role": "starting_deck" if args.starting_deck else "template"},
        "target_template": {"path": str(base_path), "sha256": sha256_file(base_path), "role": "starting_deck_provides_target_template" if args.starting_deck and not args.template else "target_template"},
        "output_deck": {"path": str(output_path), "sha256": sha256_file(output_path)},
        "slide_count": actual,
        "story": spec.get("story"),
        "slides": evidence_slides,
        "uncertainties": spec.get("uncertainties", []),
        "generated_utc": utc_now(),
        "note": "Evidence entries are supplied from the current case by the Agent; this file does not independently prove claim correctness.",
    }
    report = {
        "schema_version": "1.0",
        "case_id": spec.get("case_id"),
        "status": "partial" if errors else "success",
        "started_from": str(base_path),
        "base_sha256": sha256_file(base_path),
        "base_role": "starting_deck" if args.starting_deck else "template",
        "output": str(output_path),
        "output_sha256": sha256_file(output_path),
        "python_pptx_version": pptx.__version__,
        "expected_slide_count": expected,
        "actual_slide_count": actual,
        "original_slides": original_snapshot,
        "substitutions": substitutions,
        "warnings": warnings,
        "errors": errors,
        "changes": changes,
        "removed_original_slides": removed,
        "created_utc": utc_now(),
        "visual_review": {"status": "required", "reason": "Build success does not inspect rendered slides."},
    }
    dump_json(report_dir / "evidence_map.json", evidence_document)
    dump_json(report_dir / "build_report.json", report)
    markdown = ["# Slide evidence map", "", f"Case: `{spec.get('case_id')}`", ""]
    for page in evidence_slides:
        markdown.extend([f"## Slide {page['output_slide']}: {page['title']}", ""])
        if page["takeaway"]:
            markdown.extend([f"Takeaway: {page['takeaway']}", ""])
        for figure in page["figures"]:
            visual_label = figure.get("caption") or figure.get("path") or f"native {figure.get('kind', 'figure')}"
            markdown.append(f"- Visual: {visual_label} — `{figure['status']}`")
            if figure.get("source"):
                markdown.append(f"  - Source: `{json.dumps(figure['source'], ensure_ascii=False)}`")
        for item in page["evidence"]:
            location = f"{item.get('source_file', 'unknown')}, PDF page {item.get('page', 'unknown')}"
            if item.get("section"):
                location += f", {item['section']}"
            if item.get("figure"):
                location += f", {item['figure']}"
            markdown.append(f"- `{item.get('claim_id', 'unlabelled')}` {item.get('claim', '')} — {location}")
            if item.get("quote"):
                markdown.append(f"  - Support: “{item['quote']}”")
        for uncertainty in page["uncertainties"]:
            markdown.append(f"- Uncertainty: {uncertainty}")
        if not page["evidence"] and not page["figures"]:
            markdown.append("- No scientific evidence entries; confirm this is a title/navigation slide or resolve the omission.")
        markdown.append("")
    (report_dir / "evidence_map.md").write_text("\n".join(markdown), encoding="utf-8")
    print(json.dumps({"output": str(output_path), "status": report["status"], "slides": actual, "warnings": len(warnings), "errors": len(errors)}, ensure_ascii=False))
    if errors and (expected is not None and actual != expected) and not args.allow_slide_count_mismatch:
        return 2
    return 2 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
