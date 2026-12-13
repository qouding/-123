#!/usr/bin/env python3
"""Render an SVG to a dimension-checked PNG using an available local backend.

No network access or automatic package installation. The SVG is never modified.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

NUMBER = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)")


def available_backends() -> list[str]:
    backends = []
    if importlib.util.find_spec("cairosvg") is not None:
        backends.append("cairosvg")
    if shutil.which("rsvg-convert"):
        backends.append("rsvg-convert")
    if shutil.which("inkscape"):
        backends.append("inkscape")
    return backends


def intrinsic_size(path: Path) -> tuple[float, float]:
    root = ET.parse(path).getroot()
    if root.tag.rsplit("}", 1)[-1] != "svg":
        raise ValueError("root element is not SVG")
    view_box = root.attrib.get("viewBox")
    if view_box:
        values = [float(item) for item in re.split(r"[\s,]+", view_box.strip())]
        if len(values) == 4 and values[2] > 0 and values[3] > 0:
            return values[2], values[3]
    values = []
    for key in ("width", "height"):
        match = NUMBER.match(root.attrib.get(key, "").strip())
        if not match:
            raise ValueError("SVG needs a usable viewBox or numeric width/height")
        values.append(float(match.group(0)))
    if not all(item > 0 for item in values):
        raise ValueError("SVG dimensions must be positive")
    return values[0], values[1]


def png_size(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    if len(data) < 33 or data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        raise ValueError("renderer did not produce a valid PNG")
    if not data.rstrip().endswith(b"IEND\xaeB`\x82"):
        raise ValueError("renderer produced a truncated PNG")
    return struct.unpack(">II", data[16:24])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--svg", type=Path, help="input SVG")
    parser.add_argument("--png", type=Path, help="output PNG")
    parser.add_argument("--width", type=int, help="required output width")
    parser.add_argument("--height", type=int, help="required output height")
    parser.add_argument("--backend", choices=["auto", "cairosvg", "rsvg-convert", "inkscape"], default="auto")
    parser.add_argument("--check", action="store_true", help="list available backends and exit")
    args = parser.parse_args()

    detected = available_backends()
    if args.check:
        print(json.dumps({"available_backends": detected}, indent=2))
        return 0 if detected else 1
    if not args.svg or not args.png:
        parser.error("--svg and --png are required unless --check is used")
    if args.backend != "auto" and args.backend not in detected:
        parser.error(f"requested backend is unavailable: {args.backend}")
    if not detected:
        parser.error("no SVG renderer found; install nothing automatically, use an environment-provided renderer")
    backend = detected[0] if args.backend == "auto" else args.backend
    if not args.svg.is_file():
        parser.error(f"SVG does not exist: {args.svg}")

    source_width, source_height = intrinsic_size(args.svg)
    if args.width is None and args.height is None:
        width, height = round(source_width), round(source_height)
    elif args.width is None:
        height = args.height
        width = round(height * source_width / source_height)
    elif args.height is None:
        width = args.width
        height = round(width * source_height / source_width)
    else:
        width, height = args.width, args.height
    if width <= 0 or height <= 0:
        parser.error("output dimensions must be positive")
    source_ratio = source_width / source_height
    output_ratio = width / height
    if abs(source_ratio - output_ratio) / max(source_ratio, output_ratio) > 0.01:
        parser.error("requested dimensions change SVG aspect ratio by more than 1%")

    args.png.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary_name = tempfile.mkstemp(prefix=args.png.stem + ".", suffix=".png", dir=args.png.parent)
    os.close(handle)
    temporary = Path(temporary_name)
    try:
        if backend == "cairosvg":
            import cairosvg
            cairosvg.svg2png(url=str(args.svg.resolve()), write_to=str(temporary), output_width=width, output_height=height)
        elif backend == "rsvg-convert":
            subprocess.run(
                [shutil.which("rsvg-convert") or "rsvg-convert", "-w", str(width), "-h", str(height), "-o", str(temporary), str(args.svg.resolve())],
                check=True, capture_output=True, text=True,
            )
        else:
            subprocess.run(
                [shutil.which("inkscape") or "inkscape", str(args.svg.resolve()), "--export-type=png", f"--export-filename={temporary}", f"--export-width={width}", f"--export-height={height}"],
                check=True, capture_output=True, text=True,
            )
        actual = png_size(temporary)
        if actual != (width, height):
            raise ValueError(f"PNG dimensions {actual}, expected {(width, height)}")
        os.replace(temporary, args.png)
    except (OSError, ValueError, ET.ParseError, subprocess.CalledProcessError) as exc:
        temporary.unlink(missing_ok=True)
        if isinstance(exc, subprocess.CalledProcessError):
            detail = (exc.stderr or exc.stdout or "")[-2000:]
            raise RuntimeError(f"renderer failed: {detail}") from exc
        raise
    print(json.dumps({"svg": str(args.svg), "png": str(args.png), "backend": backend, "width": width, "height": height}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, ET.ParseError, RuntimeError) as exc:
        print(f"render error: {exc}", file=sys.stderr)
        sys.exit(1)
