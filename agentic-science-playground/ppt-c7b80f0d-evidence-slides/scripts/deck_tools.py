#!/usr/bin/env python3
"""Shared validation and geometry helpers for evidence-grounded slide decks."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "1.0"
REQUIRED_EVIDENCE = ("evidence_id", "source_id", "kind", "page", "supports")
NUMERIC_RE = re.compile(r"(?<!\w)[+-]?(?:\d+\.\d+|\d+)(?:[eE][+-]?\d+)?\s*(?:%|[A-Za-zμ°]+)?")


def load_json(path: str | Path) -> Any:
    with Path(path).open("r", encoding="utf-8") as handle:
        return json.load(handle)


def dump_json(path: str | Path, data: Any) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def source_label(evidence: list[dict[str, Any]]) -> str:
    labels: list[str] = []
    for item in evidence:
        parts = [str(item.get("source_id", "unknown")), f"p. {item.get('page', '?')}"]
        if item.get("label"):
            parts.append(str(item["label"]))
        elif item.get("section"):
            parts.append(str(item["section"]))
        elif item.get("equation"):
            parts.append(f"Eq. {item['equation']}")
        label = ", ".join(parts)
        if label not in labels:
            labels.append(label)
    return "Sources: " + "; ".join(labels)


def visible_text(slide: dict[str, Any]) -> str:
    chunks = [str(slide.get("title", "")), str(slide.get("claim", ""))]
    for block in slide.get("blocks", []):
        for key in ("text", "caption"):
            if block.get(key):
                chunks.append(str(block[key]))
        for item in block.get("items", []):
            chunks.append(str(item.get("text", "")) if isinstance(item, dict) else str(item))
        for row in block.get("rows", []):
            chunks.extend(str(cell) for cell in row)
        chunks.extend(str(cell) for cell in block.get("columns", []))
    return "\n".join(chunk for chunk in chunks if chunk)


def notes_text(notes: Any) -> str:
    if isinstance(notes, str):
        return notes
    if isinstance(notes, list):
        return "\n".join(str(item) for item in notes)
    return ""


def planned_slide_numbers(spec: dict[str, Any], existing_count: int = 0) -> list[int]:
    numbers: list[int] = []
    next_number = existing_count + 1
    for slide in spec.get("slides", []):
        target = slide.get("target_slide")
        if target is not None:
            number = int(target)
        else:
            number = next_number
            next_number += 1
        numbers.append(number)
    return numbers


def validate_spec(spec: dict[str, Any], base_dir: str | Path, mode: str = "new", existing_count: int = 0) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    base = Path(base_dir)
    slides = spec.get("slides")
    if not isinstance(slides, list) or not slides:
        errors.append("slides must be a nonempty array")
        slides = []
    if spec.get("schema_version") != SCHEMA_VERSION:
        warnings.append(f"schema_version should be {SCHEMA_VERSION}")
    source_docs = spec.get("source_documents", [])
    source_ids = {str(item.get("source_id")) for item in source_docs if isinstance(item, dict)}
    for doc in source_docs:
        if not doc.get("source_id") or not doc.get("path"):
            errors.append("each source_documents entry needs source_id and path")
    constraints = spec.get("constraints", {})
    maximum = constraints.get("max_slides")
    exact = constraints.get("exact_slides")
    final_count = existing_count + sum(1 for slide in slides if slide.get("target_slide") is None) if mode == "adapt" else len(slides)
    if maximum is not None and final_count > int(maximum):
        errors.append(f"final slide count {final_count} exceeds max_slides={maximum}")
    if exact is not None and final_count != int(exact):
        errors.append(f"final slide count {final_count} does not equal exact_slides={exact}")

    seen_slide_ids: set[str] = set()
    seen_evidence_ids: set[str] = set()
    targets: set[int] = set()
    for index, slide in enumerate(slides, 1):
        prefix = f"slide[{index}]"
        for key in ("id", "title", "claim", "blocks", "evidence", "notes"):
            if key not in slide:
                errors.append(f"{prefix} missing {key}")
        slide_id = str(slide.get("id", ""))
        if slide_id in seen_slide_ids:
            errors.append(f"{prefix} duplicate id {slide_id}")
        seen_slide_ids.add(slide_id)
        if not isinstance(slide.get("blocks"), list) or not slide.get("blocks"):
            errors.append(f"{prefix} blocks must be nonempty")
        evidence = slide.get("evidence", [])
        if not isinstance(evidence, list) or not evidence:
            errors.append(f"{prefix} requires at least one evidence entry")
            evidence = []
        for e_index, item in enumerate(evidence, 1):
            eprefix = f"{prefix}.evidence[{e_index}]"
            for key in REQUIRED_EVIDENCE:
                if item.get(key) in (None, ""):
                    errors.append(f"{eprefix} missing {key}")
            eid = str(item.get("evidence_id", ""))
            if eid in seen_evidence_ids:
                errors.append(f"{eprefix} duplicate evidence_id {eid}")
            seen_evidence_ids.add(eid)
            if source_ids and str(item.get("source_id")) not in source_ids:
                errors.append(f"{eprefix} unknown source_id {item.get('source_id')}")
            try:
                if int(item.get("page", 0)) < 1:
                    errors.append(f"{eprefix} page must be 1-based and positive")
            except (TypeError, ValueError):
                errors.append(f"{eprefix} page must be an integer")
            if not any(item.get(key) for key in ("label", "section", "quote", "equation", "locator")):
                errors.append(f"{eprefix} needs a label, section, quote, equation, or locator")
        if not notes_text(slide.get("notes")).strip():
            errors.append(f"{prefix} notes must be nonempty")
        elif notes_text(slide.get("notes")).strip() == visible_text(slide).strip():
            warnings.append(f"{prefix} notes appear to duplicate visible text")
        target = slide.get("target_slide")
        if mode == "adapt" and target is not None:
            try:
                target_int = int(target)
                if not 1 <= target_int <= existing_count:
                    errors.append(f"{prefix} target_slide {target_int} outside existing deck")
                if target_int in targets:
                    errors.append(f"{prefix} duplicate target_slide {target_int}")
                targets.add(target_int)
            except (TypeError, ValueError):
                errors.append(f"{prefix} target_slide must be an integer")
        elif target is not None:
            warnings.append(f"{prefix} target_slide is ignored in new mode")
        for b_index, block in enumerate(slide.get("blocks", []), 1):
            bprefix = f"{prefix}.blocks[{b_index}]"
            kind = block.get("type")
            if kind not in {"bullets", "text", "image", "table", "callout"}:
                errors.append(f"{bprefix} unsupported type {kind}")
            if kind == "image":
                asset = block.get("path")
                if not asset:
                    errors.append(f"{bprefix} image missing path")
                else:
                    asset_path = Path(asset)
                    if not asset_path.is_absolute():
                        asset_path = base / asset_path
                    if not asset_path.is_file():
                        errors.append(f"{bprefix} image not found: {asset_path}")
                if not block.get("alt_text"):
                    warnings.append(f"{bprefix} image should have alt_text")
            if kind == "table":
                columns = block.get("columns", [])
                rows = block.get("rows", [])
                if not columns or not rows:
                    errors.append(f"{bprefix} table needs columns and rows")
                if any(len(row) != len(columns) for row in rows):
                    errors.append(f"{bprefix} every table row must match columns length")
            for coordinate in ("x", "y", "w", "h"):
                if coordinate in block:
                    try:
                        value = float(block[coordinate])
                        if coordinate in {"w", "h"} and value <= 0:
                            errors.append(f"{bprefix} {coordinate} must be positive")
                    except (TypeError, ValueError):
                        errors.append(f"{bprefix} {coordinate} must be numeric inches")
    unchanged = spec.get("unchanged_slide_evidence", [])
    unchanged_numbers: set[int] = set()
    if unchanged and mode != "adapt":
        warnings.append("unchanged_slide_evidence is ignored in new mode")
    for record in unchanged:
        number = int(record.get("slide_number", 0))
        prefix = f"unchanged_slide[{number}]"
        if not 1 <= number <= existing_count:
            errors.append(f"{prefix} outside existing deck")
        if number in unchanged_numbers or number in targets:
            errors.append(f"{prefix} duplicates a mapped/targeted slide")
        unchanged_numbers.add(number)
        for key in ("title", "claim", "evidence"):
            if not record.get(key):
                errors.append(f"{prefix} missing {key}")
        for item in record.get("evidence", []):
            eid = str(item.get("evidence_id", ""))
            if not eid or eid in seen_evidence_ids:
                errors.append(f"{prefix} missing/duplicate evidence_id {eid}")
            seen_evidence_ids.add(eid)
            if any(item.get(key) in (None, "") for key in REQUIRED_EVIDENCE):
                errors.append(f"{prefix} evidence {eid} lacks required source fields")
            if source_ids and str(item.get("source_id")) not in source_ids:
                errors.append(f"{prefix} evidence {eid} has unknown source_id")
    if mode == "adapt" and existing_count:
        uncovered = sorted(set(range(1, existing_count + 1)) - targets - unchanged_numbers)
        if uncovered:
            warnings.append(f"Existing slides lack evidence records: {uncovered}; add unchanged_slide_evidence or targeted slide specs")
    return {
        "valid": not errors,
        "errors": errors,
        "warnings": warnings,
        "planned_slide_numbers": planned_slide_numbers(spec, existing_count),
        "final_slide_count": final_count,
        "evidence_count": len(seen_evidence_ids),
    }


def auto_positions(blocks: list[dict[str, Any]], slide_width: float, slide_height: float, content_bounds: dict[str, float] | None = None) -> list[dict[str, float]]:
    """Deterministic layout within the actual template body region when available."""
    if content_bounds:
        left = content_bounds["x"]
        top = content_bounds["y"]
        right = left + content_bounds["w"]
        bottom = top + content_bounds["h"]
    else:
        left, right = 0.62, slide_width - 0.62
        top, bottom = 1.38, slide_height - 0.62
    width, height = right - left, bottom - top
    count = max(1, len(blocks))
    positions: list[dict[str, float]] = []
    if count == 1:
        return [{"x": left, "y": top, "w": width, "h": height}]
    if count == 2:
        image_indices = [i for i, block in enumerate(blocks) if block.get("type") == "image"]
        if len(image_indices) == 1:
            image_index = image_indices[0]
            gap = 0.32
            left_width = width * 0.49
            boxes = [
                {"x": left, "y": top, "w": left_width, "h": height},
                {"x": left + left_width + gap, "y": top, "w": width - left_width - gap, "h": height},
            ]
            if image_index == 0:
                boxes.reverse()
            return boxes
        gap = 0.34
        column = (width - gap) / 2
        return [
            {"x": left + i * (column + gap), "y": top, "w": column, "h": height}
            for i in range(2)
        ]
    if count in {3, 4}:
        rows = 2
        columns = 2
        gap_x, gap_y = 0.3, 0.25
        cell_w = (width - gap_x) / columns
        cell_h = (height - gap_y) / rows
        for i in range(count):
            if count == 3 and i == 2:
                positions.append({"x": left, "y": top + cell_h + gap_y, "w": width, "h": cell_h})
            else:
                row, column = divmod(i, columns)
                positions.append({"x": left + column * (cell_w + gap_x), "y": top + row * (cell_h + gap_y), "w": cell_w, "h": cell_h})
        return positions
    gap = 0.18
    item_height = (height - gap * (count - 1)) / count
    return [
        {"x": left, "y": top + i * (item_height + gap), "w": width, "h": item_height}
        for i in range(count)
    ]
