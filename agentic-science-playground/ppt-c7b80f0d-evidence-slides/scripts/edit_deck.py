#!/usr/bin/env python3
"""Apply auditable local edits to an existing PPTX without rebuilding its masters."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from deck_tools import dump_json, load_json, sha256_file


def slide_text(slide: Any) -> str:
    chunks = []
    for shape in slide.shapes:
        if getattr(shape, "has_text_frame", False):
            chunks.append(shape.text)
        elif getattr(shape, "has_table", False):
            chunks.extend(cell.text for row in shape.table.rows for cell in row.cells)
    return "\n".join(chunks)


def select_slide(prs: Presentation, operation: dict[str, Any]) -> tuple[int, Any]:
    if operation.get("match_slide_text"):
        matches = [(index, slide) for index, slide in enumerate(prs.slides, 1) if operation["match_slide_text"] in slide_text(slide)]
        if len(matches) != 1:
            raise ValueError(f"match_slide_text must resolve uniquely, found {len(matches)}")
        return matches[0]
    number = int(operation.get("slide", 0))
    if not 1 <= number <= len(prs.slides):
        raise ValueError(f"slide {number} outside 1..{len(prs.slides)}")
    return number, prs.slides[number - 1]


def select_shape(slide: Any, operation: dict[str, Any]) -> Any:
    candidates = list(slide.shapes)
    if operation.get("shape_id") is not None:
        candidates = [shape for shape in candidates if shape.shape_id == int(operation["shape_id"])]
    if operation.get("shape_name"):
        candidates = [shape for shape in candidates if shape.name == operation["shape_name"]]
    if operation.get("placeholder_idx") is not None:
        candidates = [shape for shape in candidates if shape.is_placeholder and shape.placeholder_format.idx == int(operation["placeholder_idx"])]
    if operation.get("contains_text"):
        candidates = [shape for shape in candidates if getattr(shape, "has_text_frame", False) and operation["contains_text"] in shape.text]
    if not any(key in operation for key in ("shape_id", "shape_name", "placeholder_idx", "contains_text")):
        raise ValueError("Shape operation requires shape_id, shape_name, placeholder_idx, or contains_text")
    if len(candidates) != 1:
        raise ValueError(f"Shape selector must resolve uniquely, found {len(candidates)}")
    return candidates[0]


def replace_in_paragraph(paragraph: Any, old: str, new: str, replace_all: bool) -> int:
    runs = list(paragraph.runs)
    count = 0
    search_start = 0
    while True:
        combined = "".join(run.text for run in runs)
        start = combined.find(old, search_start)
        if start < 0 or not old:
            break
        end = start + len(old)
        positions = []
        cursor = 0
        for index, run in enumerate(runs):
            positions.append((index, cursor, cursor + len(run.text)))
            cursor += len(run.text)
        affected = [(index, left, right) for index, left, right in positions if left < end and right > start]
        if not affected:
            break
        first_index, first_left, _ = affected[0]
        last_index, last_left, _ = affected[-1]
        prefix = runs[first_index].text[:start - first_left]
        suffix = runs[last_index].text[end - last_left:]
        runs[first_index].text = prefix + new + (suffix if first_index == last_index else "")
        for index, _, _ in affected[1:-1]:
            runs[index].text = ""
        if last_index != first_index:
            runs[last_index].text = suffix
        count += 1
        search_start = start + len(new)
        if not replace_all:
            break
    return count


def set_text_preserve_first_run(frame: Any, text: str) -> None:
    paragraph = frame.paragraphs[0]
    if paragraph.runs:
        paragraph.runs[0].text = text
        for run in paragraph.runs[1:]:
            run.text = ""
    else:
        paragraph.text = text
    for extra in list(frame.paragraphs[1:]):
        extra._p.getparent().remove(extra._p)


def change_record(operation: dict[str, Any], slide: int, **details: Any) -> dict[str, Any]:
    return {"operation": operation["op"], "slide": slide, "reason": operation.get("reason", "task-directed local edit"), "evidence_ids": operation.get("evidence_ids", []), **details}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True)
    parser.add_argument("--operations", required=True, help="JSON object with an operations array")
    parser.add_argument("--out", required=True, help="A different path from --input")
    parser.add_argument("--report", required=True)
    args = parser.parse_args()
    source, output = Path(args.input).resolve(), Path(args.out).resolve()
    if source == output:
        raise ValueError("Refusing to overwrite the only input deck; choose a versioned output path")
    operations = load_json(args.operations).get("operations", [])
    if not operations:
        raise ValueError("operations must be a nonempty array")
    prs = Presentation(source)
    before_slides = [slide_text(slide) for slide in prs.slides]
    before_count = len(prs.slides)
    records = []
    for index, operation in enumerate(operations, 1):
        kind = operation.get("op")
        if kind == "move_slide":
            old = int(operation["from"])
            new = int(operation["to"])
            if not 1 <= old <= len(prs.slides) or not 1 <= new <= len(prs.slides):
                raise ValueError("move_slide indices outside deck")
            slide_id = prs.slides._sldIdLst[old - 1]
            del prs.slides._sldIdLst[old - 1]
            prs.slides._sldIdLst.insert(new - 1, slide_id)
            records.append(change_record(operation, new, before_position=old, after_position=new))
            continue
        if kind == "delete_slide":
            number, slide = select_slide(prs, operation)
            before = slide_text(slide)
            slide_id = prs.slides._sldIdLst[number - 1]
            prs.part.drop_rel(slide_id.rId)
            del prs.slides._sldIdLst[number - 1]
            records.append(change_record(operation, number, before_text=before, after_text=None))
            continue
        number, slide = select_slide(prs, operation)
        if kind == "set_notes":
            frame = slide.notes_slide.notes_text_frame
            before = frame.text
            text = str(operation.get("text", ""))
            frame.text = (before.rstrip() + "\n\n" + text) if operation.get("append") and before.strip() else text
            records.append(change_record(operation, number, before_text=before, after_text=frame.text))
            continue
        shape = select_shape(slide, operation)
        if kind == "replace_text":
            if not getattr(shape, "has_text_frame", False):
                raise ValueError("replace_text target has no text frame")
            before = shape.text
            replacements = sum(replace_in_paragraph(paragraph, str(operation["find"]), str(operation["replace"]), bool(operation.get("all"))) for paragraph in shape.text_frame.paragraphs)
            if replacements == 0:
                raise ValueError(f"Text not found in targeted shape: {operation['find']}")
            records.append(change_record(operation, number, shape_id=shape.shape_id, shape_name=shape.name, before_text=before, after_text=shape.text, replacements=replacements))
        elif kind == "set_text":
            if not getattr(shape, "has_text_frame", False):
                raise ValueError("set_text target has no text frame")
            before = shape.text
            set_text_preserve_first_run(shape.text_frame, str(operation.get("text", "")))
            records.append(change_record(operation, number, shape_id=shape.shape_id, shape_name=shape.name, before_text=before, after_text=shape.text))
        elif kind == "set_cell":
            if not getattr(shape, "has_table", False):
                raise ValueError("set_cell target is not a table")
            row, column = int(operation["row"]), int(operation["column"])
            cell = shape.table.cell(row, column)
            before = cell.text
            set_text_preserve_first_run(cell.text_frame, str(operation.get("text", "")))
            records.append(change_record(operation, number, shape_id=shape.shape_id, shape_name=shape.name, row=row, column=column, before_text=before, after_text=cell.text))
        elif kind == "replace_image":
            if shape.shape_type != MSO_SHAPE_TYPE.PICTURE:
                raise ValueError("replace_image target is not a picture")
            image_path = Path(operation["path"]).resolve()
            if not image_path.is_file():
                raise FileNotFoundError(image_path)
            old_hash = hashlib.sha256(shape.image.blob).hexdigest()
            geometry = {"left": shape.left, "top": shape.top, "width": shape.width, "height": shape.height, "crop": [shape.crop_left, shape.crop_right, shape.crop_top, shape.crop_bottom]}
            _, relationship = slide.part.get_or_add_image_part(str(image_path))
            shape._element.blipFill.blip.embed = relationship
            if operation.get("alt_text"):
                shape._element.nvPicPr.cNvPr.set("descr", str(operation["alt_text"]))
            records.append(change_record(operation, number, shape_id=shape.shape_id, shape_name=shape.name, before_sha256=old_hash, after_sha256=sha256_file(image_path), geometry_preserved=geometry, provenance=operation.get("provenance", {})))
        else:
            raise ValueError(f"Unsupported operation: {kind}")
    output.parent.mkdir(parents=True, exist_ok=True)
    prs.save(output)
    reopened = Presentation(output)
    after_slides = [slide_text(slide) for slide in reopened.slides]
    report = {
        "status": "passed",
        "input": str(source),
        "input_sha256": sha256_file(source),
        "output": str(output),
        "output_sha256": sha256_file(output),
        "slide_count_before": before_count,
        "slide_count_after": len(reopened.slides),
        "master_count_before": len(Presentation(source).slide_masters),
        "master_count_after": len(reopened.slide_masters),
        "before_slide_text": before_slides,
        "after_slide_text": after_slides,
        "change_records": records,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    if report["master_count_before"] != report["master_count_after"]:
        raise RuntimeError("Master count changed during local editing")
    dump_json(args.report, report)
    print(json.dumps({"status": "passed", "operations": len(records), "slides": len(reopened.slides), "out": str(output)}))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, KeyError, IndexError, json.JSONDecodeError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise SystemExit(2)
