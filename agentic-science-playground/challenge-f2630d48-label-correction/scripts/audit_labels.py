#!/usr/bin/env python3
"""Mechanically audit exact label strings and final-image prerequisites.

This standard-library helper supplements, but never performs, visual inspection.
The agent must populate `observed` and the three pass fields from the actual image.
"""

import argparse
import json
import struct
import sys
from pathlib import Path


def image_info(path):
    """Return basic format/dimension information or raise ValueError."""
    if not path.is_file():
        raise ValueError(f"image does not exist: {path}")
    data = path.read_bytes()
    if len(data) < 12:
        raise ValueError("image file is empty or too short")
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        if len(data) < 24 or data[12:16] != b"IHDR":
            raise ValueError("invalid PNG header")
        width, height = struct.unpack(">II", data[16:24])
        return {"format": "png", "width": width, "height": height, "bytes": len(data)}
    if data.startswith(b"\xff\xd8"):
        index = 2
        while index + 9 < len(data):
            if data[index] != 0xFF:
                index += 1
                continue
            while index < len(data) and data[index] == 0xFF:
                index += 1
            if index >= len(data):
                break
            marker = data[index]
            index += 1
            if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
                continue
            if index + 2 > len(data):
                break
            segment_length = struct.unpack(">H", data[index:index + 2])[0]
            if segment_length < 2 or index + segment_length > len(data):
                break
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
                          0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                if segment_length < 7:
                    break
                height, width = struct.unpack(">HH", data[index + 3:index + 7])
                return {"format": "jpeg", "width": width, "height": height, "bytes": len(data)}
            index += segment_length
        raise ValueError("JPEG dimensions could not be read")
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return {"format": "webp", "width": None, "height": None, "bytes": len(data)}
    if data.startswith((b"GIF87a", b"GIF89a")):
        width, height = struct.unpack("<HH", data[6:10])
        return {"format": "gif", "width": width, "height": height, "bytes": len(data)}
    prefix = data[:1024].lstrip().lower()
    if prefix.startswith(b"<svg") or (prefix.startswith(b"<?xml") and b"<svg" in prefix):
        return {"format": "svg", "width": None, "height": None, "bytes": len(data)}
    raise ValueError("unrecognized image format (expected PNG, JPEG, WebP, GIF, or SVG)")


def first_difference(expected, observed):
    if observed is None:
        return {"kind": "missing_observation"}
    limit = min(len(expected), len(observed))
    for index in range(limit):
        if expected[index] != observed[index]:
            return {
                "kind": "character_mismatch",
                "index": index,
                "expected": expected[index],
                "observed": observed[index],
                "expected_codepoint": f"U+{ord(expected[index]):04X}",
                "observed_codepoint": f"U+{ord(observed[index]):04X}",
            }
    if len(expected) != len(observed):
        return {
            "kind": "length_mismatch",
            "expected_length": len(expected),
            "observed_length": len(observed),
            "first_extra_or_missing_index": limit,
        }
    return None


def audit(plan):
    errors = []
    for field in ("case_id", "language", "image", "labels"):
        if field not in plan:
            errors.append(f"missing plan field: {field}")
    if errors:
        raise ValueError("; ".join(errors))
    if not isinstance(plan["case_id"], str) or not plan["case_id"]:
        raise ValueError("case_id must be a non-empty string")
    if not isinstance(plan["labels"], list) or not plan["labels"]:
        raise ValueError("labels must be a non-empty array")

    info = image_info(Path(plan["image"]))
    canvas = plan.get("canvas")
    canvas_match = True
    if canvas is not None:
        if not isinstance(canvas, dict):
            raise ValueError("canvas must be an object with width and height")
        expected_width = canvas.get("width")
        expected_height = canvas.get("height")
        if not isinstance(expected_width, int) or expected_width <= 0:
            raise ValueError("canvas.width must be a positive integer")
        if not isinstance(expected_height, int) or expected_height <= 0:
            raise ValueError("canvas.height must be a positive integer")
        if info["width"] is None or info["height"] is None:
            raise ValueError("canvas check requires an image format with readable dimensions")
        canvas_match = (info["width"] == expected_width and info["height"] == expected_height)
    results = []
    seen = set()
    for position, label in enumerate(plan["labels"]):
        if not isinstance(label, dict):
            raise ValueError(f"label at index {position} is not an object")
        label_id = label.get("id")
        if not isinstance(label_id, str) or not label_id:
            raise ValueError(f"label at index {position} lacks a non-empty string id")
        if label_id in seen:
            raise ValueError(f"duplicate label id: {label_id}")
        seen.add(label_id)
        target = label.get("target")
        observed = label.get("observed")
        if not isinstance(target, str) or not target:
            raise ValueError(f"{label_id}: target must be a non-empty string")
        if observed is not None and not isinstance(observed, str):
            raise ValueError(f"{label_id}: observed must be a string or null")
        difference = first_difference(target, observed)
        checks = {}
        for field in ("text_pass", "layout_pass", "preservation_pass"):
            value = label.get(field)
            if not isinstance(value, bool):
                raise ValueError(f"{label_id}: {field} must be boolean")
            checks[field] = value
        label_pass = difference is None and all(checks.values())
        results.append({
            "id": label_id,
            "object": label.get("object", ""),
            "target": target,
            "observed": observed,
            "text_exact_match": difference is None,
            "difference": difference,
            **checks,
            "pass": label_pass,
            "notes": label.get("notes", ""),
        })
    return {
        "case_id": plan["case_id"],
        "language": plan["language"],
        "image": plan["image"],
        "image_info": info,
        "expected_canvas": canvas,
        "canvas_match": canvas_match,
        "overall_pass": canvas_match and all(item["pass"] for item in results),
        "audit_scope": "Exact strings and declared visual checks; image inspection remains the agent's responsibility.",
        "labels": results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        with args.plan.open("r", encoding="utf-8") as handle:
            plan = json.load(handle)
        report = audit(plan)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        print(f"AUDIT ERROR: {exc}", file=sys.stderr)
        return 2
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    print(
        f"overall_pass={str(report['overall_pass']).lower()} "
        f"canvas_match={str(report['canvas_match']).lower()} labels={len(report['labels'])}"
    )
    return 0 if report["overall_pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
