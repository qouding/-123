#!/usr/bin/env python3
"""Inspect, build, locally edit, audit, and diff PPTX decks while retaining templates."""

import argparse
import copy
import difflib
import hashlib
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path

try:
    from PIL import Image
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE_TYPE, PP_PLACEHOLDER
    from pptx.util import Inches, Pt
except ImportError as exc:
    raise SystemExit(f"Missing dependency: {exc}. Install requirements.txt or use the provided Office tools.")


def now():
    return datetime.now(timezone.utc).isoformat()


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def resolve_input_path(value, base):
    path = Path(value).expanduser()
    return path.resolve() if path.is_absolute() else (Path(base) / path).resolve()


def dump(path, data):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def emu_to_inches(value):
    return round(value / 914400, 4)


def geometry(shape):
    return {
        "x": emu_to_inches(shape.left),
        "y": emu_to_inches(shape.top),
        "w": emu_to_inches(shape.width),
        "h": emu_to_inches(shape.height),
    }


def shape_text(shape):
    if getattr(shape, "has_text_frame", False):
        return shape.text_frame.text
    if getattr(shape, "has_table", False):
        return "\n".join("\t".join(cell.text for cell in row.cells) for row in shape.table.rows)
    return ""


def shape_snapshot(shape):
    item = {
        "id": shape.shape_id,
        "name": shape.name,
        "type": str(shape.shape_type),
        "xml_sha256": hashlib.sha256(shape._element.xml.encode("utf-8")).hexdigest(),
        "geometry_inches": geometry(shape),
        "text": shape_text(shape),
        "is_placeholder": shape.is_placeholder,
    }
    if shape.is_placeholder:
        item["placeholder"] = {"index": shape.placeholder_format.idx, "type": str(shape.placeholder_format.type)}
    if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
        try:
            item["image_sha1"] = shape.image.sha1
            item["crop"] = {
                "left": shape.crop_left,
                "right": shape.crop_right,
                "top": shape.crop_top,
                "bottom": shape.crop_bottom,
            }
            item["alt_text"] = shape._element.nvPicPr.cNvPr.get("descr", "")
        except Exception as exc:
            item["picture_inspection_error"] = str(exc)
    if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
        item["children"] = [shape_snapshot(child) for child in shape.shapes]
    if getattr(shape, "has_chart", False):
        item["chart_part_sha256"] = hashlib.sha256(shape.chart.part.blob).hexdigest()
    fonts = set()
    sizes = set()
    if getattr(shape, "has_text_frame", False):
        for paragraph in shape.text_frame.paragraphs:
            for run in paragraph.runs:
                if run.font.name:
                    fonts.add(run.font.name)
                if run.font.size:
                    sizes.add(round(run.font.size.pt, 2))
    item["explicit_fonts"] = sorted(fonts)
    item["explicit_font_sizes_pt"] = sorted(sizes)
    return item


def slide_notes(slide):
    if not slide.has_notes_slide:
        return ""
    frame = slide.notes_slide.notes_text_frame
    return frame.text if frame is not None else ""


def slide_snapshot(slide, position):
    return {
        "slide": position,
        "layout": slide.slide_layout.name,
        "shapes": [shape_snapshot(shape) for shape in slide.shapes],
        "notes": slide_notes(slide),
    }


def inspect_data(deck):
    path = Path(deck).expanduser().resolve()
    prs = Presentation(str(path))
    layouts = []
    for index, layout in enumerate(prs.slide_layouts):
        layouts.append({
            "index": index,
            "name": layout.name,
            "placeholders": [
                {"index": shape.placeholder_format.idx, "type": str(shape.placeholder_format.type), "name": shape.name}
                for shape in layout.placeholders
            ],
        })
    return {
        "deck": str(path),
        "sha256": sha256(path),
        "slide_count": len(prs.slides),
        "slide_size_inches": {"w": emu_to_inches(prs.slide_width), "h": emu_to_inches(prs.slide_height)},
        "master_count": len(prs.slide_masters),
        "layouts": layouts,
        "slides": [slide_snapshot(slide, i) for i, slide in enumerate(prs.slides, 1)],
        "inspected_at": now(),
    }


def remove_all_slides(prs):
    while len(prs.slides):
        slide_id = prs.slides._sldIdLst[0]
        prs.part.drop_rel(slide_id.rId)
        del prs.slides._sldIdLst[0]


def choose_layout(prs, spec):
    if "layout_index" in spec:
        index = int(spec["layout_index"])
        if not 0 <= index < len(prs.slide_layouts):
            raise ValueError(f"layout_index {index} out of range")
        return prs.slide_layouts[index]
    if spec.get("layout_name"):
        requested = spec["layout_name"].casefold()
        for layout in prs.slide_layouts:
            if layout.name.casefold() == requested:
                return layout
        raise ValueError(f"Unknown layout_name: {spec['layout_name']}; inspect the template first")
    title = spec.get("title", "")
    bullets = spec.get("bullets", [])
    candidates = list(prs.slide_layouts)
    if spec.get("role") == "title" or not bullets:
        candidates.sort(key=lambda l: (len(l.placeholders), l.name))
    else:
        def score(layout):
            types = {p.placeholder_format.type for p in layout.placeholders}
            return (0 if PP_PLACEHOLDER.BODY in types or PP_PLACEHOLDER.OBJECT in types else 1, len(layout.placeholders))
        candidates.sort(key=score)
    if not candidates:
        raise ValueError("Template contains no slide layouts")
    return candidates[0]


def set_run_style(run, style, size_key=None, default_size=None):
    font_name = style.get("font_name")
    if font_name:
        run.font.name = font_name
    size = style.get(size_key, default_size) if size_key else default_size
    if size:
        run.font.size = Pt(float(size))
    color = style.get("color")
    if color:
        run.font.color.rgb = RGBColor.from_string(color.lstrip("#"))


def fill_title(slide, title, style):
    if not title:
        return
    shape = slide.shapes.title
    if shape is None:
        width = slide.part.package.presentation_part.presentation.slide_width
        shape = slide.shapes.add_textbox(Inches(0.6), Inches(0.35), width - Inches(1.2), Inches(0.7))
    shape.text_frame.clear()
    paragraph = shape.text_frame.paragraphs[0]
    run = paragraph.add_run()
    run.text = str(title)
    set_run_style(run, style, "title_size")


def body_placeholder(slide):
    for shape in slide.placeholders:
        if shape == slide.shapes.title:
            continue
        if shape.placeholder_format.type in {PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT}:
            return shape
    for shape in slide.placeholders:
        if shape != slide.shapes.title and getattr(shape, "has_text_frame", False):
            return shape
    return None


def fill_bullets(slide, bullets, box, style, fit_to_box=False):
    if not bullets:
        return None
    shape = body_placeholder(slide)
    placeholder = shape is not None
    if shape is None:
        shape = slide.shapes.add_textbox(Inches(box[0]), Inches(box[1]), Inches(box[2]), Inches(box[3]))
    elif fit_to_box:
        shape.left, shape.top, shape.width, shape.height = (Inches(value) for value in box)
    frame = shape.text_frame
    frame.clear()
    frame.word_wrap = True
    for index, bullet in enumerate(bullets):
        if isinstance(bullet, dict):
            text = str(bullet.get("text", ""))
            level = int(bullet.get("level", 0))
        else:
            text = str(bullet)
            level = 0
        paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        paragraph.level = level
        run = paragraph.add_run()
        run.text = text if placeholder else ("• " + text if level == 0 else "– " + text)
        set_run_style(run, style, "body_size")
        paragraph.space_after = Pt(float(style.get("bullet_space_after", 8)))
    return shape


def add_text(slide, text, box, style, size_key="caption_size", default_size=11):
    shape = slide.shapes.add_textbox(*(Inches(v) for v in box))
    frame = shape.text_frame
    frame.clear()
    frame.word_wrap = True
    frame.margin_left = frame.margin_right = Inches(0.02)
    frame.margin_top = frame.margin_bottom = Inches(0.01)
    paragraph = frame.paragraphs[0]
    run = paragraph.add_run()
    run.text = str(text)
    set_run_style(run, style, size_key, default_size)
    return shape


def add_picture_contain(slide, visual, box, style, base=None):
    path = resolve_input_path(visual["path"], base or Path.cwd())
    if not path.is_file():
        raise FileNotFoundError(f"Visual not found: {path}")
    x, y, w, h = [float(v) for v in box]
    with Image.open(path) as image:
        pixel_w, pixel_h = image.size
    if pixel_w <= 0 or pixel_h <= 0:
        raise ValueError(f"Invalid visual dimensions: {path}")
    scale = min(w / pixel_w, h / pixel_h)
    draw_w, draw_h = pixel_w * scale, pixel_h * scale
    picture = slide.shapes.add_picture(
        str(path), Inches(x + (w - draw_w) / 2), Inches(y + (h - draw_h) / 2),
        width=Inches(draw_w), height=Inches(draw_h)
    )
    alt = visual.get("alt_text", visual.get("caption", path.name))
    picture._element.nvPicPr.cNvPr.set("descr", str(alt))
    caption = visual.get("caption", "")
    source = visual.get("source", "")
    caption_text = "\n".join(str(v) for v in [caption, source] if v)
    if caption_text:
        add_text(slide, caption_text, [x, y + h + 0.03, w, 0.42], style, "caption_size", 11)
    return picture


def build_deck(plan_path, output):
    plan_path = Path(plan_path).expanduser().resolve()
    plan_base = plan_path.parent
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    if plan.get("mode", "create_from_template") != "create_from_template":
        raise ValueError("build supports mode=create_from_template only; use edit for a starting deck")
    template = resolve_input_path(plan["template"], plan_base)
    prs = Presentation(str(template))
    original_masters = len(prs.slide_masters)
    original_layouts = len(prs.slide_layouts)
    remove_all_slides(prs)
    slides = plan.get("slides", [])
    if "slide_count" in plan and len(slides) != plan["slide_count"]:
        raise ValueError("Plan slide_count does not match slides array")
    style = plan.get("style", {})
    width, height = prs.slide_width / 914400, prs.slide_height / 914400
    margin = float(style.get("margin_inches", 0.6))
    for position, spec in enumerate(slides, 1):
        if not str(spec.get("notes", "")).strip():
            raise ValueError(f"Slide {position} requires substantive speaker notes before building")
        layout = choose_layout(prs, spec)
        slide = prs.slides.add_slide(layout)
        fill_title(slide, spec.get("title", spec.get("claim", "")), style)
        visuals = spec.get("visuals", [])
        bullets = spec.get("bullets", [])
        content_y = float(spec.get("content_y", 1.3))
        content_h = height - content_y - float(style.get("bottom_reserve_inches", 0.75))
        if visuals and bullets:
            body_box = [margin, content_y, width * 0.43 - margin, content_h]
            visual_region = [width * 0.48, content_y, width * 0.52 - margin, content_h - 0.45]
        elif visuals:
            body_box = [margin, content_y, width - 2 * margin, content_h]
            visual_region = [margin, content_y, width - 2 * margin, content_h - 0.45]
        else:
            body_box = [margin, content_y, width - 2 * margin, content_h]
            visual_region = None
        fill_bullets(slide, bullets, body_box, style, fit_to_box=bool(visuals))
        if visuals:
            count = len(visuals)
            columns = 1 if count == 1 else 2
            rows = math.ceil(count / columns)
            gap = 0.18
            cell_w = (visual_region[2] - gap * (columns - 1)) / columns
            cell_h = (visual_region[3] - gap * (rows - 1)) / rows
            for index, visual in enumerate(visuals):
                row, column = divmod(index, columns)
                default_box = [
                    visual_region[0] + column * (cell_w + gap),
                    visual_region[1] + row * (cell_h + gap),
                    cell_w,
                    max(0.4, cell_h - 0.45),
                ]
                add_picture_contain(slide, visual, visual.get("box_inches", default_box), style, plan_base)
        if spec.get("source_line"):
            add_text(slide, spec["source_line"], [margin, height - 0.48, width - 2 * margin, 0.24], style, "source_size", 9)
        notes = str(spec.get("notes", ""))
        evidence_ids = spec.get("evidence_ids", [])
        if evidence_ids and "Evidence:" not in notes:
            notes = notes.rstrip() + "\n\nEvidence: " + ", ".join(evidence_ids)
        slide.notes_slide.notes_text_frame.text = notes.strip()
    if len(prs.slide_masters) != original_masters or len(prs.slide_layouts) != original_layouts:
        raise RuntimeError("Template master/layout count changed unexpectedly")
    out = Path(output)
    out.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out))
    return {"output": str(out), "deck_sha256": sha256(out), "slides": len(prs.slides), "masters_retained": original_masters, "layouts_retained": original_layouts}


def find_slide(prs, number):
    if not isinstance(number, int) or not 1 <= number <= len(prs.slides):
        raise IndexError(f"Slide {number} not found; operations use current 1-based indices")
    return prs.slides[number - 1]


def find_shape(slide, shape_id):
    for shape in slide.shapes:
        if shape.shape_id == shape_id:
            return shape
    raise KeyError(f"Shape ID {shape_id} not found on slide")


def edit_deck(input_path, operations_path, output):
    prs = Presentation(str(Path(input_path).expanduser().resolve()))
    operations_path = Path(operations_path).expanduser().resolve()
    operations_base = operations_path.parent
    spec = json.loads(operations_path.read_text(encoding="utf-8"))
    operations = spec.get("operations", spec if isinstance(spec, list) else [])
    records = []
    for index, operation in enumerate(operations, 1):
        op = operation["op"]
        record = {"operation_index": index, "op": op, "reason": operation.get("reason", ""), "evidence_ids": operation.get("evidence_ids", [])}
        if op in {"replace_text", "set_text", "set_alt_text", "set_geometry", "replace_picture", "delete_shape"}:
            slide = find_slide(prs, operation["slide"])
            shape = find_shape(slide, operation["shape_id"])
            record.update({"slide": operation["slide"], "shape_id": operation["shape_id"]})
            if op == "set_alt_text":
                if shape.shape_type != MSO_SHAPE_TYPE.PICTURE:
                    raise ValueError("set_alt_text currently supports pictures only")
                record["before"] = shape._element.nvPicPr.cNvPr.get("descr", "")
                shape._element.nvPicPr.cNvPr.set("descr", str(operation["text"]))
                record["after"] = operation["text"]
            elif op == "set_geometry":
                box = [float(value) for value in operation["box_inches"]]
                if len(box) != 4 or box[2] <= 0 or box[3] <= 0:
                    raise ValueError("box_inches must be x,y,width,height with positive size")
                record["before"] = geometry(shape)
                shape.left, shape.top, shape.width, shape.height = (Inches(value) for value in box)
                record["after"] = geometry(shape)
            elif op == "replace_picture":
                if shape.shape_type != MSO_SHAPE_TYPE.PICTURE:
                    raise ValueError("replace_picture requires an existing picture shape")
                path = resolve_input_path(operation["path"], operations_base)
                if not path.is_file():
                    raise FileNotFoundError(path)
                record["before"] = {"image_sha1": shape.image.sha1, "geometry_inches": geometry(shape)}
                image_part, relationship_id = slide.part.get_or_add_image_part(str(path))
                shape._element.blipFill.blip.rEmbed = relationship_id
                shape.crop_left = shape.crop_right = shape.crop_top = shape.crop_bottom = 0
                box = geometry(shape)
                with Image.open(path) as image:
                    pixel_w, pixel_h = image.size
                scale = min(box["w"] / pixel_w, box["h"] / pixel_h)
                draw_w, draw_h = pixel_w * scale, pixel_h * scale
                shape.left = Inches(box["x"] + (box["w"] - draw_w) / 2)
                shape.top = Inches(box["y"] + (box["h"] - draw_h) / 2)
                shape.width, shape.height = Inches(draw_w), Inches(draw_h)
                if operation.get("alt_text"):
                    shape._element.nvPicPr.cNvPr.set("descr", str(operation["alt_text"]))
                actual_sha1 = shape.image.sha1
                if actual_sha1 != image_part.sha1:
                    raise RuntimeError("Picture relationship did not bind to the requested image")
                record["after"] = {"image_sha1": actual_sha1, "geometry_inches": geometry(shape), "source_path": str(path)}
            elif op == "delete_shape":
                record["before"] = shape_snapshot(shape)
                shape._element.getparent().remove(shape._element)
                record["after"] = None
            else:
                before = shape_text(shape)
                if not getattr(shape, "has_text_frame", False):
                    raise ValueError("Text operation requires a text-frame shape")
                if "expected_old" in operation and before != str(operation["expected_old"]):
                    raise ValueError("expected_old does not match the target text; refusing to edit a changed shape")
                if op == "set_text":
                    shape.text_frame.text = str(operation["text"])
                else:
                    old, new = str(operation["old"]), str(operation["new"])
                    count = 0
                    for paragraph in shape.text_frame.paragraphs:
                        for run in paragraph.runs:
                            if old in run.text:
                                count += run.text.count(old)
                                run.text = run.text.replace(old, new)
                    if count == 0:
                        raise ValueError(f"Text {old!r} not found within an individual run; use set_text with a style check")
                record.update({"before": before, "after": shape_text(shape)})
        elif op == "add_picture":
            slide = find_slide(prs, operation["slide"])
            picture = add_picture_contain(slide, operation, operation["box_inches"], operation.get("style", {}), operations_base)
            record.update({"slide": operation["slide"], "shape_id": picture.shape_id, "after": shape_snapshot(picture)})
        elif op == "set_notes":
            slide = find_slide(prs, operation["slide"])
            before = slide_notes(slide)
            slide.notes_slide.notes_text_frame.text = str(operation["notes"])
            record.update({"slide": operation["slide"], "before": before, "after": operation["notes"]})
        elif op == "move_slide":
            old_index, new_index = operation["from"], operation["to"]
            find_slide(prs, old_index)
            if not 1 <= new_index <= len(prs.slides):
                raise IndexError("Destination slide out of range")
            slide_ids = prs.slides._sldIdLst
            item = slide_ids[old_index - 1]
            del slide_ids[old_index - 1]
            slide_ids.insert(new_index - 1, item)
            record.update({"from": old_index, "to": new_index})
        elif op == "delete_slide":
            slide = find_slide(prs, operation["slide"])
            record.update({"slide": operation["slide"], "before": slide_snapshot(slide, operation["slide"])})
            slide_id = prs.slides._sldIdLst[operation["slide"] - 1]
            prs.part.drop_rel(slide_id.rId)
            del prs.slides._sldIdLst[operation["slide"] - 1]
        else:
            raise ValueError(f"Unsupported operation: {op}")
        records.append(record)
    out = Path(output)
    if out.expanduser().resolve() == Path(input_path).expanduser().resolve():
        raise ValueError("Refusing to overwrite input; choose a versioned output path")
    out.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out))
    return {"output": str(out), "deck_sha256": sha256(out), "operations": records, "slide_count": len(prs.slides), "edited_at": now()}


def audit_deck(deck, expected_slides=None, require_notes=True):
    data = inspect_data(deck)
    issues = []
    width, height = data["slide_size_inches"]["w"], data["slide_size_inches"]["h"]
    tolerance = 0.02
    if expected_slides is not None and data["slide_count"] != expected_slides:
        issues.append({"severity": "error", "code": "SLIDE_COUNT", "actual": data["slide_count"], "expected": expected_slides})
    for slide in data["slides"]:
        number = slide["slide"]
        texts = [shape["text"] for shape in slide["shapes"] if shape["text"]]
        if not texts:
            issues.append({"severity": "error", "code": "EMPTY_SLIDE", "slide": number})
        if require_notes and not slide["notes"].strip():
            issues.append({"severity": "error", "code": "MISSING_NOTES", "slide": number})
        for shape in slide["shapes"]:
            box = shape["geometry_inches"]
            common = {"slide": number, "shape_id": shape["id"], "shape_name": shape["name"]}
            if box["x"] < -tolerance or box["y"] < -tolerance or box["x"] + box["w"] > width + tolerance or box["y"] + box["h"] > height + tolerance:
                issues.append({**common, "severity": "error", "code": "OUT_OF_BOUNDS", "geometry_inches": box})
            if box["w"] <= 0 or box["h"] <= 0:
                issues.append({**common, "severity": "error", "code": "NONPOSITIVE_GEOMETRY"})
            text = shape["text"]
            if len(text) > 700:
                issues.append({**common, "severity": "warning", "code": "DENSE_TEXT", "characters": len(text)})
            small = [size for size in shape["explicit_font_sizes_pt"] if size < 10]
            if small:
                issues.append({**common, "severity": "warning", "code": "VERY_SMALL_EXPLICIT_FONT", "sizes_pt": small})
            if shape.get("crop") and any(abs(v) > 0.001 for v in shape["crop"].values()):
                issues.append({**common, "severity": "review", "code": "PICTURE_CROPPED", "crop": shape["crop"]})
    errors = sum(item["severity"] == "error" for item in issues)
    warnings = sum(item["severity"] == "warning" for item in issues)
    return {
        "deck": data["deck"],
        "sha256": data["sha256"],
        "deck_sha256": data["sha256"],
        "slide_count": data["slide_count"],
        "automated_status": "passed" if errors == 0 else "failed",
        "errors": errors,
        "warnings": warnings,
        "issues": issues,
        "scope": "Structural checks only; text fitting, scientific correctness, and visual quality require rendered-slide inspection.",
        "audited_at": now(),
    }


def diff_decks(old_path, new_path):
    old, new = inspect_data(old_path), inspect_data(new_path)
    result = {
        "old": {"path": old["deck"], "sha256": old["sha256"]},
        "new": {"path": new["deck"], "sha256": new["sha256"]},
        "old_slide_count": old["slide_count"],
        "new_slide_count": new["slide_count"],
        "slides": [],
        "generated_at": now(),
    }
    for number in range(1, max(old["slide_count"], new["slide_count"]) + 1):
        entry = {"slide": number, "status": "unchanged", "changes": []}
        old_slide = old["slides"][number - 1] if number <= old["slide_count"] else None
        new_slide = new["slides"][number - 1] if number <= new["slide_count"] else None
        if old_slide is None:
            entry["status"] = "added"
        elif new_slide is None:
            entry["status"] = "removed"
        else:
            if old_slide["layout"] != new_slide["layout"]:
                entry["changes"].append({"kind": "layout", "before": old_slide["layout"], "after": new_slide["layout"]})
            old_shapes = {shape["id"]: shape for shape in old_slide["shapes"]}
            new_shapes = {shape["id"]: shape for shape in new_slide["shapes"]}
            for shape_id in sorted(set(old_shapes) | set(new_shapes)):
                before, after = old_shapes.get(shape_id), new_shapes.get(shape_id)
                if before is None:
                    entry["changes"].append({"kind": "shape_added", "shape_id": shape_id, "name": after["name"]})
                    continue
                if after is None:
                    entry["changes"].append({"kind": "shape_removed", "shape_id": shape_id, "name": before["name"]})
                    continue
                if before["geometry_inches"] != after["geometry_inches"]:
                    entry["changes"].append({"kind": "geometry", "shape_id": shape_id, "before": before["geometry_inches"], "after": after["geometry_inches"]})
                if before.get("image_sha1") != after.get("image_sha1"):
                    entry["changes"].append({"kind": "image", "shape_id": shape_id, "before": before.get("image_sha1"), "after": after.get("image_sha1")})
                if before["text"] != after["text"]:
                    entry["changes"].append({
                        "kind": "text", "shape_id": shape_id, "before": before["text"], "after": after["text"],
                        "unified_diff": list(difflib.unified_diff(before["text"].splitlines(), after["text"].splitlines(), lineterm="")),
                    })
            if old_slide["notes"] != new_slide["notes"]:
                entry["changes"].append({"kind": "notes", "before": old_slide["notes"], "after": new_slide["notes"]})
            if entry["changes"]:
                entry["status"] = "modified"
        if entry["status"] != "unchanged":
            result["slides"].append(entry)
    result["changed_slide_count"] = len(result["slides"])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    cmd = sub.add_parser("inspect")
    cmd.add_argument("--deck", required=True)
    cmd.add_argument("--out", required=True)
    cmd = sub.add_parser("build")
    cmd.add_argument("--plan", required=True)
    cmd.add_argument("--out", required=True, help="Output PPTX path")
    cmd.add_argument("--report", help="Optional JSON build-report path; never defaults to the PPTX path")
    cmd = sub.add_parser("edit")
    cmd.add_argument("--input", required=True)
    cmd.add_argument("--operations", required=True)
    cmd.add_argument("--out", required=True, help="Output PPTX path")
    cmd.add_argument("--report", help="Optional JSON edit-report path; never defaults to the PPTX path")
    cmd = sub.add_parser("audit")
    cmd.add_argument("--deck", required=True)
    cmd.add_argument("--expected-slides", type=int)
    cmd.add_argument("--allow-missing-notes", action="store_true")
    cmd.add_argument("--out", required=True)
    cmd = sub.add_parser("diff")
    cmd.add_argument("--old", required=True)
    cmd.add_argument("--new", required=True)
    cmd.add_argument("--out", required=True)
    args = parser.parse_args()
    if args.command == "inspect":
        result = inspect_data(args.deck)
    elif args.command == "build":
        result = build_deck(args.plan, args.out)
    elif args.command == "edit":
        result = edit_deck(args.input, args.operations, args.out)
    elif args.command == "audit":
        result = audit_deck(args.deck, args.expected_slides, not args.allow_missing_notes)
    else:
        result = diff_decks(args.old, args.new)
    if args.command in {"build", "edit"}:
        if args.report:
            dump(args.report, result)
    else:
        dump(args.out, result)
    summary = {"out": args.out}
    if "automated_status" in result:
        summary.update({"status": result["automated_status"], "errors": result["errors"], "warnings": result["warnings"]})
    elif "slide_count" in result:
        summary["slide_count"] = result["slide_count"]
    elif "slides" in result and isinstance(result["slides"], int):
        summary["slide_count"] = result["slides"]
    print(json.dumps(summary, ensure_ascii=False))
    if args.command == "audit" and result["automated_status"] != "passed":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
