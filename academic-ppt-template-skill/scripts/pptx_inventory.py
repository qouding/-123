#!/usr/bin/env python3
"""Inspect actual PPTX masters, layouts, placeholders, and existing slides."""

from __future__ import annotations

import argparse
import hashlib
import json
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def xml_theme_info(path: Path) -> list[dict[str, Any]]:
    themes: list[dict[str, Any]] = []
    with zipfile.ZipFile(path) as archive:
        for name in sorted(n for n in archive.namelist() if n.startswith("ppt/theme/") and n.endswith(".xml")):
            root = ET.fromstring(archive.read(name))
            ns = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
            major_latin = root.find(".//a:themeElements/a:fontScheme/a:majorFont/a:latin", ns)
            minor_latin = root.find(".//a:themeElements/a:fontScheme/a:minorFont/a:latin", ns)
            colors = {}
            for node in root.findall(".//a:themeElements/a:clrScheme/*", ns):
                color_node = next(iter(node), None)
                if color_node is not None:
                    colors[node.tag.split("}")[-1]] = color_node.attrib
            themes.append(
                {
                    "part": name,
                    "theme_name": root.attrib.get("name"),
                    "major_latin_typeface": major_latin.attrib.get("typeface") if major_latin is not None else None,
                    "minor_latin_typeface": minor_latin.attrib.get("typeface") if minor_latin is not None else None,
                    "color_scheme": colors,
                }
            )
    return themes


def emu_to_inches(value: int | None) -> float | None:
    return round(value / 914400, 4) if value is not None else None


def shape_info(shape: Any) -> dict[str, Any]:
    record: dict[str, Any] = {
        "name": shape.name,
        "shape_id": shape.shape_id,
        "shape_type": str(shape.shape_type),
        "left_in": emu_to_inches(shape.left),
        "top_in": emu_to_inches(shape.top),
        "width_in": emu_to_inches(shape.width),
        "height_in": emu_to_inches(shape.height),
    }
    if shape.is_placeholder:
        record["placeholder"] = {
            "idx": shape.placeholder_format.idx,
            "type": str(shape.placeholder_format.type),
        }
    if getattr(shape, "has_text_frame", False):
        text = shape.text.strip()
        record["text_characters"] = len(text)
        record["text_preview"] = text[:240]
        record["paragraph_count"] = len(shape.text_frame.paragraphs)
    if shape.shape_type == 13:  # MSO_SHAPE_TYPE.PICTURE
        try:
            record["image_size_px"] = list(shape.image.size)
            record["image_sha1"] = shape.image.sha1
            record["crop"] = {
                "left": shape.crop_left,
                "right": shape.crop_right,
                "top": shape.crop_top,
                "bottom": shape.crop_bottom,
            }
        except Exception as exc:
            record["image_error"] = str(exc)
    return record


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--deck", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    path = args.deck.resolve()
    if not path.is_file():
        raise SystemExit(f"Deck does not exist: {path}")
    if path.suffix.lower() not in {".pptx", ".pptm"}:
        raise SystemExit("This inspector supports PPTX/PPTM. Convert legacy PPT explicitly and record conversion.")
    try:
        import pptx
        from pptx import Presentation
    except ImportError as exc:
        raise SystemExit("python-pptx is required: python -m pip install -r requirements.txt") from exc

    with zipfile.ZipFile(path) as archive:
        corrupt_member = archive.testzip()
        package_parts = len(archive.namelist())
    if corrupt_member:
        raise SystemExit(f"Corrupt ZIP member: {corrupt_member}")

    prs = Presentation(str(path))
    master_by_part: dict[str, int] = {}
    layout_by_part: dict[str, dict[str, Any]] = {}
    masters: list[dict[str, Any]] = []
    global_layout_index = 0
    for master_index, master in enumerate(prs.slide_masters):
        master_by_part[str(master.part.partname)] = master_index
        layout_records = []
        for local_index, layout in enumerate(master.slide_layouts):
            name = layout.name
            layout_by_part[str(layout.part.partname)] = {
                "master_index": master_index,
                "master_layout_index": local_index,
                "global_layout_index": global_layout_index,
                "name": name,
            }
            layout_records.append(
                {
                    "name": name,
                    "master_layout_index": local_index,
                    "global_layout_index": global_layout_index,
                    "part": str(layout.part.partname),
                    "placeholders": [shape_info(shape) for shape in layout.placeholders],
                }
            )
            global_layout_index += 1
        masters.append(
            {
                "master_index": master_index,
                "name": master.name,
                "part": str(master.part.partname),
                "layouts": layout_records,
            }
        )

    slides = []
    for index, slide in enumerate(prs.slides, start=1):
        layout_part = str(slide.slide_layout.part.partname)
        layout_identity = layout_by_part.get(layout_part, {})
        master_part = str(slide.slide_layout.slide_master.part.partname)
        notes = None
        try:
            notes = slide.notes_slide.notes_text_frame.text
        except Exception:
            pass
        slides.append(
            {
                "slide_number": index,
                "slide_part": str(slide.part.partname),
                "slide_id": slide.slide_id,
                "layout_name": slide.slide_layout.name,
                "layout_identity": layout_identity,
                "master_index": master_by_part.get(master_part),
                "hidden": slide._element.get("show") == "0",
                "notes_characters": len(notes.strip()) if notes else 0,
                "shapes": [shape_info(shape) for shape in slide.shapes],
            }
        )

    report = {
        "schema_version": "1.0",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "deck": str(path),
        "bytes": path.stat().st_size,
        "sha256": sha256_file(path),
        "python_pptx_version": pptx.__version__,
        "package_parts": package_parts,
        "zip_integrity": "ok",
        "slide_count": len(prs.slides),
        "slide_width_in": emu_to_inches(prs.slide_width),
        "slide_height_in": emu_to_inches(prs.slide_height),
        "master_count": len(prs.slide_masters),
        "layout_count": global_layout_index,
        "themes": xml_theme_info(path),
        "masters": masters,
        "slides": slides,
        "limitations": [
            "Structural inventory does not certify scientific accuracy or visual rendering.",
            "SmartArt, equations, groups, animation and embedded objects need separate visual review.",
        ],
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {"out": str(args.out), "slides": len(slides), "masters": len(masters), "layouts": global_layout_index},
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
