#!/usr/bin/env python3
"""Compose an editable scientific SVG and audit fragment from a verified manifest.

The manifest—not the image model—controls scientific text, nodes, edges, layout,
and asset instances. Provided SVG assets are inlined; raster assets are embedded
without alteration. Standard library only.
"""

from __future__ import annotations

import argparse
import base64
import copy
import json
import math
import mimetypes
import re
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from typing import Any

SVG = "http://www.w3.org/2000/svg"
XLINK = "http://www.w3.org/1999/xlink"
ET.register_namespace("", SVG)
ET.register_namespace("xlink", XLINK)
NUMBER = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)")


def fmt(value: Any) -> str:
    number = float(value)
    return str(int(number)) if number.is_integer() else f"{number:.4f}".rstrip("0").rstrip(".")


def numeric(value: Any) -> float:
    match = NUMBER.match(str(value).strip())
    if not match:
        raise ValueError(f"invalid numeric SVG value: {value}")
    return float(match.group(0))


def tag(name: str) -> str:
    return f"{{{SVG}}}{name}"


def local_name(name: str) -> str:
    return name.rsplit("}", 1)[-1]


def add_text(parent: ET.Element, value: Any, x: float, y: float, style: dict[str, Any], options: dict[str, Any]) -> ET.Element:
    font_size = float(options.get("font_size_px", style.get("font_size_px", 24)))
    element = ET.SubElement(parent, tag("text"), {
        "x": fmt(x), "y": fmt(y),
        "text-anchor": options.get("anchor", "middle"),
        "font-family": options.get("font_family", style.get("font_family", "Arial")),
        "font-size": fmt(font_size),
        "fill": options.get("fill", style.get("text_color", "#17202A")),
    })
    lines = value if isinstance(value, list) else str(value).split("\n")
    line_height = float(options.get("line_height", 1.2))
    for index, line in enumerate(lines):
        if index == 0:
            tspan = ET.SubElement(element, tag("tspan"), {"x": fmt(x)})
        else:
            tspan = ET.SubElement(element, tag("tspan"), {"x": fmt(x), "dy": fmt(font_size * line_height)})
        tspan.text = str(line)
    return element


def prefix_asset_ids(element: ET.Element, prefix: str) -> None:
    identifiers: dict[str, str] = {}
    for index, child in enumerate(element.iter()):
        old_id = child.attrib.get("id")
        if old_id:
            identifiers[old_id] = f"{prefix}-{index}-{old_id}"
    for child in element.iter():
        if "id" in child.attrib:
            child.attrib["id"] = identifiers[child.attrib["id"]]
        for key, value in list(child.attrib.items()):
            for old_id, new_id in identifiers.items():
                if value == f"#{old_id}":
                    value = f"#{new_id}"
                value = value.replace(f"url(#{old_id})", f"url(#{new_id})")
            child.attrib[key] = value


def inline_svg_asset(parent: ET.Element, asset_path: Path, node: dict[str, Any], instance_index: int) -> None:
    asset_root = ET.parse(asset_path).getroot()
    if local_name(asset_root.tag) != "svg":
        raise ValueError(f"asset root is not SVG: {asset_path}")
    view_box = asset_root.attrib.get("viewBox")
    if view_box:
        values = [float(item) for item in re.split(r"[\s,]+", view_box.strip())]
        if len(values) != 4 or values[2] <= 0 or values[3] <= 0:
            raise ValueError(f"invalid asset viewBox: {asset_path}")
        min_x, min_y, width, height = values
    else:
        min_x = min_y = 0.0
        width, height = numeric(asset_root.attrib["width"]), numeric(asset_root.attrib["height"])
    x, y, target_width, target_height = map(float, (node["x"], node["y"], node["width"], node["height"]))
    transform = (
        f"translate({fmt(x)} {fmt(y)}) scale({fmt(target_width / width)} {fmt(target_height / height)}) "
        f"translate({fmt(-min_x)} {fmt(-min_y)})"
    )
    group = ET.SubElement(parent, tag("g"), {
        "data-asset-id": node["asset_id"], "transform": transform,
    })
    wrapper = ET.Element(tag("g"))
    for child in list(asset_root):
        wrapper.append(copy.deepcopy(child))
    prefix_asset_ids(wrapper, f"{node['asset_id']}-{instance_index}")
    for child in list(wrapper):
        group.append(child)


def embed_raster_asset(parent: ET.Element, asset_path: Path, node: dict[str, Any]) -> None:
    mime = mimetypes.guess_type(asset_path.name)[0] or "application/octet-stream"
    encoded = base64.b64encode(asset_path.read_bytes()).decode("ascii")
    ET.SubElement(parent, tag("image"), {
        "data-asset-id": node["asset_id"],
        "x": fmt(node["x"]), "y": fmt(node["y"]),
        "width": fmt(node["width"]), "height": fmt(node["height"]),
        "preserveAspectRatio": "xMidYMid meet",
        "href": f"data:{mime};base64,{encoded}",
    })


def collect_asset_styles(asset_root: ET.Element, colors: set[str], fonts: set[str], sizes: set[float], widths: set[float]) -> None:
    for element in asset_root.iter():
        declarations = dict(element.attrib)
        for item in element.attrib.get("style", "").split(";"):
            if ":" in item:
                key, value = item.split(":", 1)
                declarations[key.strip()] = value.strip()
        for key in ("fill", "stroke"):
            value = declarations.get(key)
            if value and value != "none" and not value.startswith("url("):
                colors.add(value.upper() if value.startswith("#") else value)
        if declarations.get("font-family"):
            fonts.add(declarations["font-family"])
        for key, target in (("font-size", sizes), ("stroke-width", widths)):
            if declarations.get(key):
                try:
                    target.add(numeric(declarations[key]))
                except ValueError:
                    pass


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--plan-fragment", type=Path)
    parser.add_argument("--svg-path", help="delivery-relative SVG path for plan fragment")
    parser.add_argument("--png-path", help="delivery-relative PNG path for plan fragment")
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    figure_id = manifest["figure_id"]
    width, height = float(manifest["width"]), float(manifest["height"])
    if width <= 0 or height <= 0:
        raise ValueError("canvas dimensions must be positive")
    style = manifest.get("style", {})
    font_family = style.get("font_family", "Arial")
    font_size = float(style.get("font_size_px", 24))
    stroke = style.get("stroke_color", "#34495E")
    stroke_width = float(style.get("stroke_width_px", 2))
    text_color = style.get("text_color", "#17202A")
    background = manifest.get("background", "#FFFFFF")

    root = ET.Element(tag("svg"), {
        "width": fmt(width), "height": fmt(height), "viewBox": f"0 0 {fmt(width)} {fmt(height)}",
    })
    ET.SubElement(root, tag("rect"), {"x": "0", "y": "0", "width": fmt(width), "height": fmt(height), "fill": background})
    marker_id = f"arrow-{figure_id}"
    defs = ET.SubElement(root, tag("defs"))
    marker = ET.SubElement(defs, tag("marker"), {
        "id": marker_id, "viewBox": "0 0 10 10", "refX": "9", "refY": "5",
        "markerWidth": "7", "markerHeight": "7", "orient": "auto-start-reverse",
    })
    ET.SubElement(marker, tag("path"), {"d": "M0 0 L10 5 L0 10 Z", "fill": style.get("arrow_color", stroke)})

    colors = {background, text_color, stroke, style.get("arrow_color", stroke)}
    fonts = {font_family}
    sizes = {font_size}
    widths = {stroke_width}
    asset_counts: Counter[str] = Counter()
    all_text: list[str] = []
    nodes = manifest.get("nodes", [])
    edges = manifest.get("edges", [])
    free_texts = manifest.get("texts", [])
    node_ids = [str(node["id"]) for node in nodes]
    if len(node_ids) != len(set(node_ids)):
        raise ValueError("duplicate scientific node IDs")

    for node in nodes:
        group = ET.SubElement(root, tag("g"), {"data-node-id": str(node["id"])})
        fill = node.get("fill", style.get("node_fill", "#FFFFFF"))
        node_stroke = node.get("stroke", stroke)
        node_width = float(node.get("stroke_width_px", stroke_width))
        colors.add(fill)
        colors.add(node_stroke)
        widths.add(node_width)
        x, y, node_width_px, node_height_px = map(float, (node["x"], node["y"], node["width"], node["height"]))
        shape = node.get("shape", "roundrect")
        if node.get("asset_path"):
            asset_path = Path(node["asset_path"])
            if not asset_path.is_absolute():
                asset_path = args.manifest.parent / asset_path
            asset_path = asset_path.resolve()
            asset_id = str(node["asset_id"])
            asset_counts[asset_id] += 1
            instance_index = asset_counts[asset_id]
            if asset_path.suffix.lower() == ".svg":
                asset_root = ET.parse(asset_path).getroot()
                collect_asset_styles(asset_root, colors, fonts, sizes, widths)
                inline_svg_asset(group, asset_path, node, instance_index)
            else:
                embed_raster_asset(group, asset_path, node)
        elif shape != "none":
            if shape in {"rect", "roundrect"}:
                attributes = {
                    "x": fmt(x), "y": fmt(y), "width": fmt(node_width_px), "height": fmt(node_height_px),
                    "fill": fill, "stroke": node_stroke, "stroke-width": fmt(node_width),
                }
                if shape == "roundrect":
                    attributes["rx"] = fmt(node.get("rx", 12))
                ET.SubElement(group, tag("rect"), attributes)
            elif shape in {"ellipse", "circle"}:
                attributes = {
                    "cx": fmt(x + node_width_px / 2), "cy": fmt(y + node_height_px / 2),
                    "fill": fill, "stroke": node_stroke, "stroke-width": fmt(node_width),
                }
                if shape == "circle":
                    ET.SubElement(group, tag("circle"), {**attributes, "r": fmt(min(node_width_px, node_height_px) / 2)})
                else:
                    ET.SubElement(group, tag("ellipse"), {**attributes, "rx": fmt(node_width_px / 2), "ry": fmt(node_height_px / 2)})
            else:
                raise ValueError(f"unsupported node shape: {shape}")
        if node.get("label") is not None:
            label = node["label"]
            all_text.extend(label if isinstance(label, list) else str(label).split("\n"))
            position = node.get("label_position", "center")
            label_x = x + node_width_px / 2
            if position == "below":
                label_y = y + node_height_px + float(node.get("label_offset_px", font_size * 1.4))
            elif position == "above":
                label_y = y - float(node.get("label_offset_px", font_size * 0.8))
            else:
                label_y = y + node_height_px / 2 + font_size * 0.35
            options = dict(node.get("text", {}))
            options.setdefault("font_size_px", font_size)
            label_font = options.get("font_family", font_family)
            label_size = float(options.get("font_size_px", font_size))
            label_fill = options.get("fill", text_color)
            fonts.add(label_font)
            sizes.add(label_size)
            colors.add(label_fill)
            add_text(group, label, label_x, label_y, style, options)

    for edge in edges:
        points = edge["points"]
        if len(points) < 2:
            raise ValueError(f"edge {edge['id']} needs at least two points")
        edge_color = edge.get("stroke", style.get("arrow_color", stroke))
        edge_width = float(edge.get("stroke_width_px", stroke_width))
        colors.add(edge_color)
        widths.add(edge_width)
        path_data = " ".join(("M" if index == 0 else "L") + fmt(point[0]) + " " + fmt(point[1]) for index, point in enumerate(points))
        attributes = {
            "data-edge-id": str(edge["id"]), "data-from": str(edge["from"]), "data-to": str(edge["to"]),
            "d": path_data, "fill": "none", "stroke": edge_color, "stroke-width": fmt(edge_width),
            "stroke-linecap": "round", "stroke-linejoin": "round",
        }
        end_style = edge.get("end_style", "arrow")
        if end_style == "arrow":
            attributes["marker-end"] = f"url(#{marker_id})"
        elif end_style == "bar":
            end = points[-1]
            previous = points[-2]
            dx, dy = float(end[0]) - float(previous[0]), float(end[1]) - float(previous[1])
            length = math.hypot(dx, dy)
            if length == 0:
                raise ValueError(f"edge {edge['id']} has a zero-length final segment")
            half = float(edge.get("bar_length_px", 18)) / 2
            px, py = -dy / length * half, dx / length * half
            ET.SubElement(root, tag("path"), {
                "d": f"M{fmt(float(end[0]) + px)} {fmt(float(end[1]) + py)} L{fmt(float(end[0]) - px)} {fmt(float(end[1]) - py)}",
                "fill": "none", "stroke": edge_color, "stroke-width": fmt(edge_width), "stroke-linecap": "round",
            })
        elif end_style != "none":
            raise ValueError(f"unsupported edge end_style: {end_style}")
        ET.SubElement(root, tag("path"), attributes)
        if edge.get("label") is not None:
            label_at = edge.get("label_at")
            if not label_at:
                raise ValueError(f"edge {edge['id']} with a label needs label_at")
            label = str(edge["label"])
            all_text.append(label)
            options = dict(edge.get("text", {}))
            options.setdefault("font_size_px", font_size)
            fonts.add(options.get("font_family", font_family))
            sizes.add(float(options["font_size_px"]))
            colors.add(options.get("fill", text_color))
            add_text(root, label, float(label_at[0]), float(label_at[1]), style, options)

    for text in free_texts:
        value = text["text"]
        all_text.extend(value if isinstance(value, list) else str(value).split("\n"))
        options = dict(text)
        options.setdefault("font_size_px", font_size)
        fonts.add(options.get("font_family", font_family))
        sizes.add(float(options["font_size_px"]))
        colors.add(options.get("fill", text_color))
        add_text(root, value, float(text["x"]), float(text["y"]), style, options)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    tree = ET.ElementTree(root)
    ET.indent(tree, space="  ")
    tree.write(args.output, encoding="utf-8", xml_declaration=True)

    if args.plan_fragment:
        orientation = "square" if width == height else "landscape" if width > height else "portrait"
        text_counts = Counter(item for item in all_text if item != "")
        fragment = {
            "figure_id": figure_id,
            "svg": args.svg_path or f"figures/{figure_id}.svg",
            "png": args.png_path or f"figures/{figure_id}.png",
            "width": int(width), "height": int(height), "orientation": orientation,
            "expected_node_count": len(nodes), "required_node_ids": node_ids,
            "expected_edge_count": len(edges),
            "required_edges": [{"edge_id": str(edge["id"]), "from": str(edge["from"]), "to": str(edge["to"])} for edge in edges],
            "required_text": list(dict.fromkeys(item for item in all_text if item != "")),
            "required_text_occurrences": [{"text": text, "count": count} for text, count in text_counts.items()],
            "required_assets": [{"asset_id": asset_id, "count": count} for asset_id, count in asset_counts.items()],
            "check_svg_asset_ids": True,
            "style_rules": {
                "allowed_colors": sorted(str(item).upper() if str(item).startswith("#") else str(item) for item in colors),
                "allowed_font_families": sorted(fonts),
                "allowed_font_sizes_px": sorted(sizes),
                "allowed_stroke_widths_px": sorted(widths),
            },
            "require_editable_svg": True, "require_png_svg_hash": True,
        }
        args.plan_fragment.parent.mkdir(parents=True, exist_ok=True)
        args.plan_fragment.write_text(json.dumps(fragment, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"figure_id": figure_id, "svg": str(args.output), "nodes": len(nodes), "edges": len(edges), "assets": dict(asset_counts), "text_items": len(all_text)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, ET.ParseError, json.JSONDecodeError) as exc:
        print(f"compose error: {exc}", file=sys.stderr)
        sys.exit(1)
