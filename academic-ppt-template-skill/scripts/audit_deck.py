#!/usr/bin/env python3
"""Reopen and audit PPTX structure, evidence coverage, layout, and image geometry."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import statistics
import zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

try:
    import pptx
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE, PP_PLACEHOLDER
except ImportError as exc:
    raise SystemExit("python-pptx is required: python -m pip install -r requirements.txt") from exc


TITLE_TYPES = {PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE, PP_PLACEHOLDER.VERTICAL_TITLE}
NON_BODY_TYPES = TITLE_TYPES | {
    PP_PLACEHOLDER.SUBTITLE,
    PP_PLACEHOLDER.DATE,
    PP_PLACEHOLDER.FOOTER,
    PP_PLACEHOLDER.SLIDE_NUMBER,
}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def issue(severity: str, code: str, message: str, slide: int | None = None, shape: str | None = None, **details: Any) -> dict[str, Any]:
    record = {"severity": severity, "code": code, "message": message}
    if slide is not None:
        record["slide"] = slide
    if shape:
        record["shape"] = shape
    record.update(details)
    return record


def shape_text_frames(shape: Any) -> list[Any]:
    frames = [shape.text_frame] if getattr(shape, "has_text_frame", False) else []
    if getattr(shape, "has_table", False):
        frames.extend(cell.text_frame for row in shape.table.rows for cell in row.cells)
    return frames


def explicit_font_sizes(shape: Any) -> list[float]:
    values = []
    for frame in shape_text_frames(shape):
        for paragraph in frame.paragraphs:
            for run in paragraph.runs:
                if run.font.size is not None:
                    values.append(run.font.size.pt)
    return values


def explicit_font_names(shape: Any) -> list[str]:
    values = []
    for frame in shape_text_frames(shape):
        for paragraph in frame.paragraphs:
            for run in paragraph.runs:
                if run.font.name:
                    values.append(run.font.name)
    return values


def chart_font_sizes(shape: Any) -> list[float]:
    if not getattr(shape, "has_chart", False):
        return []
    values: set[float] = set()
    try:
        if shape.chart.font.size is not None:
            values.add(float(shape.chart.font.size.pt))
    except (AttributeError, TypeError, ValueError):
        pass
    for element in shape.chart._chartSpace.iter():
        if not isinstance(element.tag, str) or element.tag.rsplit("}", 1)[-1] not in {"defRPr", "rPr"}:
            continue
        raw = element.attrib.get("sz")
        try:
            if raw is not None and float(raw) > 0:
                values.add(float(raw) / 100.0)
        except ValueError:
            continue
    return sorted(values)


def estimate_shape_overflow(shape: Any) -> dict[str, Any] | None:
    if not getattr(shape, "has_text_frame", False) or not shape.text.strip():
        return None
    if shape.width <= 0 or shape.height <= 0:
        return None
    sizes = explicit_font_sizes(shape)
    default = 28.0 if shape.is_placeholder and shape.placeholder_format.type in TITLE_TYPES else 18.0
    font_pt = min(sizes) if sizes else default
    width_in = shape.width / 914400
    height_in = shape.height / 914400
    weighted_chars = sum(1.0 if ord(char) > 0x2E7F else 0.55 for char in shape.text)
    paragraph_breaks = max(1, len(shape.text_frame.paragraphs))
    capacity = max(1.0, max(0.1, width_in - 0.16) * 72.0 / font_pt)
    estimated_lines = max(paragraph_breaks, math.ceil(weighted_chars / capacity))
    available_lines = max(0.1, height_in * 72.0 / (font_pt * 1.22))
    ratio = estimated_lines / available_lines
    return {
        "estimated_lines": estimated_lines,
        "estimated_available_lines": round(available_lines, 2),
        "font_pt_used_for_estimate": font_pt,
        "estimated_demand_ratio": round(ratio, 3),
        "method": "character-width/line-height heuristic; not a renderer measurement",
    }


def package_external_relationships(path: Path) -> list[dict[str, str]]:
    external = []
    with zipfile.ZipFile(path) as archive:
        for name in archive.namelist():
            if not name.endswith(".rels"):
                continue
            try:
                root = ET.fromstring(archive.read(name))
            except ET.ParseError:
                continue
            for relation in root:
                if relation.attrib.get("TargetMode") == "External":
                    external.append({"rels_part": name, **relation.attrib})
    return external


def notes_text(slide: Any) -> str:
    try:
        return slide.notes_slide.notes_text_frame.text.strip()
    except Exception:
        return ""


def title_shape(slide: Any) -> Any | None:
    placeholder = slide.shapes.title
    if placeholder is not None and placeholder.has_text_frame and placeholder.text.strip():
        return placeholder
    return next(
        (shape for shape in slide.shapes if shape.name.startswith("Title-") and getattr(shape, "has_text_frame", False) and shape.text.strip()),
        placeholder,
    )


def all_template_layouts(prs: Any) -> list[Any]:
    return [layout for master in prs.slide_masters for layout in master.slide_layouts]


def layout_signature(layout: Any) -> dict[str, Any]:
    """Identify a layout together with its inherited theme, not just its name."""
    theme_hash = None
    for relation in layout.slide_master.part.rels.values():
        if relation.reltype.endswith("/theme"):
            theme_hash = hashlib.sha256(relation.target_part.blob).hexdigest()
            break
    return {
        "layout_name": layout.name,
        "master_name": layout.slide_master.name,
        "theme_sha256": theme_hash,
        "placeholders": sorted((shape.placeholder_format.idx, str(shape.placeholder_format.type)) for shape in layout.placeholders),
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pptx", type=Path, required=True)
    parser.add_argument("--evidence", type=Path)
    parser.add_argument("--template", type=Path, help="Independent required target template for exact layout/theme comparison")
    parser.add_argument("--requirements", type=Path, help="Independent run_requirements.json with case/slide-count/duration constraints")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--expected-slides", type=int)
    parser.add_argument("--minimum-body-pt", type=float, default=16.0)
    parser.add_argument("--minimum-native-pt", type=float, default=12.0, help="Diagnostic floor for native table/chart text; warnings still require actual PNG review")
    parser.add_argument("--minimum-effective-dpi", type=float, default=120.0, help="Diagnostic floor based on cropped source pixels divided by display inches")
    parser.add_argument("--image-ratio-tolerance", type=float, default=0.02)
    parser.add_argument("--bounds-tolerance-in", type=float, default=0.02)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    path = args.pptx.resolve()
    if not path.is_file():
        raise SystemExit(f"PPTX does not exist: {path}")
    issues: list[dict[str, Any]] = []
    try:
        with zipfile.ZipFile(path) as archive:
            corrupt = archive.testzip()
            package_parts = len(archive.namelist())
        if corrupt:
            issues.append(issue("error", "corrupt_package_member", f"Corrupt ZIP member: {corrupt}"))
    except Exception as exc:
        raise SystemExit(f"PPTX package is unreadable: {exc}") from exc
    try:
        prs = Presentation(str(path))
    except Exception as exc:
        raise SystemExit(f"python-pptx cannot reopen deck: {exc}") from exc

    slide_count = len(prs.slides)
    expected = args.expected_slides
    evidence = None
    if args.evidence:
        evidence_path = args.evidence.resolve()
        try:
            parsed_evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
            if not isinstance(parsed_evidence, dict):
                raise TypeError(f"Evidence top level must be an object, got {type(parsed_evidence).__name__}")
            evidence = parsed_evidence
            evidence["resolved_path"] = str(evidence_path)
        except Exception as exc:
            evidence = None
            issues.append(issue("error", "invalid_evidence_json", str(exc)))
    requirements = None
    if args.requirements:
        try:
            requirements = json.loads(args.requirements.read_text(encoding="utf-8"))
            if not isinstance(requirements, dict):
                raise TypeError("run_requirements.json must contain an object")
            if expected is None:
                expected_value = requirements.get("expected_slide_count")
                if not isinstance(expected_value, int) or isinstance(expected_value, bool) or expected_value < 1:
                    issues.append(issue("error", "invalid_required_slide_count", "Independent run requirements must specify a positive expected_slide_count"))
                else:
                    expected = expected_value
            if requirements.get("case_id") and evidence and evidence.get("case_id") != requirements["case_id"]:
                issues.append(issue("error", "case_id_mismatch", f"Evidence case_id {evidence.get('case_id')!r} does not match requirements {requirements['case_id']!r}"))
        except Exception as exc:
            requirements = None
            issues.append(issue("error", "invalid_run_requirements", str(exc)))
    if expected is None and evidence and isinstance(evidence.get("slide_count"), int) and not isinstance(evidence.get("slide_count"), bool):
        expected = evidence["slide_count"]
    if expected is not None and slide_count != expected:
        issues.append(issue("error", "slide_count_mismatch", f"Expected {expected} slides, found {slide_count}"))
    if slide_count == 0:
        issues.append(issue("error", "empty_deck", "Presentation contains no slides"))

    layout_records = []
    for master_index, master in enumerate(prs.slide_masters):
        for local_index, layout in enumerate(master.slide_layouts):
            layout_records.append((str(layout.part.partname), master_index, local_index, layout.name))
    layout_lookup = {part: {"master_index": mi, "layout_index": li, "layout_name": name} for part, mi, li, name in layout_records}
    tolerance = args.bounds_tolerance_in * 914400
    slide_records = []
    title_positions: dict[str, list[tuple[float, float]]] = {}
    all_font_names: Counter[str] = Counter()
    total_duration = None

    for slide_number, slide in enumerate(prs.slides, start=1):
        current_title_shape = title_shape(slide)
        if current_title_shape is not None and current_title_shape.has_text_frame and current_title_shape.text.strip():
            title_positions.setdefault(slide.slide_layout.name, []).append((round(current_title_shape.left / 914400, 3), round(current_title_shape.top / 914400, 3)))
        slide_record: dict[str, Any] = {
            "slide": slide_number,
            "slide_id": slide.slide_id,
            "title": current_title_shape.text.strip() if current_title_shape is not None and current_title_shape.has_text_frame else "",
            "layout": layout_lookup.get(str(slide.slide_layout.part.partname), {"layout_name": slide.slide_layout.name}),
            "notes_characters": len(notes_text(slide)),
            "shapes": [],
        }
        content_shapes = []
        for shape in slide.shapes:
            shape_record: dict[str, Any] = {
                "shape_id": shape.shape_id,
                "name": shape.name,
                "type": str(shape.shape_type),
                "left_in": round(shape.left / 914400, 4),
                "top_in": round(shape.top / 914400, 4),
                "width_in": round(shape.width / 914400, 4),
                "height_in": round(shape.height / 914400, 4),
                "has_table": bool(getattr(shape, "has_table", False)),
                "has_chart": bool(getattr(shape, "has_chart", False)),
            }
            if shape.shape_type not in {MSO_SHAPE_TYPE.LINE}:
                if shape.left < -tolerance or shape.top < -tolerance or shape.left + shape.width > prs.slide_width + tolerance or shape.top + shape.height > prs.slide_height + tolerance:
                    issues.append(issue("error", "out_of_bounds", "Shape extends outside slide canvas", slide_number, shape.name, geometry=shape_record))
            if shape.is_placeholder:
                shape_record["placeholder"] = {"idx": shape.placeholder_format.idx, "type": str(shape.placeholder_format.type)}
            if getattr(shape, "has_text_frame", False) and shape.text.strip():
                shape_record["text_characters"] = len(shape.text)
                sizes = explicit_font_sizes(shape)
                names = explicit_font_names(shape)
                all_font_names.update(names)
                shape_record["explicit_font_sizes_pt"] = sizes
                shape_record["explicit_font_names"] = sorted(set(names))
                is_body = not shape.name.startswith("Title-") and (not shape.is_placeholder or shape.placeholder_format.type not in NON_BODY_TYPES)
                is_caption = shape.name.startswith("FigureCaption-") or shape.name.startswith("SourceNote-")
                if is_body and not is_caption and sizes and min(sizes) < args.minimum_body_pt:
                    issues.append(issue("error", "font_below_minimum", f"Explicit body font {min(sizes):g} pt below {args.minimum_body_pt:g} pt", slide_number, shape.name))
                overflow = estimate_shape_overflow(shape)
                if overflow:
                    shape_record["overflow_estimate"] = overflow
                    if overflow["estimated_demand_ratio"] > 1.15:
                        issues.append(issue("warning", "possible_text_overflow", "Text demand exceeds estimated shape capacity; inspect rendered slide", slide_number, shape.name, estimate=overflow))
                if is_body and not is_caption:
                    content_shapes.append(shape)
            if getattr(shape, "has_table", False):
                sizes = explicit_font_sizes(shape)
                names = explicit_font_names(shape)
                all_font_names.update(names)
                shape_record["native_table_text"] = {"explicit_font_sizes_pt": sizes, "explicit_font_names": sorted(set(names)), "minimum_diagnostic_pt": args.minimum_native_pt}
                if not sizes:
                    issues.append(issue("warning", "native_font_unspecified", "Native table text has no explicit run size; inherited size and rendered legibility require inspection", slide_number, shape.name))
                elif min(sizes) < args.minimum_native_pt:
                    issues.append(issue("warning", "native_font_below_minimum", f"Native table text reaches {min(sizes):g} pt below the {args.minimum_native_pt:g} pt diagnostic floor", slide_number, shape.name, actual_sizes_pt=sizes))
            if getattr(shape, "has_chart", False):
                sizes = chart_font_sizes(shape)
                shape_record["native_chart_text"] = {"declared_font_sizes_pt": sizes, "minimum_diagnostic_pt": args.minimum_native_pt, "coverage": "chart XML declarations, not all rendered labels"}
                if not sizes:
                    issues.append(issue("warning", "native_font_unspecified", "Native chart has no discoverable text-size declaration; rendered labels require inspection", slide_number, shape.name))
                elif min(sizes) < args.minimum_native_pt:
                    issues.append(issue("warning", "native_font_below_minimum", f"Native chart text reaches {min(sizes):g} pt below the {args.minimum_native_pt:g} pt diagnostic floor", slide_number, shape.name, actual_sizes_pt=sizes))
            if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
                try:
                    native_width, native_height = shape.image.size
                    visible_width = native_width * max(0.0, 1.0 - shape.crop_left - shape.crop_right)
                    visible_height = native_height * max(0.0, 1.0 - shape.crop_top - shape.crop_bottom)
                    source_ratio = visible_width / visible_height if visible_height else 0
                    display_ratio = shape.width / shape.height if shape.height else 0
                    distortion = abs(display_ratio / source_ratio - 1.0) if source_ratio else None
                    alternative_text = shape._element.nvPicPr.cNvPr.get("descr")
                    display_width_in = shape.width / 914400
                    display_height_in = shape.height / 914400
                    dpi_x = visible_width / display_width_in if display_width_in > 0 else None
                    dpi_y = visible_height / display_height_in if display_height_in > 0 else None
                    effective_dpi = min(value for value in (dpi_x, dpi_y) if value is not None) if dpi_x is not None and dpi_y is not None else None
                    shape_record["picture"] = {
                        "native_px": [native_width, native_height],
                        "display_ratio": round(display_ratio, 6),
                        "visible_source_ratio": round(source_ratio, 6),
                        "relative_distortion": round(distortion, 6) if distortion is not None else None,
                        "effective_dpi": round(effective_dpi, 2) if effective_dpi is not None else None,
                        "effective_dpi_method": "cropped source pixels divided by displayed inches",
                        "crop": [shape.crop_left, shape.crop_right, shape.crop_top, shape.crop_bottom],
                        "alternative_text": alternative_text,
                    }
                    if distortion is None or effective_dpi is None:
                        issues.append(issue("error", "invalid_picture_geometry", "Cannot determine picture geometry", slide_number, shape.name))
                    elif distortion > args.image_ratio_tolerance:
                        issues.append(issue("error", "picture_aspect_ratio", f"Picture aspect ratio differs by {distortion:.1%}", slide_number, shape.name, relative_distortion=distortion))
                    if not alternative_text:
                        issues.append(issue("warning", "missing_alternative_text", "Picture has no alternative text/caption metadata", slide_number, shape.name))
                    if effective_dpi is not None and effective_dpi < args.minimum_effective_dpi:
                        issues.append(issue("warning", "low_effective_dpi", f"Effective display resolution is {effective_dpi:.1f} DPI below the {args.minimum_effective_dpi:g} DPI diagnostic floor; inspect legibility", slide_number, shape.name, effective_dpi=round(effective_dpi, 2)))
                except Exception as exc:
                    issues.append(issue("error", "unreadable_picture", str(exc), slide_number, shape.name))
            slide_record["shapes"].append(shape_record)

        # Only text-bearing content overlaps are flagged; intentional decoration/background is ignored.
        for first_index, first in enumerate(content_shapes):
            for second in content_shapes[first_index + 1:]:
                intersection_w = max(0, min(first.left + first.width, second.left + second.width) - max(first.left, second.left))
                intersection_h = max(0, min(first.top + first.height, second.top + second.height) - max(first.top, second.top))
                intersection = intersection_w * intersection_h
                if not intersection:
                    continue
                smaller = min(first.width * first.height, second.width * second.height)
                fraction = intersection / smaller if smaller else 0
                if fraction > 0.25:
                    issues.append(issue("warning", "possible_text_overlap", f"Text containers overlap by {fraction:.0%} of smaller container", slide_number, f"{first.name} / {second.name}"))
        slide_records.append(slide_record)

    evidence_coverage: dict[str, Any] = {"provided": evidence is not None, "mapped_slides": 0, "content_slides_without_evidence": []}
    if evidence and isinstance(evidence.get("slides"), list):
        evidence_pages = evidence["slides"]
        evidence_coverage["mapped_slides"] = len(evidence_pages)
        if len(evidence_pages) != slide_count:
            issues.append(issue("error", "evidence_slide_count_mismatch", f"Evidence maps {len(evidence_pages)} slides but PPTX contains {slide_count}"))
        output_hash = sha256_file(path)
        evidence_output = evidence.get("output_deck", {})
        if not isinstance(evidence_output, dict):
            issues.append(issue("error", "invalid_evidence_output_deck", "Evidence output_deck must be an object"))
            evidence_output = {}
        if evidence_output.get("sha256") and evidence_output["sha256"] != output_hash:
            issues.append(issue("error", "stale_evidence_map", "Evidence output_deck SHA-256 does not match audited PPTX"))
        page_by_output: dict[int, dict[str, Any]] = {}
        for index, page in enumerate(evidence_pages):
            if not isinstance(page, dict):
                issues.append(issue("error", "invalid_evidence_slide", f"Evidence slide record {index + 1} must be an object"))
                continue
            raw_output = page.get("output_slide", index + 1)
            output_number = raw_output if isinstance(raw_output, int) and not isinstance(raw_output, bool) else index + 1
            if output_number in page_by_output:
                issues.append(issue("error", "duplicate_evidence_slide", f"Multiple evidence records target output slide {output_number}", output_number))
                continue
            if output_number < 1 or output_number > slide_count:
                issues.append(issue("error", "evidence_slide_out_of_range", f"Evidence output_slide {output_number} outside 1..{slide_count}", output_number))
                continue
            page_by_output[output_number] = page
            expected_title = str(page.get("title", "")).strip()
            actual_title = slide_records[output_number - 1]["title"]
            if expected_title and actual_title and expected_title != actual_title:
                issues.append(issue("warning", "evidence_title_mismatch", f"Evidence title {expected_title!r} does not match slide title {actual_title!r}", output_number))
        for index, slide_record in enumerate(slide_records):
            output_number = index + 1
            page = page_by_output.get(output_number, {})
            for figure in page.get("figures", []) if isinstance(page.get("figures", []), list) else []:
                if not isinstance(figure, dict) or figure.get("status") != "inserted":
                    issues.append(issue("error", "figure_insertion_failed", str(figure.get("error", "Not inserted")) if isinstance(figure, dict) else "Invalid figure evidence record", output_number))
            has_body = any(shape.get("text_characters", 0) and not shape.get("name", "").startswith("Title-") and not (shape.get("placeholder", {}).get("type", "").startswith(("TITLE", "CENTER_TITLE", "VERTICAL_TITLE", "SUBTITLE", "FOOTER", "SLIDE_NUMBER", "DATE"))) for shape in slide_record["shapes"])
            has_picture = any(shape.get("type", "").startswith("PICTURE") for shape in slide_record["shapes"])
            has_native_content = any(shape.get("has_table") or shape.get("has_chart") or shape.get("type", "").startswith(("EMBEDDED_OLE_OBJECT", "LINKED_OLE_OBJECT", "MEDIA", "DIAGRAM")) for shape in slide_record["shapes"])
            if not has_body and not has_picture and not has_native_content:
                continue
            figure_evidence = any(isinstance(fig, dict) and fig.get("source") for fig in page.get("figures", [])) if isinstance(page.get("figures", []), list) else False
            has_evidence = bool(page.get("evidence") or figure_evidence)
            if not has_evidence:
                evidence_coverage["content_slides_without_evidence"].append(output_number)
                issues.append(issue("error", "missing_slide_evidence", "Content slide has neither claim evidence nor sourced figures", output_number))
        durations = [page.get("duration_sec") for page in evidence_pages if isinstance(page, dict) and isinstance(page.get("duration_sec"), (int, float))]
        if durations:
            total_duration = sum(durations)
            evidence_coverage["planned_duration_sec"] = total_duration
    elif args.evidence:
        issues.append(issue("error", "missing_slide_evidence_map", "Evidence JSON has no slides array"))
    else:
        issues.append(issue("warning", "evidence_not_supplied", "Audit cannot check slide-level evidence without --evidence"))

    template_check: dict[str, Any] = {"performed": False, "accepted": False, "requested": args.template is not None or bool(requirements and requirements.get("target_template"))}
    requirement_checks: dict[str, Any] = {"performed": requirements is not None, "requirements": requirements}
    template_path = args.template
    if template_path is None and requirements and isinstance(requirements.get("target_template"), dict):
        raw_template = requirements["target_template"].get("path")
        if raw_template:
            template_path = Path(raw_template)
    if requirements and requirements.get("require_target_template") and template_path is None:
        issues.append(issue("error", "target_template_required", "Run requirements mandate a target template but none was audited"))
    if requirements and isinstance(requirements.get("target_template"), dict) and template_path is None:
        issues.append(issue("error", "target_template_path_missing", "A nonempty readable target_template.path is required; a hash-only object does not establish template identity"))
        template_check["error"] = "No target template path was supplied"
    if template_path is not None:
        template_path = template_path.resolve()
        template_issue_start = len(issues)
        try:
            template_prs = Presentation(str(template_path))
            template_hash = sha256_file(template_path)
            target_signatures = [layout_signature(layout) for layout in all_template_layouts(template_prs)]
            template_check.update({"template": str(template_path), "sha256": template_hash, "slide_checks": []})
            if requirements and isinstance(requirements.get("target_template"), dict):
                required_hash = requirements["target_template"].get("sha256")
                if required_hash and required_hash != template_hash:
                    issues.append(issue("error", "target_template_hash_mismatch", "Audited template hash differs from independent requirements"))
            if evidence:
                declared = evidence.get("target_template")
                if not isinstance(declared, dict) and isinstance(evidence.get("source_deck"), dict) and evidence["source_deck"].get("role") == "template":
                    declared = evidence["source_deck"]
                if not isinstance(declared, dict) or declared.get("sha256") != template_hash:
                    issues.append(issue("error", "target_template_identity_unproven", "Evidence does not bind this output to the independently audited template hash"))
            for slide_number, slide in enumerate(prs.slides, start=1):
                actual_signature = layout_signature(slide.slide_layout)
                matches = [candidate for candidate in target_signatures if candidate == actual_signature]
                template_check["slide_checks"].append({"slide": slide_number, "signature": actual_signature, "matches_target_template": bool(matches)})
                if not matches:
                    issues.append(issue("error", "wrong_target_layout_or_theme", "Slide layout/placeholder/theme signature is absent from the required target template", slide_number, actual_signature=actual_signature))
            template_check["performed"] = len(template_check["slide_checks"]) == slide_count and all(item["matches_target_template"] for item in template_check["slide_checks"])
            template_check["accepted"] = template_check["performed"] and len(issues) == template_issue_start
        except Exception as exc:
            issues.append(issue("error", "template_audit_failed", f"Cannot audit target template: {exc}"))
            template_check["error"] = str(exc)

    if requirements:
        if requirements.get("expected_duration_sec") is not None:
            expected_duration = requirements.get("expected_duration_sec")
            tolerance_duration = requirements.get("duration_tolerance_sec", 0)
            valid_expected = isinstance(expected_duration, (int, float)) and not isinstance(expected_duration, bool) and expected_duration > 0
            valid_tolerance = isinstance(tolerance_duration, (int, float)) and not isinstance(tolerance_duration, bool) and tolerance_duration >= 0
            if not valid_expected or not valid_tolerance:
                issues.append(issue("error", "invalid_duration_requirement", "expected_duration_sec must be positive and duration_tolerance_sec nonnegative"))
            else:
                pages = evidence.get("slides", []) if evidence and isinstance(evidence.get("slides"), list) else []
                durations = [page.get("duration_sec") for page in pages if isinstance(page, dict)]
                if len(durations) != slide_count or any(not isinstance(value, (int, float)) or isinstance(value, bool) or value <= 0 for value in durations):
                    issues.append(issue("error", "slide_duration_missing", "Every slide requires a positive duration_sec when total duration is constrained"))
                else:
                    actual_duration = sum(durations)
                    requirement_checks["actual_duration_sec"] = actual_duration
                    requirement_checks["allowed_duration_range_sec"] = [max(0, expected_duration - tolerance_duration), expected_duration + tolerance_duration]
                    if not expected_duration - tolerance_duration <= actual_duration <= expected_duration + tolerance_duration:
                        issues.append(issue("error", "duration_requirement_failed", f"Planned {actual_duration:g}s is outside {expected_duration:g}s ± {tolerance_duration:g}s"))
        if requirements.get("require_notes"):
            missing_notes = [record["slide"] for record in slide_records if record["notes_characters"] <= 0]
            requirement_checks["slides_without_notes"] = missing_notes
            if missing_notes:
                issues.append(issue("error", "required_notes_missing", "Slides lack speaker notes", missing_notes=missing_notes))

    for layout_name, positions in title_positions.items():
        if len(positions) < 3:
            continue
        common_position, common_count = Counter(positions).most_common(1)[0]
        if common_count < math.ceil(len(positions) * 0.75):
            issues.append(issue("warning", "inconsistent_title_positions", f"Title positions vary within layout {layout_name!r}; inspect manual position drift", title_geometry_counts={str(k): v for k, v in Counter(positions).items()}))

    external = package_external_relationships(path)
    errors = sum(item["severity"] == "error" for item in issues)
    warnings = sum(item["severity"] == "warning" for item in issues)
    status = "fail" if errors else "review" if warnings else "pass"
    report = {
        "schema_version": "1.0",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "pptx": str(path),
        "sha256": sha256_file(path),
        "python_pptx_version": pptx.__version__,
        "status": status,
        "summary": {"slides": slide_count, "errors": errors, "warnings": warnings, "masters": len(prs.slide_masters), "package_parts": package_parts},
        "slide_size_in": [prs.slide_width / 914400, prs.slide_height / 914400],
        "masters": [{"index": index, "name": master.name, "part": str(master.part.partname), "layout_count": len(master.slide_layouts)} for index, master in enumerate(prs.slide_masters)],
        "slides": slide_records,
        "evidence_coverage": evidence_coverage,
        "target_template_check": template_check,
        "case_requirement_checks": requirement_checks,
        "explicit_fonts": dict(all_font_names),
        "external_relationships": external,
        "issues": issues,
        "limitations": [
            "Text overflow and overlap checks are heuristics, not a replacement for rendered review.",
            "Master/layout ancestry proves package inheritance, not correct scientific template usage.",
            "Scientific claim correctness requires comparison with original sources.",
            "Notes and grouped/embedded objects may need application-specific inspection.",
        ],
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"out": str(args.out), "status": status, "errors": errors, "warnings": warnings}, ensure_ascii=False))
    return 2 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
