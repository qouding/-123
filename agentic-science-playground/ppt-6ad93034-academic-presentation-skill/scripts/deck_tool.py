#!/usr/bin/env python3
"""Inspect, generate, locally edit, snapshot, and diff editable PPTX decks.

All scientific content comes from a caller-supplied JSON specification. The tool
never invents scientific content and never overwrites a starting deck.
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE, PP_PLACEHOLDER
from pptx.util import Inches, Pt


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def read_json(path: str | Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path: str | Path, value: Any) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def resolve_path(base: Path, value: str | None) -> Path | None:
    if not value:
        return None
    path = Path(value)
    return path.resolve() if path.is_absolute() else (base / path).resolve()


def inches(value: float) -> int:
    return int(Inches(float(value)))


def shape_text(shape: Any) -> str:
    return shape.text if getattr(shape, "has_text_frame", False) else ""


def font_record(run: Any) -> dict[str, Any]:
    font = run.font
    return {
        "name": font.name,
        "size_pt": round(font.size.pt, 2) if font.size is not None else None,
        "bold": font.bold,
        "italic": font.italic,
    }


def shape_record(shape: Any) -> dict[str, Any]:
    record: dict[str, Any] = {
        "shape_id": shape.shape_id,
        "name": shape.name,
        "shape_type": str(shape.shape_type),
        "xml_sha256": hashlib.sha256(shape._element.xml.encode("utf-8")).hexdigest(),
        "box_inches": {
            "left": round(shape.left / 914400, 4),
            "top": round(shape.top / 914400, 4),
            "width": round(shape.width / 914400, 4),
            "height": round(shape.height / 914400, 4),
        },
    }
    if shape.is_placeholder:
        record["placeholder_type"] = str(shape.placeholder_format.type)
        record["placeholder_idx"] = shape.placeholder_format.idx
    if getattr(shape, "has_text_frame", False):
        record["text"] = shape.text
        record["paragraphs"] = [
            {
                "text": paragraph.text,
                "level": paragraph.level,
                "runs": [{"text": run.text, "font": font_record(run)} for run in paragraph.runs],
            }
            for paragraph in shape.text_frame.paragraphs
        ]
    if getattr(shape, "has_table", False):
        record["table"] = [[cell.text for cell in row.cells] for row in shape.table.rows]
    if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
        record["children"] = [shape_record(child) for child in shape.shapes]
    if getattr(shape, "has_chart", False):
        record["chart_part_sha256"] = hashlib.sha256(shape.chart.part.blob).hexdigest()
    if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
        record["image_sha256"] = hashlib.sha256(shape.image.blob).hexdigest()
        record["crop"] = {
            "left": shape.crop_left,
            "right": shape.crop_right,
            "top": shape.crop_top,
            "bottom": shape.crop_bottom,
        }
    return record


def notes_text(slide: Any) -> str:
    try:
        frame = slide.notes_slide.notes_text_frame
        return frame.text if frame is not None else ""
    except (AttributeError, ValueError):
        return ""


def slide_record(slide: Any, number: int) -> dict[str, Any]:
    shapes = [shape_record(shape) for shape in slide.shapes]
    canonical = json.dumps(shapes, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return {
        "slide": number,
        "layout_name": slide.slide_layout.name,
        "notes": notes_text(slide),
        "shapes": shapes,
        "content_sha256": hashlib.sha256(canonical).hexdigest(),
    }


def presentation_record(deck_path: str | Path) -> dict[str, Any]:
    path = Path(deck_path).resolve()
    prs = Presentation(str(path))
    return {
        "deck_path": str(path),
        "deck_sha256": sha256_file(path),
        "captured_at": now_utc(),
        "slide_width_inches": round(prs.slide_width / 914400, 4),
        "slide_height_inches": round(prs.slide_height / 914400, 4),
        "slide_count": len(prs.slides),
        "slides": [slide_record(slide, index) for index, slide in enumerate(prs.slides, 1)],
    }


def inspect_deck(args: argparse.Namespace) -> None:
    prs = Presentation(str(Path(args.deck).resolve()))
    result = presentation_record(args.deck)
    result["layouts"] = []
    for index, layout in enumerate(prs.slide_layouts):
        result["layouts"].append(
            {
                "index": index,
                "name": layout.name,
                "placeholders": [
                    {
                        "shape_id": shape.shape_id,
                        "name": shape.name,
                        "placeholder_idx": shape.placeholder_format.idx,
                        "placeholder_type": str(shape.placeholder_format.type),
                        "box_inches": shape_record(shape)["box_inches"],
                    }
                    for shape in layout.placeholders
                ],
            }
        )
    write_json(args.output, result)


def remove_all_slides(prs: Any) -> None:
    slide_ids = prs.slides._sldIdLst  # python-pptx has no public delete API.
    for slide_id in list(slide_ids):
        prs.part.drop_rel(slide_id.rId)
        slide_ids.remove(slide_id)


def choose_layout(prs: Any, spec: dict[str, Any]) -> Any:
    layout_spec = spec.get("layout", {})
    if isinstance(layout_spec, int):
        layout_spec = {"index": layout_spec}
    if "name" in layout_spec:
        wanted = str(layout_spec["name"]).casefold()
        matches = [layout for layout in prs.slide_layouts if layout.name.casefold() == wanted]
        if not matches:
            raise ValueError(f"Layout name not found: {layout_spec['name']}")
        return matches[0]
    index = int(layout_spec.get("index", 1 if len(prs.slide_layouts) > 1 else 0))
    if index < 0 or index >= len(prs.slide_layouts):
        raise ValueError(f"Layout index {index} outside 0..{len(prs.slide_layouts) - 1}")
    return prs.slide_layouts[index]


def set_text_preserving_first_run(shape: Any, text: str) -> None:
    if not getattr(shape, "has_text_frame", False):
        raise ValueError(f"Shape {shape.shape_id} has no text frame")
    frame = shape.text_frame
    first = frame.paragraphs[0]
    if first.runs:
        first_run = first.runs[0]
        first_run.text = text
        for run in list(first.runs)[1:]:
            first._p.remove(run._r)
    else:
        first.add_run().text = text
    for paragraph in list(frame.paragraphs)[1:]:
        frame._txBody.remove(paragraph._p)


def add_textbox(slide: Any, text: str, box: list[float], font_size: float | None = None) -> Any:
    if len(box) != 4:
        raise ValueError("box_inches must be [left, top, width, height]")
    shape = slide.shapes.add_textbox(*(inches(value) for value in box))
    shape.text_frame.word_wrap = True
    set_text_preserving_first_run(shape, text)
    if font_size is not None:
        for paragraph in shape.text_frame.paragraphs:
            for run in paragraph.runs:
                run.font.size = Pt(float(font_size))
    return shape


def set_slide_title(slide: Any, title: str) -> None:
    target = slide.shapes.title
    if target is None:
        for shape in slide.placeholders:
            if shape.placeholder_format.type in (PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE):
                target = shape
                break
    if target is None:
        add_textbox(slide, title, [0.5, 0.3, 9.0, 0.6], 28)
    else:
        set_text_preserving_first_run(target, title)


def body_placeholders(slide: Any) -> list[Any]:
    allowed = {PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT}
    return [
        shape
        for shape in slide.placeholders
        if shape.placeholder_format.type in allowed
        and shape != slide.shapes.title
    ]


def set_bullets(shape: Any, bullets: list[Any], font_size: float | None = None) -> None:
    frame = shape.text_frame
    frame.clear()
    frame.word_wrap = True
    for index, item in enumerate(bullets):
        if isinstance(item, str):
            text, level = item, 0
        else:
            text = str(item["text"])
            level = int(item.get("level", 0))
        paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        paragraph.text = text
        paragraph.level = level
        if font_size is not None:
            for run in paragraph.runs:
                run.font.size = Pt(float(font_size))


def add_picture_contain(slide: Any, image_path: Path, box: list[float]) -> Any:
    if not image_path.is_file() or image_path.stat().st_size == 0:
        raise ValueError(f"Figure asset is missing or empty: {image_path}")
    left, top, width, height = (float(value) for value in box)
    if width <= 0 or height <= 0:
        raise ValueError("Figure box dimensions must be positive")
    try:
        from PIL import Image

        with Image.open(image_path) as image:
            pixel_width, pixel_height = image.size
        scale = min(width / pixel_width, height / pixel_height)
        draw_width = pixel_width * scale
        draw_height = pixel_height * scale
        draw_left = left + (width - draw_width) / 2
        draw_top = top + (height - draw_height) / 2
        return slide.shapes.add_picture(
            str(image_path), inches(draw_left), inches(draw_top), inches(draw_width), inches(draw_height)
        )
    except (ImportError, OSError):
        # Some Office-native image formats cannot be inspected by Pillow. Width-only
        # insertion preserves aspect ratio; a render check remains mandatory.
        return slide.shapes.add_picture(str(image_path), inches(left), inches(top), width=inches(width))


def set_source_footer(slide: Any, prs: Any, source_note: str, font_size: float) -> None:
    footer = None
    for shape in slide.placeholders:
        if shape.placeholder_format.type == PP_PLACEHOLDER.FOOTER:
            footer = shape
            break
    if footer is not None:
        set_text_preserving_first_run(footer, source_note)
        return
    height = 0.28
    add_textbox(
        slide,
        source_note,
        [0.45, prs.slide_height / 914400 - height - 0.08, prs.slide_width / 914400 - 0.9, height],
        font_size,
    )


def compose_notes(spec: dict[str, Any]) -> str:
    sections = [
        f"Narrative role: {spec.get('narrative_role', 'unspecified')}",
        f"Speaker notes: {spec.get('speaker_notes', '')}",
        "Evidence IDs: " + ", ".join(str(item) for item in spec.get("evidence_ids", [])),
        "Sources: " + str(spec.get("source_note", "")),
        "Uncertainty: " + str(spec.get("uncertainty", "none stated")),
    ]
    return "\n".join(sections).strip()


def build_deck(args: argparse.Namespace) -> None:
    spec_path = Path(args.spec).resolve()
    spec = read_json(spec_path)
    base = spec_path.parent
    template = resolve_path(base, spec.get("template"))
    if template is None or not template.is_file():
        raise ValueError("Generate mode requires an existing template PPTX")
    prs = Presentation(str(template))
    if spec.get("remove_template_slides", True):
        remove_all_slides(prs)
    warnings: list[str] = []
    slide_specs = spec.get("slides", [])
    if not slide_specs:
        raise ValueError("Storyboard contains no slides")
    for number, slide_spec in enumerate(slide_specs, 1):
        if not str(slide_spec.get("speaker_notes", "")).strip():
            raise ValueError(f"Slide {number}: substantive speaker_notes are required")
        slide = prs.slides.add_slide(choose_layout(prs, slide_spec))
        set_slide_title(slide, str(slide_spec["title"]))
        if slide_spec.get("subtitle"):
            subtitles = [
                shape for shape in slide.placeholders
                if shape.placeholder_format.type == PP_PLACEHOLDER.SUBTITLE
            ]
            if subtitles:
                set_text_preserving_first_run(subtitles[0], str(slide_spec["subtitle"]))
            else:
                raise ValueError(
                    f"Slide {number}: subtitle supplied but the chosen layout has no subtitle placeholder; "
                    "choose another layout or place it explicitly"
                )
        bullets = slide_spec.get("bullets", [])
        if bullets:
            targets = body_placeholders(slide)
            if targets:
                set_bullets(targets[0], bullets, slide_spec.get("body_font_size_pt"))
            elif slide_spec.get("body_box_inches"):
                shape = add_textbox(slide, "", slide_spec["body_box_inches"])
                set_bullets(shape, bullets, slide_spec.get("body_font_size_pt"))
            else:
                raise ValueError(f"Slide {number}: bullets require a body placeholder or body_box_inches")
        for figure in slide_spec.get("figures", []):
            image_path = resolve_path(base, figure.get("path"))
            if image_path is None:
                raise ValueError(f"Slide {number}: figure path is required")
            box = figure["box_inches"]
            caption = str(figure.get("caption", "")).strip()
            if caption:
                picture_box = list(box)
                picture_box[3] = max(0.1, float(box[3]) - 0.35)
                add_picture_contain(slide, image_path, picture_box)
                caption_box = figure.get(
                    "caption_box_inches",
                    [box[0], float(box[1]) + float(box[3]) - 0.33, box[2], 0.3],
                )
                add_textbox(slide, caption, caption_box, figure.get("caption_font_size_pt", 9))
            else:
                add_picture_contain(slide, image_path, box)
        if slide_spec.get("callout"):
            add_textbox(
                slide,
                str(slide_spec["callout"]),
                slide_spec["callout_box_inches"],
                slide_spec.get("callout_font_size_pt"),
            )
        if slide_spec.get("source_note"):
            set_source_footer(slide, prs, str(slide_spec["source_note"]), float(spec.get("footer_font_size_pt", 9)))
        slide.notes_slide.notes_text_frame.text = compose_notes(slide_spec)
    output = Path(args.output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(output))
    result = presentation_record(output)
    result["warnings"] = warnings
    result["storyboard_sha256"] = sha256_file(spec_path)
    result["template_sha256"] = sha256_file(template)
    write_json(args.manifest or output.with_suffix(".manifest.json"), result)


def find_shape(slide: Any, change: dict[str, Any]) -> Any:
    matches = []
    for shape in slide.shapes:
        if "shape_id" in change and shape.shape_id == int(change["shape_id"]):
            matches.append(shape)
        elif "shape_name" in change and shape.name == change["shape_name"]:
            matches.append(shape)
    if len(matches) != 1:
        raise ValueError(
            f"Slide shape selector must match exactly once; matched {len(matches)}: {change}"
        )
    return matches[0]


def replace_text_runs(shape: Any, old: str, new: str) -> int:
    count = 0
    for paragraph in shape.text_frame.paragraphs:
        for run in paragraph.runs:
            if old in run.text:
                count += run.text.count(old)
                run.text = run.text.replace(old, new)
    if count == 0 and old in shape.text:
        raise ValueError(
            "The phrase spans multiple runs or paragraphs; refusing to flatten rich text. "
            "Use a focused python-pptx edit that preserves the affected runs."
        )
    return count


def apply_edits(args: argparse.Namespace) -> None:
    source = Path(args.deck).resolve()
    output = Path(args.output).resolve()
    if source == output:
        raise ValueError("Refusing to overwrite the starting deck; choose a new output path")
    spec_path = Path(args.edits).resolve()
    spec = read_json(spec_path)
    base = spec_path.parent
    prs = Presentation(str(source))
    records = []
    for index, change in enumerate(spec.get("changes", []), 1):
        slide_number = int(change["slide"])
        if slide_number < 1 or slide_number > len(prs.slides):
            raise ValueError(f"Edit {index}: slide {slide_number} outside deck")
        slide = prs.slides[slide_number - 1]
        operation = change["op"]
        record = {
            "edit_index": index,
            "slide": slide_number,
            "op": operation,
            "reason": change.get("reason", ""),
            "evidence_ids": change.get("evidence_ids", []),
        }
        if operation == "set_notes":
            new_text = str(change["text"])
            record["before"] = notes_text(slide)
            slide.notes_slide.notes_text_frame.text = new_text
            record["after"] = new_text
        else:
            shape = find_shape(slide, change)
            record["shape_id"] = shape.shape_id
            record["shape_name"] = shape.name
            if operation == "set_text":
                old_text = shape_text(shape)
                if "expected_old" in change and old_text != change["expected_old"]:
                    raise ValueError(f"Edit {index}: expected_old does not match target text")
                set_text_preserving_first_run(shape, str(change["text"]))
                record.update({"before": old_text, "after": shape.text})
            elif operation == "replace_text":
                old, new = str(change["old"]), str(change["new"])
                count = replace_text_runs(shape, old, new)
                if count == 0:
                    raise ValueError(f"Edit {index}: text to replace was not found")
                record.update({"old": old, "new": new, "replacement_count": count})
            elif operation == "replace_image":
                if shape.shape_type != MSO_SHAPE_TYPE.PICTURE:
                    raise ValueError(f"Edit {index}: target is not a picture")
                image_path = resolve_path(base, change.get("path"))
                if image_path is None or not image_path.is_file():
                    raise ValueError(f"Edit {index}: replacement image missing")
                before_hash = hashlib.sha256(shape.image.blob).hexdigest()
                _, relationship_id = slide.part.get_or_add_image_part(str(image_path))
                shape._element.blipFill.blip.rEmbed = relationship_id
                record.update(
                    {
                        "before_image_sha256": before_hash,
                        "after_image_sha256": sha256_file(image_path),
                        "crop_preserved": True,
                    }
                )
            elif operation == "move_resize":
                before = shape_record(shape)["box_inches"]
                for key in ("left", "top", "width", "height"):
                    if key in change:
                        setattr(shape, key, inches(change[key]))
                record.update({"before": before, "after": shape_record(shape)["box_inches"]})
            elif operation == "delete_shape":
                record["before"] = shape_record(shape)
                shape._element.getparent().remove(shape._element)
                record["after"] = None
            else:
                raise ValueError(f"Edit {index}: unsupported operation {operation}")
        records.append(record)
    output.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(output))
    change_log = {
        "created_at": now_utc(),
        "source_deck": str(source),
        "source_sha256": sha256_file(source),
        "output_deck": str(output),
        "output_sha256": sha256_file(output),
        "changes": records,
    }
    write_json(args.change_log or output.with_suffix(".changes.json"), change_log)
    write_json(args.manifest or output.with_suffix(".manifest.json"), presentation_record(output))


def manifest_shape_texts(shape: dict[str, Any]) -> list[str]:
    texts = [shape["text"]] if shape.get("text") else []
    for row in shape.get("table", []):
        texts.extend(str(cell) for cell in row if str(cell))
    for child in shape.get("children", []):
        texts.extend(manifest_shape_texts(child))
    return texts


def diff_manifests(args: argparse.Namespace) -> None:
    before = read_json(args.before)
    after = read_json(args.after)
    before_slides = {int(item["slide"]): item for item in before.get("slides", [])}
    after_slides = {int(item["slide"]): item for item in after.get("slides", [])}
    common = sorted(set(before_slides) & set(after_slides))
    changed = []
    for number in common:
        old_slide, new_slide = before_slides[number], after_slides[number]
        if old_slide.get("content_sha256") == new_slide.get("content_sha256") and old_slide.get("notes") == new_slide.get("notes"):
            continue
        old_text = [text for shape in old_slide.get("shapes", []) for text in manifest_shape_texts(shape)]
        new_text = [text for shape in new_slide.get("shapes", []) for text in manifest_shape_texts(shape)]
        changed.append(
            {
                "slide": number,
                "text_diff": list(difflib.unified_diff(old_text, new_text, lineterm="")),
                "before_content_sha256": old_slide.get("content_sha256"),
                "after_content_sha256": new_slide.get("content_sha256"),
                "notes_changed": old_slide.get("notes") != new_slide.get("notes"),
            }
        )
    result = {
        "created_at": now_utc(),
        "before_deck_sha256": before.get("deck_sha256"),
        "after_deck_sha256": after.get("deck_sha256"),
        "added_slides": sorted(set(after_slides) - set(before_slides)),
        "removed_slides": sorted(set(before_slides) - set(after_slides)),
        "changed_slides": changed,
        "unchanged_slide_count": len(common) - len(changed),
    }
    write_json(args.output, result)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    command = subparsers.add_parser("inspect", help="Inventory slides, layouts, placeholders and formatting")
    command.add_argument("--deck", required=True)
    command.add_argument("--output", required=True)
    command.set_defaults(func=inspect_deck)

    command = subparsers.add_parser("build", help="Build a deck from a source-grounded storyboard and template")
    command.add_argument("--spec", required=True)
    command.add_argument("--output", required=True)
    command.add_argument("--manifest")
    command.set_defaults(func=build_deck)

    command = subparsers.add_parser("apply-edits", help="Apply local edits without overwriting the starting deck")
    command.add_argument("--deck", required=True)
    command.add_argument("--edits", required=True)
    command.add_argument("--output", required=True)
    command.add_argument("--manifest")
    command.add_argument("--change-log")
    command.set_defaults(func=apply_edits)

    command = subparsers.add_parser("manifest", help="Capture a reproducible content manifest")
    command.add_argument("--deck", required=True)
    command.add_argument("--output", required=True)
    command.set_defaults(func=lambda args: write_json(args.output, presentation_record(args.deck)))

    command = subparsers.add_parser("diff", help="Compare two deck manifests")
    command.add_argument("--before", required=True)
    command.add_argument("--after", required=True)
    command.add_argument("--output", required=True)
    command.set_defaults(func=diff_manifests)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
