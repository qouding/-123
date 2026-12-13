#!/usr/bin/env python3
"""Inventory case inputs without interpreting scientific content.

Records paths, sizes, hashes, common image dimensions and the case output
contract so the agent can build an explicit asset map. Standard library only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
import sys
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"}
TEXT_SUFFIXES = {".json", ".md", ".txt", ".yaml", ".yml", ".csv", ".svg"}
NUMBER = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)")


def svg_dimensions(data: bytes) -> tuple[float, float] | None:
    root = ET.fromstring(data)
    if root.tag.rsplit("}", 1)[-1] != "svg":
        return None
    view_box = root.attrib.get("viewBox")
    if view_box:
        values = [float(item) for item in re.split(r"[\s,]+", view_box.strip())]
        if len(values) == 4 and values[2] > 0 and values[3] > 0:
            return values[2], values[3]
    dimensions = []
    for key in ("width", "height"):
        value = root.attrib.get(key, "").strip()
        match = NUMBER.match(value)
        if not match:
            return None
        dimensions.append(float(match.group(0)))
    return (dimensions[0], dimensions[1]) if all(item > 0 for item in dimensions) else None


def jpeg_dimensions(data: bytes) -> tuple[int, int] | None:
    if not data.startswith(b"\xff\xd8"):
        return None
    offset = 2
    sof_markers = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}
    while offset + 4 <= len(data):
        if data[offset] != 0xFF:
            offset += 1
            continue
        while offset < len(data) and data[offset] == 0xFF:
            offset += 1
        if offset >= len(data):
            break
        marker = data[offset]
        offset += 1
        if marker in {0xD8, 0xD9} or 0xD0 <= marker <= 0xD7:
            continue
        if offset + 2 > len(data):
            break
        length = struct.unpack(">H", data[offset:offset + 2])[0]
        if length < 2 or offset + length > len(data):
            break
        if marker in sof_markers and length >= 7:
            height, width = struct.unpack(">HH", data[offset + 3:offset + 7])
            return width, height
        offset += length
    return None


def webp_dimensions(data: bytes) -> tuple[int, int] | None:
    if len(data) < 30 or data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        return None
    chunk = data[12:16]
    if chunk == b"VP8X":
        width = 1 + int.from_bytes(data[24:27], "little")
        height = 1 + int.from_bytes(data[27:30], "little")
        return width, height
    if chunk == b"VP8 " and data[23:26] == b"\x9d\x01\x2a":
        width, height = struct.unpack("<HH", data[26:30])
        return width & 0x3FFF, height & 0x3FFF
    if chunk == b"VP8L" and data[20:21] == b"\x2f":
        bits = int.from_bytes(data[21:25], "little")
        return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
    return None


def dimensions(path: Path, data: bytes) -> tuple[float, float] | None:
    suffix = path.suffix.lower()
    if suffix == ".png" and len(data) >= 24 and data[:8] == b"\x89PNG\r\n\x1a\n":
        return struct.unpack(">II", data[16:24])
    if suffix in {".jpg", ".jpeg"}:
        return jpeg_dimensions(data)
    if suffix == ".gif" and len(data) >= 10 and data[:6] in {b"GIF87a", b"GIF89a"}:
        return struct.unpack("<HH", data[6:10])
    if suffix == ".webp":
        return webp_dimensions(data)
    if suffix == ".svg":
        return svg_dimensions(data)
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path, help="case input directory")
    parser.add_argument("--output", required=True, type=Path, help="inventory JSON to create")
    parser.add_argument("--case", type=Path, help="case JSON; default: INPUT/case.json")
    args = parser.parse_args()

    input_root = args.input.resolve()
    if not input_root.is_dir():
        parser.error(f"input directory does not exist: {input_root}")
    case_path = (args.case or input_root / "case.json").resolve()
    records: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    hash_groups: dict[str, list[str]] = defaultdict(list)

    for path in sorted(input_root.rglob("*")):
        if path.is_symlink():
            errors.append({"path": str(path.relative_to(input_root)), "error": "symlink not followed"})
            continue
        if not path.is_file():
            continue
        relative = path.relative_to(input_root).as_posix()
        record: dict[str, Any] = {
            "path": relative,
            "suffix": path.suffix.lower(),
            "bytes": path.stat().st_size,
            "kind": "image" if path.suffix.lower() in IMAGE_SUFFIXES else "text" if path.suffix.lower() in TEXT_SUFFIXES else "other",
        }
        try:
            data = path.read_bytes()
            record["sha256"] = hashlib.sha256(data).hexdigest()
            hash_groups[record["sha256"]].append(relative)
            if path.suffix.lower() in IMAGE_SUFFIXES:
                size = dimensions(path, data)
                if size:
                    record["width"], record["height"] = size
                    record["orientation"] = "square" if size[0] == size[1] else "landscape" if size[0] > size[1] else "portrait"
        except (OSError, ValueError, ET.ParseError, struct.error) as exc:
            record["read_error"] = str(exc)
        records.append(record)

    case_document = None
    case_error = None
    try:
        case_document = json.loads(case_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        case_error = str(exc)

    inventory = {
        "schema_version": "1.0",
        "input_root": str(input_root),
        "case_path": str(case_path),
        "case_id": case_document.get("case_id") if isinstance(case_document, dict) else None,
        "case_top_level_keys": sorted(case_document) if isinstance(case_document, dict) else [],
        "output_contract": case_document.get("output_contract") if isinstance(case_document, dict) else None,
        "case_read_error": case_error,
        "files": records,
        "duplicate_sha256_groups": [paths for paths in hash_groups.values() if len(paths) > 1],
        "summary": {
            "files": len(records),
            "images": sum(item["kind"] == "image" for item in records),
            "bytes": sum(item["bytes"] for item in records),
            "suffix_counts": dict(sorted(Counter(item["suffix"] for item in records).items())),
        },
        "errors": errors,
        "interpretation_required": "Inventory does not establish object identity, scientific meaning or required asset use; read case and view images.",
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(inventory, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(args.output), "summary": inventory["summary"], "case_read_error": case_error, "errors": errors}, ensure_ascii=False, indent=2))
    return 0 if case_document is not None else 1


if __name__ == "__main__":
    sys.exit(main())
