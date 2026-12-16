#!/usr/bin/env python3
"""Deterministic delivery audit for series-figure-consistency.

This checks files and declared structure only. It does not establish scientific
correctness or visual asset identity; those require source/result image review.
Uses only the Python standard library.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
import sys
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path
from typing import Any

HEX_256 = re.compile(r"^[0-9a-f]{64}$")
NUMBER = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)")


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def norm_text(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def load_json(path: Path, label: str, errors: list[str]) -> Any:
    try:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except FileNotFoundError:
        errors.append(f"{label}: missing JSON file: {path}")
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        errors.append(f"{label}: cannot read JSON: {exc}")
    return None


def output_path(output: Path, relative: Any, label: str, errors: list[str]) -> Path | None:
    if not isinstance(relative, str) or not relative.strip():
        errors.append(f"{label}: path must be a non-empty string")
        return None
    candidate_text = Path(relative)
    if candidate_text.is_absolute() or ".." in candidate_text.parts:
        errors.append(f"{label}: path must stay relative to output: {relative}")
        return None
    candidate = (output / candidate_text).resolve()
    try:
        candidate.relative_to(output)
    except ValueError:
        errors.append(f"{label}: resolved path escapes output: {relative}")
        return None
    return candidate


def require_file(path: Path | None, label: str, errors: list[str]) -> None:
    if path is None:
        return
    if not path.is_file():
        errors.append(f"{label}: file does not exist: {path}")


def png_dimensions(path: Path, errors: list[str]) -> tuple[int, int] | None:
    try:
        data = path.read_bytes()
    except OSError as exc:
        errors.append(f"PNG {path.name}: cannot read: {exc}")
        return None
    if len(data) < 33 or data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        errors.append(f"PNG {path.name}: invalid signature or IHDR")
        return None
    width, height = struct.unpack(">II", data[16:24])
    if width <= 0 or height <= 0:
        errors.append(f"PNG {path.name}: invalid dimensions {width}x{height}")
        return None
    if not data.rstrip().endswith(b"IEND\xaeB`\x82"):
        errors.append(f"PNG {path.name}: missing IEND chunk")
        return None
    return width, height


def png_source_svg_hash(path: Path, errors: list[str]) -> str | None:
    """Read the preview provenance key and validate every PNG chunk CRC."""
    try:
        data = path.read_bytes()
    except OSError as exc:
        errors.append(f"PNG {path.name}: cannot read provenance: {exc}")
        return None
    key = b"Source-SVG-SHA256\0"
    found = None
    offset = 8
    while offset + 12 <= len(data):
        length = struct.unpack(">I", data[offset:offset + 4])[0]
        kind = data[offset + 4:offset + 8]
        payload = data[offset + 8:offset + 8 + length]
        crc_offset = offset + 8 + length
        if crc_offset + 4 > len(data):
            errors.append(f"PNG {path.name}: truncated {kind!r} chunk")
            return found
        actual_crc = struct.unpack(">I", data[crc_offset:crc_offset + 4])[0]
        expected_crc = zlib.crc32(kind + payload) & 0xFFFFFFFF
        if actual_crc != expected_crc:
            errors.append(f"PNG {path.name}: CRC mismatch in {kind.decode('ascii', errors='replace')} chunk")
        if kind == b"tEXt" and payload.startswith(key):
            candidate = payload[len(key):].decode("ascii", errors="replace")
            if HEX_256.fullmatch(candidate):
                found = candidate
        offset = crc_offset + 4
        if kind == b"IEND":
            break
    return found


def numeric_length(value: str | None) -> float | None:
    if not value:
        return None
    match = NUMBER.match(value.strip())
    return float(match.group(0)) if match else None


def svg_details(path: Path, errors: list[str]) -> dict[str, Any] | None:
    try:
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError) as exc:
        errors.append(f"SVG {path.name}: cannot parse XML: {exc}")
        return None
    if local_name(root.tag) != "svg":
        errors.append(f"SVG {path.name}: root element is not svg")
        return None

    nodes: list[str] = []
    edges: list[str] = []
    edge_endpoints: dict[str, tuple[str | None, str | None]] = {}
    asset_ids: list[str] = []
    visible_count = 0
    text_parts: list[str] = []
    external_images: list[str] = []
    colors: set[str] = set()
    font_families: set[str] = set()
    font_sizes: set[float] = set()
    stroke_widths: set[float] = set()
    visible_tags = {"path", "rect", "circle", "ellipse", "line", "polyline", "polygon", "text", "use"}

    def visit(element: ET.Element, parent_visible: bool) -> None:
        nonlocal visible_count
        kind = local_name(element.tag)
        declarations: dict[str, str] = {}
        for item in element.attrib.get("style", "").split(";"):
            if ":" in item:
                key, value = item.split(":", 1)
                declarations[key.strip()] = value.strip()
        for key in ("display", "visibility", "opacity", "fill", "stroke", "font-family", "font-size", "stroke-width"):
            if key in element.attrib:
                declarations[key] = element.attrib[key].strip()
        hidden = (
            not parent_visible
            or kind in {"defs", "symbol"}
            or declarations.get("display") == "none"
            or declarations.get("visibility") in {"hidden", "collapse"}
            or declarations.get("opacity") == "0"
        )
        visible = not hidden
        if visible:
            if "data-node-id" in element.attrib:
                nodes.append(element.attrib["data-node-id"])
            if "data-edge-id" in element.attrib:
                edge_id = element.attrib["data-edge-id"]
                edges.append(edge_id)
                edge_endpoints[edge_id] = (element.attrib.get("data-from"), element.attrib.get("data-to"))
            if "data-asset-id" in element.attrib:
                asset_ids.append(element.attrib["data-asset-id"])
            if kind in visible_tags:
                visible_count += 1
            if kind == "text":
                text_parts.append("".join(element.itertext()))
            if kind == "image":
                href = element.attrib.get("href") or element.attrib.get("{http://www.w3.org/1999/xlink}href")
                if href and not href.startswith("data:"):
                    external_images.append(href)
            for key in ("fill", "stroke"):
                value = declarations.get(key)
                if value and value != "none":
                    colors.add(value.upper() if value.startswith("#") else value)
            if declarations.get("font-family"):
                font_families.add(norm_text(declarations["font-family"]))
            if declarations.get("font-size"):
                value = numeric_length(declarations["font-size"])
                if value is not None:
                    font_sizes.add(value)
            if declarations.get("stroke-width"):
                value = numeric_length(declarations["stroke-width"])
                if value is not None:
                    stroke_widths.add(value)
        for child in list(element):
            visit(child, visible)

    visit(root, True)

    width = numeric_length(root.attrib.get("width"))
    height = numeric_length(root.attrib.get("height"))
    view_box = root.attrib.get("viewBox")
    if view_box:
        try:
            values = [float(item) for item in re.split(r"[\s,]+", view_box.strip())]
            if len(values) == 4 and values[2] > 0 and values[3] > 0:
                width, height = values[2], values[3]
        except ValueError:
            errors.append(f"SVG {path.name}: invalid viewBox")
    if not width or not height or width <= 0 or height <= 0:
        errors.append(f"SVG {path.name}: missing usable width/height or viewBox")

    duplicates = sorted({item for item in nodes + edges if (nodes + edges).count(item) > 1})
    if duplicates:
        errors.append(f"SVG {path.name}: duplicate node/edge IDs: {duplicates}")
    return {
        "width": width,
        "height": height,
        "nodes": nodes,
        "edges": edges,
        "edge_endpoints": edge_endpoints,
        "asset_ids": asset_ids,
        "text": norm_text(" ".join(text_parts)),
        "text_elements": [norm_text(item) for item in text_parts],
        "visible_count": visible_count,
        "external_images": external_images,
        "colors": colors,
        "font_families": font_families,
        "font_sizes": font_sizes,
        "stroke_widths": stroke_widths,
    }


def orientation(width: float, height: float) -> str:
    if width == height:
        return "square"
    return "landscape" if width > height else "portrait"


def dotted_field(document: Any, dotted: str) -> tuple[bool, Any]:
    current = document
    for part in dotted.split("."):
        if not isinstance(current, dict) or part not in current:
            return False, None
        current = current[part]
    return True, current


def matches_json_type(value: Any, expected: str) -> bool:
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "null":
        return value is None
    return True


def audit_value_spec(value: Any, spec: dict[str, Any], label: str, errors: list[str]) -> None:
    expected_type = spec.get("type")
    if isinstance(expected_type, str) and not matches_json_type(value, expected_type):
        errors.append(f"{label}: expected type {expected_type}, got {type(value).__name__}")
        return
    if "enum" in spec:
        choices = spec["enum"]
        if not isinstance(choices, list):
            errors.append(f"{label}: enum specification must be an array")
        elif value not in choices:
            errors.append(f"{label}: value {value!r} not in allowed enum {choices}")
    if isinstance(value, list):
        item_type = spec.get("item_type")
        item_fields = spec.get("item_required_fields", [])
        for index, item in enumerate(value):
            item_label = f"{label}[{index}]"
            if isinstance(item_type, str) and not matches_json_type(item, item_type):
                errors.append(f"{item_label}: expected type {item_type}, got {type(item).__name__}")
            if isinstance(item_fields, list) and isinstance(item, dict):
                for field in item_fields:
                    audit_field_spec(item, field, item_label, errors)


def audit_field_spec(document: dict[str, Any], spec: Any, prefix: str, errors: list[str]) -> None:
    if isinstance(spec, str):
        spec = {"path": spec}
    if not isinstance(spec, dict) or not isinstance(spec.get("path"), str):
        errors.append(f"{prefix}: malformed required field specification {spec!r}")
        return
    path = spec["path"]
    found, value = dotted_field(document, path)
    label = f"{prefix}.{path}" if prefix else path
    if not found:
        errors.append(f"{label}: missing required field")
        return
    audit_value_spec(value, spec, label, errors)


def audit_result_figures(
    result: dict[str, Any], result_spec: dict[str, Any], figures: list[dict[str, Any]],
    output: Path, errors: list[str],
) -> None:
    path = result_spec.get("figures_path")
    if path is None:
        return
    found, entries = dotted_field(result, path) if isinstance(path, str) else (False, None)
    if not found or not isinstance(entries, list):
        errors.append(f"result.{path}: must be an array for figure cross-check")
        return
    id_field = result_spec.get("figure_id_field", "figure_id")
    expected = {item.get("figure_id"): item for item in figures if isinstance(item, dict)}
    actual_entries: dict[str, dict[str, Any]] = {}
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict) or not isinstance(entry.get(id_field), str):
            errors.append(f"result.{path}[{index}]: missing string {id_field}")
            continue
        figure_id = entry[id_field]
        if figure_id in actual_entries:
            errors.append(f"result.{path}: duplicate figure_id {figure_id}")
        actual_entries[figure_id] = entry
    missing = sorted(set(expected) - set(actual_entries))
    extra = sorted(set(actual_entries) - set(expected))
    if missing:
        errors.append(f"result.{path}: missing figure IDs {missing}")
    if extra:
        errors.append(f"result.{path}: unexpected figure IDs {extra}")
    for figure_id, entry in actual_entries.items():
        figure = expected.get(figure_id)
        if not figure:
            continue
        for kind in ("svg", "png"):
            if not figure.get(kind):
                continue
            field = result_spec.get(f"figure_{kind}_field", kind)
            actual_path = entry.get(field)
            expected_path = figure[kind]
            if actual_path != expected_path:
                errors.append(
                    f"result.{path}.{figure_id}.{field}: {actual_path!r}, expected {expected_path!r}"
                )
            resolved = output_path(output, actual_path, f"result {figure_id}.{field}", errors)
            require_file(resolved, f"result {figure_id}.{field}", errors)


def audit_asset_map(
    document: Any,
    case_id: str,
    figures: list[dict[str, Any]],
    output: Path,
    errors: list[str],
) -> None:
    if not isinstance(document, dict):
        errors.append("asset map: root must be an object")
        return
    if "case_id" in document and document["case_id"] != case_id:
        errors.append("asset map: case_id does not match production plan")
    assets = document.get("assets")
    mappings = document.get("figures")
    if not isinstance(assets, list) or not isinstance(mappings, list):
        errors.append("asset map: assets and figures must be arrays")
        return

    known_assets: set[str] = set()
    for index, asset in enumerate(assets):
        label = f"asset map assets[{index}]"
        if not isinstance(asset, dict) or not isinstance(asset.get("asset_id"), str):
            errors.append(f"{label}: missing string asset_id")
            continue
        asset_id = asset["asset_id"]
        if asset_id in known_assets:
            errors.append(f"{label}: duplicate asset_id {asset_id}")
        known_assets.add(asset_id)
        digest = asset.get("sha256")
        if not isinstance(digest, str) or not HEX_256.fullmatch(digest):
            errors.append(f"{label}: sha256 must be 64 lowercase hex characters")
            digest = None
        asset_file: Path | None = None
        if asset.get("output_path") is not None:
            asset_file = output_path(output, asset.get("output_path"), label + ".output_path", errors)
            require_file(asset_file, label + ".output_path", errors)
        elif isinstance(asset.get("source_path"), str) and Path(asset["source_path"]).is_absolute():
            asset_file = Path(asset["source_path"])
            require_file(asset_file, label + ".source_path", errors)
        if asset_file is not None and asset_file.is_file() and digest:
            actual = hashlib.sha256(asset_file.read_bytes()).hexdigest()
            if actual != digest:
                errors.append(f"{label}: SHA-256 mismatch for {asset_id}")

    by_figure: dict[str, list[dict[str, Any]]] = {}
    for index, mapping in enumerate(mappings):
        if not isinstance(mapping, dict) or not isinstance(mapping.get("figure_id"), str):
            errors.append(f"asset map figures[{index}]: missing string figure_id")
            continue
        objects = mapping.get("objects")
        if not isinstance(objects, list):
            errors.append(f"asset map figures[{index}]: objects must be an array")
            continue
        figure_id = mapping["figure_id"]
        if figure_id in by_figure:
            errors.append(f"asset map figures[{index}]: duplicate figure_id {figure_id}")
        valid_objects = []
        for object_index, item in enumerate(objects):
            if not isinstance(item, dict):
                errors.append(f"asset map {figure_id}.objects[{object_index}]: must be an object")
                continue
            count = item.get("count")
            if not isinstance(count, int) or isinstance(count, bool) or count < 0:
                errors.append(f"asset map {figure_id}.objects[{object_index}]: count must be a non-negative integer")
                continue
            valid_objects.append(item)
        by_figure[figure_id] = valid_objects

    for figure in figures:
        figure_id = figure.get("figure_id")
        requirements = figure.get("required_assets", [])
        if not requirements:
            continue
        objects = by_figure.get(figure_id, [])
        for requirement in requirements:
            if not isinstance(requirement, dict):
                errors.append(f"asset map {figure_id}: malformed required_assets entry")
                continue
            asset_id = requirement.get("asset_id")
            expected = requirement.get("count")
            if asset_id not in known_assets:
                errors.append(f"asset map {figure_id}: undefined required asset {asset_id}")
            actual = sum(item.get("count", 0) for item in objects if item.get("asset_id") == asset_id)
            if actual != expected:
                errors.append(
                    f"asset map {figure_id}: asset {asset_id} count {actual}, expected {expected}"
                )


def audit_cross_figure_consistency(
    figure_styles: dict[str, dict[str, Any]],
    style_config: Any,
    errors: list[str],
) -> None:
    """Detect clear cross-figure style drift (series-consistency dimension).

    Lenient by design: only flags a figure whose fonts share NONE of the declared
    series fonts and that has no registered override. Semantic colors and
    per-figure sizes are intentionally not compared, to avoid false positives.
    """
    if len(figure_styles) < 2 or not isinstance(style_config, dict):
        return
    typography = style_config.get("typography")
    if not isinstance(typography, dict):
        return

    def norm_font(value: Any) -> str:
        return re.sub(r"\s+", " ", str(value).strip().strip("'\"")).lower()

    shared_raw: list[str] = []
    family = typography.get("font_family")
    if isinstance(family, str) and family.strip():
        shared_raw.append(family)
    fallbacks = typography.get("fallbacks", [])
    if isinstance(fallbacks, list):
        shared_raw.extend(item for item in fallbacks if isinstance(item, str) and item.strip())
    shared = {norm_font(item) for item in shared_raw}
    if not shared:
        return
    overrides = style_config.get("figure_overrides", {})
    if not isinstance(overrides, dict):
        overrides = {}
    for figure_id, info in figure_styles.items():
        used = {norm_font(item) for item in info.get("font_families", set()) if str(item).strip()}
        if not used or (used & shared):
            continue
        override = overrides.get(figure_id)
        if isinstance(override, dict) and override.get("font_family"):
            continue
        errors.append(
            f"cross-figure {figure_id}: fonts {sorted(used)} share none of the series fonts "
            f"{sorted(shared)}; use the shared font or register a figure_overrides entry"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", required=True, type=Path, help="production_plan.json")
    parser.add_argument("--output", required=True, type=Path, help="delivery directory")
    args = parser.parse_args()

    errors: list[str] = []
    checked_files: set[Path] = set()
    plan = load_json(args.plan, "production plan", errors)
    if not isinstance(plan, dict):
        errors.append("production plan: root must be an object")
        print(json.dumps({"passed": False, "errors": errors}, ensure_ascii=False, indent=2))
        return 1

    case_id = plan.get("case_id")
    if not isinstance(case_id, str) or not case_id:
        errors.append("production plan: case_id must be a non-empty string")
        case_id = ""
    output = args.output.resolve()
    figures = plan.get("figures")
    if not isinstance(figures, list) or not figures:
        errors.append("production plan: figures must be a non-empty array")
        figures = []

    required = plan.get("required_files", [])
    if not isinstance(required, list):
        errors.append("production plan: required_files must be an array")
        required = []
    dynamic_paths = list(required)
    for figure in figures:
        if isinstance(figure, dict):
            dynamic_paths.extend(figure.get(key) for key in ("svg", "png") if figure.get(key) is not None)
    for key, default in (("asset_map", "asset_map.json"), ("style_config", "style_config.json")):
        value = plan.get(key, default)
        if value is not None:
            dynamic_paths.append(value)
    result_spec = plan.get("result", {"path": "result.json", "required_fields": ["case_id"]})
    if not isinstance(result_spec, dict):
        errors.append("production plan: result must be an object")
        result_spec = {"path": "result.json", "required_fields": ["case_id"]}
    dynamic_paths.append(result_spec.get("path", "result.json"))

    for index, relative in enumerate(dynamic_paths):
        path = output_path(output, relative, f"required file[{index}]", errors)
        if path is not None:
            require_file(path, f"required file {relative}", errors)
            checked_files.add(path)

    result_path = output_path(output, result_spec.get("path", "result.json"), "result.path", errors)
    result = load_json(result_path, "result", errors) if result_path and result_path.is_file() else None
    if result is not None:
        if not isinstance(result, dict):
            errors.append("result: root must be an object")
        else:
            if result.get("case_id") != case_id:
                errors.append("result: case_id does not match production plan")
            fields = result_spec.get("required_fields", ["case_id"])
            if not isinstance(fields, list):
                errors.append("production plan: result.required_fields must be an array")
            else:
                for field in fields:
                    audit_field_spec(result, field, "result", errors)
            audit_result_figures(result, result_spec, figures, output, errors)

    style_config_document: Any = None
    for key, default in (("asset_map", "asset_map.json"), ("style_config", "style_config.json")):
        relative = plan.get(key, default)
        if relative is None:
            continue
        path = output_path(output, relative, key, errors)
        document = load_json(path, key, errors) if path and path.is_file() else None
        if document is not None and key == "asset_map":
            audit_asset_map(document, case_id, figures, output, errors)
        if document is not None and key == "style_config":
            if not isinstance(document, dict):
                errors.append("style config: root must be an object")
            else:
                style_config_document = document
                if "case_id" in document and document["case_id"] != case_id:
                    errors.append("style config: case_id does not match production plan")

    figure_styles: dict[str, dict[str, Any]] = {}
    for index, figure in enumerate(figures):
        if not isinstance(figure, dict) or not isinstance(figure.get("figure_id"), str):
            errors.append(f"figures[{index}]: missing string figure_id")
            continue
        figure_id = figure["figure_id"]
        expected_width = figure.get("width")
        expected_height = figure.get("height")
        expected_orientation = figure.get("orientation")
        svg_info = None
        svg_hash = None
        png_size = None
        embedded_svg_hash = None

        if figure.get("svg"):
            path = output_path(output, figure["svg"], f"{figure_id}.svg", errors)
            if path and path.is_file():
                svg_hash = hashlib.sha256(path.read_bytes()).hexdigest()
                svg_info = svg_details(path, errors)
                if svg_info:
                    figure_styles[figure_id] = svg_info
                    required_nodes = figure.get("required_node_ids", [])
                    required_edge_ids = set(figure.get("required_edge_ids", []))
                    edge_requirements = figure.get("required_edges", [])
                    for requirement in edge_requirements:
                        if isinstance(requirement, dict) and isinstance(requirement.get("edge_id"), str):
                            required_edge_ids.add(requirement["edge_id"])
                        else:
                            errors.append(f"{figure_id} SVG: malformed required_edges entry")
                    missing_nodes = sorted(set(required_nodes) - set(svg_info["nodes"]))
                    missing_edges = sorted(required_edge_ids - set(svg_info["edges"]))
                    if missing_nodes:
                        errors.append(f"{figure_id} SVG: missing node IDs {missing_nodes}")
                    if missing_edges:
                        errors.append(f"{figure_id} SVG: missing edge IDs {missing_edges}")
                    expected_count = figure.get("expected_node_count")
                    if expected_count is not None and len(svg_info["nodes"]) != expected_count:
                        errors.append(
                            f"{figure_id} SVG: node count {len(svg_info['nodes'])}, expected {expected_count}"
                        )
                    expected_edge_count = figure.get("expected_edge_count")
                    if expected_edge_count is not None and len(svg_info["edges"]) != expected_edge_count:
                        errors.append(
                            f"{figure_id} SVG: edge count {len(svg_info['edges'])}, expected {expected_edge_count}"
                        )
                    for requirement in edge_requirements:
                        if not isinstance(requirement, dict) or not isinstance(requirement.get("edge_id"), str):
                            continue
                        edge_id = requirement["edge_id"]
                        actual = svg_info["edge_endpoints"].get(edge_id)
                        expected = (requirement.get("from"), requirement.get("to"))
                        if actual is not None and actual != expected:
                            errors.append(
                                f"{figure_id} SVG: edge {edge_id} endpoints {actual}, expected {expected}"
                            )
                    for text in figure.get("required_text", []):
                        if norm_text(str(text)) not in svg_info["text"]:
                            errors.append(f"{figure_id} SVG: missing required text {text!r}")
                    for occurrence in figure.get("required_text_occurrences", []):
                        if not isinstance(occurrence, dict) or "text" not in occurrence:
                            errors.append(f"{figure_id} SVG: malformed required_text_occurrences entry")
                            continue
                        target = norm_text(str(occurrence["text"]))
                        actual = sum(item.count(target) for item in svg_info["text_elements"])
                        expected = occurrence.get("count")
                        if actual != expected:
                            errors.append(
                                f"{figure_id} SVG: text {target!r} occurs {actual} times, expected {expected}"
                            )
                    if figure.get("check_svg_asset_ids", True):
                        for requirement in figure.get("required_assets", []):
                            if not isinstance(requirement, dict):
                                continue
                            asset_id = requirement.get("asset_id")
                            actual = svg_info["asset_ids"].count(asset_id)
                            expected = requirement.get("count")
                            if actual != expected:
                                errors.append(
                                    f"{figure_id} SVG: asset {asset_id} instances {actual}, expected {expected}"
                                )
                    style_rules = figure.get("style_rules", {})
                    if not isinstance(style_rules, dict):
                        errors.append(f"{figure_id} SVG: style_rules must be an object")
                        style_rules = {}
                    if "allowed_colors" in style_rules:
                        allowed = {str(item).upper() if str(item).startswith("#") else str(item) for item in style_rules["allowed_colors"]}
                        unexpected = sorted(svg_info["colors"] - allowed)
                        if unexpected:
                            errors.append(f"{figure_id} SVG: colors outside shared style rules {unexpected}")
                    if "allowed_font_families" in style_rules:
                        allowed = set(style_rules["allowed_font_families"])
                        unexpected = sorted(svg_info["font_families"] - allowed)
                        if unexpected:
                            errors.append(f"{figure_id} SVG: fonts outside shared style rules {unexpected}")
                    if "allowed_font_sizes_px" in style_rules:
                        allowed = {float(item) for item in style_rules["allowed_font_sizes_px"]}
                        unexpected = sorted(svg_info["font_sizes"] - allowed)
                        if unexpected:
                            errors.append(f"{figure_id} SVG: font sizes outside shared style rules {unexpected}")
                    if "allowed_stroke_widths_px" in style_rules:
                        allowed = {float(item) for item in style_rules["allowed_stroke_widths_px"]}
                        unexpected = sorted(svg_info["stroke_widths"] - allowed)
                        if unexpected:
                            errors.append(f"{figure_id} SVG: stroke widths outside shared style rules {unexpected}")
                    if figure.get("require_editable_svg", True) and svg_info["visible_count"] == 0:
                        errors.append(f"{figure_id} SVG: no visible editable vector/text elements")
                    for href in svg_info["external_images"]:
                        if href.startswith("/") or ".." in Path(href).parts:
                            errors.append(f"{figure_id} SVG: non-portable image reference {href}")
                        elif not (path.parent / href).resolve().is_file():
                            errors.append(f"{figure_id} SVG: missing image reference {href}")

        if figure.get("png"):
            path = output_path(output, figure["png"], f"{figure_id}.png", errors)
            if path and path.is_file():
                png_size = png_dimensions(path, errors)
                if png_size:
                    embedded_svg_hash = png_source_svg_hash(path, errors)
                if png_size and expected_width is not None and expected_height is not None:
                    if png_size != (expected_width, expected_height):
                        errors.append(
                            f"{figure_id} PNG: dimensions {png_size}, expected {(expected_width, expected_height)}"
                        )

        dimensions = None
        if svg_info and svg_info["width"] and svg_info["height"]:
            dimensions = (svg_info["width"], svg_info["height"])
        elif png_size:
            dimensions = png_size
        if dimensions and expected_orientation:
            actual_orientation = orientation(*dimensions)
            if actual_orientation != expected_orientation:
                errors.append(
                    f"{figure_id}: orientation {actual_orientation}, expected {expected_orientation}"
                )
        if svg_hash and png_size and figure.get("require_png_svg_hash", True):
            if embedded_svg_hash != svg_hash:
                errors.append(
                    f"{figure_id} PNG: Source-SVG-SHA256 does not match final SVG; render the final SVG again"
                )
        if svg_info and png_size and svg_info["width"] and svg_info["height"]:
            svg_ratio = svg_info["width"] / svg_info["height"]
            png_ratio = png_size[0] / png_size[1]
            if abs(svg_ratio - png_ratio) / max(svg_ratio, png_ratio) > 0.01:
                errors.append(f"{figure_id}: SVG and PNG aspect ratios differ by more than 1%")

    if plan.get("cross_figure_check", True):
        audit_cross_figure_consistency(figure_styles, style_config_document, errors)

    summary = {
        "passed": not errors,
        "case_id": case_id,
        "figures_declared": len(figures),
        "files_checked": len(checked_files),
        "errors": errors,
        "visual_review_required": True,
        "scope": "structural audit only; not proof of scientific or visual correctness",
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
