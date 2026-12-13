#!/usr/bin/env python3
"""Replace only explicitly identified SVG <text> elements.

The JSON plan is an array of objects with `id` and `lines`. Optional `x`, `y`,
`line_height`, and `attrs` control only that target text element. Example:
[{"id":"activation-label","lines":["活化能","Activation energy"],
  "x":700,"y":260,"line_height":34,
  "attrs":{"font-size":"24","text-anchor":"middle"}}]
"""

import argparse
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

SVG_NS = "http://www.w3.org/2000/svg"
XML_NS = "http://www.w3.org/XML/1998/namespace"


def register_namespaces(source):
    for event, value in ET.iterparse(source, events=("start-ns",)):
        prefix, uri = value
        ET.register_namespace(prefix or "", uri)


def scalar(value, field):
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise ValueError(f"{field} must be a string or number")
    return str(value)


def replace_text(source, output, replacements):
    if not isinstance(replacements, list) or not replacements:
        raise ValueError("replacement plan must be a non-empty array")
    register_namespaces(source)
    tree = ET.parse(source)
    root = tree.getroot()
    by_id = {}
    for element in root.iter():
        element_id = element.get("id")
        if element_id:
            if element_id in by_id:
                raise ValueError(f"duplicate SVG id: {element_id}")
            by_id[element_id] = element

    planned = set()
    for index, item in enumerate(replacements):
        if not isinstance(item, dict):
            raise ValueError(f"replacement at index {index} must be an object")
        element_id = item.get("id")
        lines = item.get("lines")
        if not isinstance(element_id, str) or not element_id:
            raise ValueError(f"replacement at index {index} lacks an id")
        if element_id in planned:
            raise ValueError(f"duplicate replacement id: {element_id}")
        planned.add(element_id)
        if not isinstance(lines, list) or not lines or not all(isinstance(line, str) and line for line in lines):
            raise ValueError(f"{element_id}: lines must be a non-empty array of non-empty strings")
        element = by_id.get(element_id)
        if element is None:
            raise ValueError(f"SVG id not found: {element_id}")
        if element.tag != f"{{{SVG_NS}}}text":
            raise ValueError(f"{element_id}: target is not an SVG text element")

        # Mutate only the authorized text node and its own typography attributes.
        for child in list(element):
            element.remove(child)
        element.text = None
        element.set(f"{{{XML_NS}}}space", "preserve")
        x = scalar(item["x"], "x") if "x" in item else element.get("x")
        y = scalar(item["y"], "y") if "y" in item else element.get("y")
        if x is not None:
            element.set("x", x)
        if y is not None:
            element.set("y", y)
        line_height = scalar(item.get("line_height", 1.2), "line_height")
        attrs = item.get("attrs", {})
        if not isinstance(attrs, dict):
            raise ValueError(f"{element_id}: attrs must be an object")
        for key, value in attrs.items():
            if key in {"id", "x", "y"}:
                raise ValueError(f"{element_id}: use dedicated fields for {key}")
            if not isinstance(key, str) or not key:
                raise ValueError(f"{element_id}: attribute names must be non-empty strings")
            element.set(key, scalar(value, f"attrs.{key}"))

        for line_index, line in enumerate(lines):
            tspan = ET.SubElement(element, f"{{{SVG_NS}}}tspan")
            if x is not None:
                tspan.set("x", x)
            if line_index == 0:
                if y is not None:
                    tspan.set("y", y)
            else:
                tspan.set("dy", line_height)
            tspan.text = line

    output.parent.mkdir(parents=True, exist_ok=True)
    tree.write(output, encoding="utf-8", xml_declaration=True, short_empty_elements=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.source.resolve() == args.output.resolve():
            raise ValueError("source and output must be different files")
        with args.plan.open("r", encoding="utf-8") as handle:
            replacements = json.load(handle)
        replace_text(args.source, args.output, replacements)
    except (OSError, UnicodeError, json.JSONDecodeError, ET.ParseError, ValueError) as exc:
        print(f"SVG EDIT ERROR: {exc}", file=sys.stderr)
        return 2
    print(f"updated {len(replacements)} text element(s): {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
