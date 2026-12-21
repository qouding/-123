#!/usr/bin/env python3
"""Build an editable PPTX from a claim/evidence specification."""
from __future__ import annotations

import argparse
import copy
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE, MSO_SHAPE_TYPE, PP_PLACEHOLDER
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Inches, Pt

from deck_tools import (
    auto_positions,
    dump_json,
    load_json,
    notes_text,
    planned_slide_numbers,
    sha256_file,
    source_label,
    validate_spec,
    visible_text,
)


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spec", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--template")
    parser.add_argument("--starting-deck")
    parser.add_argument("--mode", choices=("new", "adapt"), default="new")
    parser.add_argument("--validate-only", action="store_true")
    return parser.parse_args()


def rgb(value: str | None, fallback: str) -> RGBColor:
    text = (value or fallback).lstrip("#")
    if len(text) != 6:
        raise ValueError(f"Invalid RGB color: {value}")
    return RGBColor.from_string(text.upper())


def set_run_font(run: Any, size: float | None, family: str | None, color: RGBColor | None = None, bold: bool | None = None) -> None:
    if size is not None:
        run.font.size = Pt(size)
    if family:
        run.font.name = family
    if color is not None:
        run.font.color.rgb = color
    if bold is not None:
        run.font.bold = bold


def style_text_frame(frame: Any, size: float, family: str | None, color: RGBColor, bold: bool | None = None) -> None:
    for paragraph in frame.paragraphs:
        paragraph.space_after = Pt(5)
        paragraph.line_spacing = 1.05
        for run in paragraph.runs:
            set_run_font(run, size, family, color, bold)


def make_bullet(paragraph: Any) -> None:
    props = paragraph._p.get_or_add_pPr()
    for tag in ("a:buNone", "a:buChar", "a:buAutoNum"):
        for element in list(props.findall(tag, props.nsmap)):
            props.remove(element)
    props.set("marL", str(228600 + paragraph.level * 228600))
    props.set("indent", str(-171450))
    bullet = OxmlElement("a:buChar")
    bullet.set("char", "•")
    props.append(bullet)


def set_alt_text(shape: Any, text: str) -> None:
    if not text:
        return
    nodes = shape._element.xpath(".//p:cNvPr")
    if nodes:
        nodes[0].set("descr", text)


def remove_shape(shape: Any) -> None:
    element = shape._element
    element.getparent().remove(element)


def clear_for_adaptation(slide: Any, clear_content: bool) -> None:
    preserved_types = {
        PP_PLACEHOLDER.TITLE,
        PP_PLACEHOLDER.CENTER_TITLE,
        PP_PLACEHOLDER.FOOTER,
        PP_PLACEHOLDER.DATE,
        PP_PLACEHOLDER.SLIDE_NUMBER,
    }
    for shape in list(slide.shapes):
        generated = shape.name.startswith("EG_")
        removable_content = False
        if clear_content:
            if shape.is_placeholder:
                removable_content = shape.placeholder_format.type not in preserved_types
            elif shape.shape_type != MSO_SHAPE_TYPE.PICTURE:
                removable_content = True
        if generated or removable_content:
            remove_shape(shape)


def select_layout(prs: Presentation, requested: Any, slide_index: int) -> Any:
    layouts = list(prs.slide_layouts)
    if isinstance(requested, int) or (isinstance(requested, str) and requested.isdigit()):
        index = int(requested)
        if 0 <= index < len(layouts):
            return layouts[index]
        raise ValueError(f"Layout index {index} unavailable; deck has {len(layouts)} layouts")
    if requested:
        matches = [layout for layout in layouts if layout.name.casefold() == str(requested).casefold()]
        if not matches:
            matches = [layout for layout in layouts if str(requested).casefold() in layout.name.casefold()]
        if not matches:
            raise ValueError(f"Layout {requested!r} unavailable. Choices: {[layout.name for layout in layouts]}")
        return matches[0]
    preferred = "Title Slide" if slide_index == 0 else "Title and Content"
    for layout in layouts:
        if layout.name.casefold() == preferred.casefold():
            return layout
    return layouts[min(1, len(layouts) - 1)]


def set_title(slide: Any, title: str, theme: dict[str, Any], position: dict[str, float]) -> None:
    title_shape = slide.shapes.title
    inherited = title_shape is not None
    if title_shape is None:
        title_shape = slide.shapes.add_textbox(Inches(0.62), Inches(0.35), Inches(position["slide_width"] - 1.24), Inches(0.78))
        title_shape.name = "EG_Title"
    title_shape.text_frame.clear()
    title_shape.text_frame.word_wrap = True
    title_shape.text_frame.auto_size = MSO_AUTO_SIZE.NONE
    paragraph = title_shape.text_frame.paragraphs[0]
    paragraph.text = title
    size_value = theme.get("title_font_size", None if inherited else 28)
    size = float(size_value) if size_value is not None else None
    family = theme.get("font_family")
    color_value = theme.get("title_color")
    color = rgb(color_value, "17365D") if color_value or not inherited else None
    bold = theme.get("title_bold", None if inherited else True)
    for run in paragraph.runs:
        set_run_font(run, size, family, color, bold)


def find_body_placeholder(slide: Any) -> Any | None:
    excluded = {
        PP_PLACEHOLDER.TITLE,
        PP_PLACEHOLDER.CENTER_TITLE,
        PP_PLACEHOLDER.FOOTER,
        PP_PLACEHOLDER.DATE,
        PP_PLACEHOLDER.SLIDE_NUMBER,
    }
    for placeholder in slide.placeholders:
        if placeholder.placeholder_format.type not in excluded and placeholder.has_text_frame:
            return placeholder
    return None


def add_text_block(slide: Any, block: dict[str, Any], box: dict[str, float], theme: dict[str, Any], placeholder: Any | None) -> Any:
    kind = block["type"]
    using_placeholder = placeholder is not None and not any(key in block for key in ("x", "y", "w", "h"))
    if using_placeholder:
        shape = placeholder
        shape.text_frame.clear()
    else:
        shape = slide.shapes.add_textbox(Inches(box["x"]), Inches(box["y"]), Inches(box["w"]), Inches(box["h"]))
        shape.name = f"EG_{kind.title()}"
    frame = shape.text_frame
    frame.word_wrap = True
    frame.auto_size = MSO_AUTO_SIZE.NONE
    frame.vertical_anchor = MSO_ANCHOR.TOP
    frame.margin_left = frame.margin_right = Inches(0.04)
    frame.margin_top = frame.margin_bottom = Inches(0.03)
    size_value = block.get("font_size", theme.get("body_font_size", None if using_placeholder else 20))
    size = float(size_value) if size_value is not None else None
    family = block.get("font_family", theme.get("font_family"))
    color_value = block.get("color", theme.get("body_color"))
    color = rgb(color_value, "202124") if color_value or not using_placeholder else None
    if kind == "bullets":
        items = block.get("items", [])
        for index, item in enumerate(items):
            paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
            if isinstance(item, dict):
                paragraph.text = str(item.get("text", ""))
                paragraph.level = int(item.get("level", 0))
                item_size_value = item.get("font_size", size)
                item_size = float(item_size_value) if item_size_value is not None else None
            else:
                paragraph.text = str(item)
                paragraph.level = 0
                item_size = size
            make_bullet(paragraph)
            paragraph.space_after = Pt(float(block.get("spacing", 7)))
            for run in paragraph.runs:
                set_run_font(run, item_size, family, color)
    else:
        paragraph = frame.paragraphs[0]
        paragraph.text = str(block.get("text", ""))
        paragraph.alignment = PP_ALIGN.LEFT
        for run in paragraph.runs:
            set_run_font(run, size, family, color)
    return shape


def add_callout(slide: Any, block: dict[str, Any], box: dict[str, float], theme: dict[str, Any]) -> Any:
    shape = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(box["x"]), Inches(box["y"]), Inches(box["w"]), Inches(box["h"]))
    shape.name = "EG_Callout"
    accent = rgb(block.get("fill", theme.get("accent_color")), "DCE6F1")
    shape.fill.solid()
    shape.fill.fore_color.rgb = accent
    shape.line.color.rgb = rgb(block.get("line", theme.get("accent_color")), "2E75B6")
    shape.line.width = Pt(1)
    frame = shape.text_frame
    frame.clear()
    frame.word_wrap = True
    frame.auto_size = MSO_AUTO_SIZE.NONE
    frame.margin_left = frame.margin_right = Inches(0.15)
    frame.margin_top = frame.margin_bottom = Inches(0.1)
    frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    paragraph = frame.paragraphs[0]
    paragraph.text = str(block.get("text", ""))
    paragraph.alignment = PP_ALIGN.LEFT
    for run in paragraph.runs:
        set_run_font(run, float(block.get("font_size", theme.get("body_font_size", 20))), theme.get("font_family"), rgb(theme.get("body_color"), "17365D"), bool(block.get("bold", True)))
    return shape


def add_image(slide: Any, block: dict[str, Any], box: dict[str, float], base: Path) -> Any:
    path = Path(block["path"])
    if not path.is_absolute():
        path = base / path
    caption = str(block.get("caption", ""))
    caption_height = 0.35 if caption else 0.0
    target_h = max(0.2, box["h"] - caption_height)
    with Image.open(path) as image:
        native_w, native_h = image.size
    scale = min(box["w"] / native_w, target_h / native_h)
    width, height = native_w * scale, native_h * scale
    left = box["x"] + (box["w"] - width) / 2
    top = box["y"] + (target_h - height) / 2
    picture = slide.shapes.add_picture(str(path), Inches(left), Inches(top), Inches(width), Inches(height))
    picture.name = "EG_SourceImage"
    set_alt_text(picture, str(block.get("alt_text", caption or path.name)))
    if caption:
        caption_box = slide.shapes.add_textbox(Inches(box["x"]), Inches(box["y"] + target_h), Inches(box["w"]), Inches(caption_height))
        caption_box.name = "EG_ImageCaption"
        frame = caption_box.text_frame
        frame.clear()
        frame.word_wrap = True
        paragraph = frame.paragraphs[0]
        paragraph.text = caption
        paragraph.alignment = PP_ALIGN.CENTER
        for run in paragraph.runs:
            set_run_font(run, float(block.get("caption_font_size", 11)), None, rgb(None, "4A4A4A"))
    return picture


def add_table(slide: Any, block: dict[str, Any], box: dict[str, float], theme: dict[str, Any]) -> Any:
    columns = [str(item) for item in block.get("columns", [])]
    rows = block.get("rows", [])
    table_height = min(box["h"], float(block.get("row_height", 0.48)) * (len(rows) + 1))
    shape = slide.shapes.add_table(len(rows) + 1, len(columns), Inches(box["x"]), Inches(box["y"]), Inches(box["w"]), Inches(table_height))
    shape.name = "EG_Table"
    table = shape.table
    widths = block.get("col_widths")
    if widths and len(widths) == len(columns):
        total = float(sum(widths))
        for index, value in enumerate(widths):
            table.columns[index].width = Inches(box["w"] * float(value) / total)
    size = float(block.get("font_size", theme.get("table_font_size", 14)))
    family = theme.get("font_family")
    for row_index in range(len(rows) + 1):
        values = columns if row_index == 0 else rows[row_index - 1]
        for column_index, value in enumerate(values):
            cell = table.cell(row_index, column_index)
            cell.text = str(value)
            cell.margin_left = cell.margin_right = Inches(0.05)
            cell.margin_top = cell.margin_bottom = Inches(0.03)
            cell.fill.solid()
            cell.fill.fore_color.rgb = rgb(theme.get("accent_color"), "2E75B6") if row_index == 0 else rgb(None, "F4F7FA" if row_index % 2 == 0 else "FFFFFF")
            for paragraph in cell.text_frame.paragraphs:
                for run in paragraph.runs:
                    set_run_font(run, size, family, rgb(None, "FFFFFF" if row_index == 0 else "202124"), row_index == 0)
    return shape


def add_source_footer(slide: Any, slide_spec: dict[str, Any], slide_width: float, slide_height: float, theme: dict[str, Any]) -> None:
    text = str(slide_spec.get("source_label") or source_label(slide_spec.get("evidence", [])))
    box = slide.shapes.add_textbox(Inches(0.62), Inches(slide_height - 0.43), Inches(slide_width - 1.24), Inches(0.27))
    box.name = "EG_EvidenceSource"
    frame = box.text_frame
    frame.clear()
    frame.word_wrap = True
    frame.margin_left = frame.margin_right = 0
    frame.margin_top = frame.margin_bottom = 0
    paragraph = frame.paragraphs[0]
    paragraph.text = text
    for run in paragraph.runs:
        set_run_font(run, float(theme.get("source_font_size", 10)), theme.get("font_family"), rgb(theme.get("source_color"), "5F6368"))


def set_notes(slide: Any, slide_spec: dict[str, Any], append: bool = False) -> None:
    evidence_lines = []
    for item in slide_spec.get("evidence", []):
        locator = item.get("label") or item.get("section") or item.get("equation") or item.get("locator") or "source span"
        evidence_lines.append(f"{item.get('evidence_id')}: {item.get('source_id')}, p. {item.get('page')}, {locator}")
    content = notes_text(slide_spec.get("notes")).strip()
    transition = str(slide_spec.get("transition", "")).strip()
    final = "SPEAKER NOTES\n" + content
    if transition:
        final += "\n\nTRANSITION\n" + transition
    if evidence_lines:
        final += "\n\nBACKUP EVIDENCE\n" + "\n".join(evidence_lines)
    frame = slide.notes_slide.notes_text_frame
    existing = frame.text.strip() if append else ""
    frame.text = (existing + "\n\n" + final) if existing else final


def main() -> int:
    args = arguments()
    spec_path = Path(args.spec).resolve()
    spec = load_json(spec_path)
    base = spec_path.parent
    if args.mode == "adapt" and not args.starting_deck:
        raise SystemExit("--starting-deck is required in adapt mode")
    if args.mode == "new" and args.starting_deck and not args.template:
        args.template = args.starting_deck
    source_path = args.starting_deck if args.mode == "adapt" else args.template
    prs = Presentation(source_path) if source_path else Presentation()
    existing_count = len(prs.slides) if args.mode == "adapt" else 0
    validation = validate_spec(spec, base, args.mode, existing_count)
    print("Specification validation")
    print("valid:", validation["valid"], "errors:", len(validation["errors"]), "warnings:", len(validation["warnings"]))
    for message in validation["errors"]:
        print("ERROR:", message)
    for message in validation["warnings"]:
        print("WARNING:", message)
    if not validation["valid"]:
        return 2
    if args.validate_only:
        return 0

    if args.mode == "new":
        while len(prs.slides):
            slide_id = prs.slides._sldIdLst[0]
            prs.part.drop_rel(slide_id.rId)
            del prs.slides._sldIdLst[0]
    theme = spec.get("theme", {})
    slide_width = prs.slide_width / 914400
    slide_height = prs.slide_height / 914400
    positions_context = {"slide_width": slide_width}
    output = Path(args.output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    evidence_slides = []
    provenance = []
    numbers = planned_slide_numbers(spec, existing_count)

    for index, slide_spec in enumerate(spec["slides"]):
        target = slide_spec.get("target_slide") if args.mode == "adapt" else None
        if target is not None:
            slide = prs.slides[int(target) - 1]
            clear_for_adaptation(slide, bool(slide_spec.get("clear_content", False)))
        else:
            layout = select_layout(prs, slide_spec.get("layout"), index)
            slide = prs.slides.add_slide(layout)
        set_title(slide, str(slide_spec["title"]), theme, positions_context)
        blocks = slide_spec["blocks"]
        body_guide = find_body_placeholder(slide)
        content_bounds = None
        if body_guide is not None:
            content_bounds = {"x": body_guide.left / 914400, "y": body_guide.top / 914400, "w": body_guide.width / 914400, "h": body_guide.height / 914400}
        automatic = auto_positions(blocks, slide_width, slide_height, content_bounds)
        used_placeholder = False
        for block_index, (block, auto) in enumerate(zip(blocks, automatic)):
            box = {key: float(block.get(key, auto[key])) for key in ("x", "y", "w", "h")}
            kind = block["type"]
            if kind in {"bullets", "text"}:
                placeholder = None
                if len(blocks) == 1 and block.get("use_placeholder", True) and not used_placeholder and not any(key in block for key in ("x", "y", "w", "h")):
                    placeholder = find_body_placeholder(slide)
                    used_placeholder = placeholder is not None
                add_text_block(slide, block, box, theme, placeholder)
            elif kind == "callout":
                add_callout(slide, block, box, theme)
            elif kind == "image":
                add_image(slide, block, box, base)
                provenance.append({
                    "slide_number": numbers[index],
                    "slide_id": slide_spec["id"],
                    "path": block["path"],
                    "alt_text": block.get("alt_text", ""),
                    "provenance": copy.deepcopy(block.get("provenance", {})),
                })
            elif kind == "table":
                add_table(slide, block, box, theme)
        add_source_footer(slide, slide_spec, slide_width, slide_height, theme)
        set_notes(slide, slide_spec, bool(slide_spec.get("append_notes", False)))
        evidence_slides.append({
            "slide_number": numbers[index],
            "slide_id": slide_spec["id"],
            "title": slide_spec["title"],
            "claim": slide_spec["claim"],
            "visible_text": visible_text(slide_spec),
            "evidence": slide_spec["evidence"],
            "transition": slide_spec.get("transition", ""),
            "numeric_exclusions": slide_spec.get("numeric_exclusions", []),
            "narrative_role": slide_spec.get("narrative_role", ""),
            "duration_sec": slide_spec.get("duration_sec"),
            "gold_standard": slide_spec.get("gold_standard", {}),
        })

    for record in spec.get("unchanged_slide_evidence", []) if args.mode == "adapt" else []:
        evidence_slides.append({
            "slide_number": int(record["slide_number"]),
            "slide_id": record.get("slide_id", f"existing-{record['slide_number']}"),
            "title": record["title"],
            "claim": record["claim"],
            "visible_text": record.get("visible_text", ""),
            "evidence": record["evidence"],
            "transition": record.get("transition", ""),
            "numeric_exclusions": record.get("numeric_exclusions", []),
            "unchanged": True,
            "gold_standard": record.get("gold_standard", {}),
        })
    evidence_slides.sort(key=lambda item: item["slide_number"])
    prs.core_properties.title = str(spec.get("title", "Evidence-grounded academic presentation"))
    prs.core_properties.subject = str(spec.get("throughline", ""))
    prs.core_properties.comments = "Generated from deck_spec.json; scientific verification status is recorded in evidence_map.json and result.json."
    prs.save(output)
    reopened = Presentation(output)
    evidence_map = {
        "schema_version": spec.get("schema_version"),
        "case_id": spec.get("case_id"),
        "mode": args.mode,
        "presentation": output.name,
        "slide_count": len(reopened.slides),
        "mapped_slide_numbers": [item["slide_number"] for item in evidence_slides],
        "source_documents": spec.get("source_documents", []),
        "slides": evidence_slides,
        "scientific_verification": "Requires the source audit recorded in run_record.json; structural mapping alone does not certify correctness.",
    }
    dump_json(output.parent / "evidence_map.json", evidence_map)
    dump_json(output.parent / "asset_provenance.json", {"assets": provenance})
    validation["output"] = str(output)
    validation["pptx_sha256"] = sha256_file(output)
    validation["generated_at_utc"] = datetime.now(timezone.utc).isoformat()
    dump_json(output.parent / "build_report.json", validation)
    run_record_path = output.parent / "run_record.json"
    if run_record_path.is_file():
        run_record = load_json(run_record_path)
        run_record.setdefault("first_deck_generated_at_utc", validation["generated_at_utc"])
        run_record.setdefault("deck_build_events", []).append({
            "timestamp_utc": validation["generated_at_utc"],
            "slide_count": len(reopened.slides),
            "mode": args.mode,
            "pptx_sha256": validation["pptx_sha256"],
        })
        run_record.setdefault("change_records", []).append({
            "operation": "build_deck",
            "timestamp_utc": validation["generated_at_utc"],
            "slide_count": len(reopened.slides),
            "mode": args.mode,
            "pptx_sha256": validation["pptx_sha256"],
        })
        dump_json(run_record_path, run_record)
    print(f"Wrote {output} with {len(reopened.slides)} slides and {validation['evidence_count']} evidence entries")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, FileNotFoundError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise SystemExit(2)
