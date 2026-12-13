#!/usr/bin/env python3
"""Edit exact labels inside explicit flat rectangles of an RGB(A) image.

Requires Pillow. The output must be PNG and differ from the source path.
See references/raster-editing.md for the JSON plan and safety constraints.
"""

import argparse
import json
import sys
from pathlib import Path

try:
    from PIL import Image, ImageChops, ImageColor, ImageDraw, ImageFont
except ImportError:
    raise SystemExit("RASTER EDIT ERROR: Pillow is required for this deterministic route")


def color(value, mode, field):
    if isinstance(value, str):
        parsed = ImageColor.getrgb(value)
    elif isinstance(value, list) and all(isinstance(channel, int) and 0 <= channel <= 255 for channel in value):
        parsed = tuple(value)
    else:
        raise ValueError(f"{field} must be a CSS color or an array of 8-bit channels")
    if mode == "RGB":
        if len(parsed) == 4:
            if parsed[3] != 255:
                raise ValueError(f"{field}: transparent color requires RGBA image mode")
            parsed = parsed[:3]
        if len(parsed) != 3:
            raise ValueError(f"{field}: expected three channels")
        return parsed
    if mode == "RGBA":
        if len(parsed) == 3:
            parsed = parsed + (255,)
        if len(parsed) != 4:
            raise ValueError(f"{field}: expected four channels")
        return parsed
    raise ValueError("only RGB and RGBA source images are supported")


def rectangle(value, image_size, label_id):
    if not isinstance(value, list) or len(value) != 4 or not all(isinstance(v, int) and not isinstance(v, bool) for v in value):
        raise ValueError(f"{label_id}: rect must contain four integer coordinates")
    x0, y0, x1, y1 = value
    if x0 < 0 or y0 < 0 or x1 > image_size[0] or y1 > image_size[1] or x1 <= x0 or y1 <= y0:
        raise ValueError(f"{label_id}: rect is empty or outside the source canvas")
    return tuple(value)


def padding(value):
    if isinstance(value, int) and not isinstance(value, bool):
        result = (value, value)
    elif isinstance(value, list) and len(value) == 2 and all(isinstance(v, int) and not isinstance(v, bool) for v in value):
        result = tuple(value)
    else:
        raise ValueError("padding must be an integer or [horizontal, vertical]")
    if result[0] < 0 or result[1] < 0:
        raise ValueError("padding cannot be negative")
    return result


def font_at(item, size):
    font_path = item.get("font")
    if not isinstance(font_path, str) or not font_path:
        raise ValueError("font must be a non-empty path")
    if not Path(font_path).is_file():
        raise ValueError(f"font does not exist: {font_path}")
    index = item.get("font_index", 0)
    if not isinstance(index, int) or isinstance(index, bool) or index < 0:
        raise ValueError("font_index must be a non-negative integer")
    return ImageFont.truetype(font_path, size=size, index=index)


def measure(draw, lines, font, spacing):
    metrics = []
    for line in lines:
        box = draw.textbbox((0, 0), line, font=font)
        metrics.append({"bbox": box, "width": box[2] - box[0], "height": box[3] - box[1]})
    width = max(metric["width"] for metric in metrics)
    height = sum(metric["height"] for metric in metrics) + spacing * (len(lines) - 1)
    return metrics, width, height


def fit_font(draw, item, available):
    if "font_size" in item:
        sizes = [item["font_size"]]
    else:
        maximum = item.get("max_font_size", 32)
        minimum = item.get("min_font_size", 10)
        if not isinstance(maximum, int) or not isinstance(minimum, int) or isinstance(maximum, bool) or isinstance(minimum, bool):
            raise ValueError("font size limits must be integers")
        if minimum <= 0 or maximum < minimum:
            raise ValueError("font size limits must satisfy 0 < min_font_size <= max_font_size")
        sizes = range(maximum, minimum - 1, -1)
    spacing = item.get("line_spacing", 4)
    if not isinstance(spacing, int) or isinstance(spacing, bool) or spacing < 0:
        raise ValueError("line_spacing must be a non-negative integer")
    last_metrics = None
    for size in sizes:
        if not isinstance(size, int) or isinstance(size, bool) or size <= 0:
            raise ValueError("font sizes must be positive integers")
        font = font_at(item, size)
        metrics, width, height = measure(draw, item["lines"], font, spacing)
        last_metrics = (font, metrics, width, height, size, spacing)
        if width <= available[0] and height <= available[1]:
            return last_metrics
    raise ValueError(
        f"text does not fit at the smallest allowed size; required={last_metrics[2:4]}, available={available}"
    )


def overlaps(first, second):
    return max(first[0], second[0]) < min(first[2], second[2]) and max(first[1], second[1]) < min(first[3], second[3])


def edit(source_path, plan_path, output_path):
    if source_path.resolve() == output_path.resolve():
        raise ValueError("source and output must be different files")
    if output_path.suffix.lower() != ".png":
        raise ValueError("output must be PNG so pixels outside edit rectangles remain lossless")
    with plan_path.open("r", encoding="utf-8") as handle:
        plan = json.load(handle)
    labels = plan.get("labels") if isinstance(plan, dict) else None
    if not isinstance(labels, list) or not labels:
        raise ValueError("plan.labels must be a non-empty array")

    source = Image.open(source_path)
    source.load()
    if source.mode not in ("RGB", "RGBA"):
        raise ValueError(f"unsupported source mode {source.mode}; convert deliberately before using this helper")
    edited = source.copy()
    draw = ImageDraw.Draw(edited)
    mask = Image.new("L", source.size, 0)
    mask_draw = ImageDraw.Draw(mask)
    seen = set()
    rectangles = []
    summaries = []

    for index, item in enumerate(labels):
        if not isinstance(item, dict):
            raise ValueError(f"label at index {index} must be an object")
        label_id = item.get("id")
        if not isinstance(label_id, str) or not label_id:
            raise ValueError(f"label at index {index} lacks a non-empty id")
        if label_id in seen:
            raise ValueError(f"duplicate label id: {label_id}")
        seen.add(label_id)
        rect = rectangle(item.get("rect"), source.size, label_id)
        if any(overlaps(rect, previous) for previous in rectangles):
            raise ValueError(f"{label_id}: edit rectangle overlaps another edit rectangle")
        rectangles.append(rect)
        lines = item.get("lines")
        if not isinstance(lines, list) or not lines or not all(isinstance(line, str) and line for line in lines):
            raise ValueError(f"{label_id}: lines must be a non-empty array of non-empty strings")
        background = color(item.get("background", "#ffffff"), source.mode, "background")
        fill = color(item.get("fill", "#000000"), source.mode, "fill")
        border_width = item.get("border_width", 0)
        if not isinstance(border_width, int) or isinstance(border_width, bool) or border_width < 0:
            raise ValueError(f"{label_id}: border_width must be a non-negative integer")
        outline = item.get("outline")
        if border_width and outline is None:
            raise ValueError(f"{label_id}: outline is required when border_width is positive")
        if outline is not None:
            outline = color(outline, source.mode, "outline")
        pad_x, pad_y = padding(item.get("padding", 4))
        inset = border_width
        content = (rect[0] + inset + pad_x, rect[1] + inset + pad_y,
                   rect[2] - inset - pad_x, rect[3] - inset - pad_y)
        available = (content[2] - content[0], content[3] - content[1])
        if available[0] <= 0 or available[1] <= 0:
            raise ValueError(f"{label_id}: padding and border leave no text area")
        font, metrics, text_width, text_height, font_size, spacing = fit_font(draw, item, available)
        align = item.get("align", "center")
        valign = item.get("valign", "center")
        if align not in ("left", "center", "right") or valign not in ("top", "center", "bottom"):
            raise ValueError(f"{label_id}: unsupported align or valign")

        draw.rectangle((rect[0], rect[1], rect[2] - 1, rect[3] - 1), fill=background)
        if valign == "top":
            cursor_y = content[1]
        elif valign == "bottom":
            cursor_y = content[3] - text_height
        else:
            cursor_y = content[1] + (available[1] - text_height) / 2
        for line, metric in zip(lines, metrics):
            box = metric["bbox"]
            if align == "left":
                anchor_x = content[0]
            elif align == "right":
                anchor_x = content[2] - metric["width"]
            else:
                anchor_x = content[0] + (available[0] - metric["width"]) / 2
            draw.text((anchor_x - box[0], cursor_y - box[1]), line, font=font, fill=fill)
            cursor_y += metric["height"] + spacing
        if border_width:
            draw.rectangle((rect[0], rect[1], rect[2] - 1, rect[3] - 1), outline=outline, width=border_width)
        mask_draw.rectangle((rect[0], rect[1], rect[2] - 1, rect[3] - 1), fill=255)
        summaries.append({"id": label_id, "rect": list(rect), "font_size": font_size,
                          "text_size": [text_width, text_height]})

    difference = ImageChops.difference(source, edited).convert("RGB")
    difference.paste((0, 0, 0), mask=mask)
    if difference.getbbox() is not None:
        raise AssertionError("internal safety check failed: pixels changed outside edit rectangles")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    edited.save(output_path, format="PNG")
    return {"canvas": list(source.size), "labels": summaries}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        summary = edit(args.source, args.plan, args.output)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError, AssertionError) as exc:
        print(f"RASTER EDIT ERROR: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
