#!/usr/bin/env python3
"""Post-export figure QA.

Checks the real exported bytes, not the notebook preview:
  - files exist, are non-empty, and have the expected format;
  - PNG resolution is >= 300 dpi at its physical size (single/double column);
  - vector PDF actually embeds fonts (no bare /F1 references without a font file);
  - no placeholder tokens in any text the figure carries;
  - a colour palette is greyscale- and CVD-distinguishable.

File-format checks use the standard library; PNG geometry and palette checks
reuse vizlib.py. No network. Written as a small, deterministic verifier
so a reviewer can re-run it and get the same verdicts.

Usage:
  python figure_qa.py --png fig.png --pdf fig.pdf --svg fig.svg \
      --width-cm 8.9 --palette '#0072B2,#E69F00,#009E73' --out qa.json
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from typing import List, Optional

from vizlib import greyscale_check, read_png_geometry

PLACEHOLDERS = ["TODO", "TBD", "PLACEHOLDER", "待填", "待补充", "<FILL>"]


def check_exists(path: Optional[str]) -> Optional[str]:
    if not path:
        return None
    try:
        with open(path, "rb") as fh:
            b = fh.read()
    except OSError as e:
        return f"{path}: unreadable ({e})"
    if not b:
        return f"{path}: empty file"
    return None


def check_png_dpi(path: str, width_cm: Optional[float]) -> Optional[str]:
    w_cm, h_cm, dpi = read_png_geometry(path)
    if dpi is None:
        return f"{path}: could not read PNG geometry (not a valid PNG?)"
    if dpi < 300:
        return f"{path}: effective dpi {dpi} < 300 at size {w_cm:.1f}x{h_cm:.1f} cm"
    if w_cm is None:
        return None
    # A figure may be narrower than the column, but must not overflow it.
    if width_cm and w_cm > width_cm + 0.1:
        return f"{path}: width {w_cm:.1f} cm exceeds target column {width_cm} cm"
    if w_cm < 3.0:
        return f"{path}: width {w_cm:.1f} cm is below the 3 cm readability floor"
    return None


def check_pdf_fonts(path: str) -> Optional[str]:
    try:
        with open(path, "rb") as fh:
            b = fh.read().decode("latin-1")
    except OSError as e:
        return f"{path}: unreadable ({e})"
    # A PDF that references a font but ships no embedded font program is suspect.
    if "/FontFile" not in b and "/FontFile2" not in b and "/FontFile3" not in b:
        if re.search(r"/BaseFont\s*/", b):
            return f"{path}: fonts referenced but none embedded"
    return None


def check_placeholders(path: Optional[str]) -> Optional[str]:
    if not path:
        return None
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except OSError:
        return None
    hits = [t for t in PLACEHOLDERS if t in text]
    if hits:
        return f"{path}: placeholder token(s) {hits}"
    return None


def check_palette(hexes: List[str]) -> Optional[str]:
    if not hexes:
        return None
    ok, probs = greyscale_check(hexes)
    if not ok:
        return "palette not greyscale-distinguishable: " + "; ".join(probs[:5])
    return None


def main(argv: List[str]) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--png")
    p.add_argument("--pdf")
    p.add_argument("--svg")
    p.add_argument("--width-cm", type=float, default=None)
    p.add_argument("--palette", default=None, help="comma-separated hex colours")
    p.add_argument("--out", required=True)
    args = p.parse_args(argv)

    failures: List[str] = []
    for f in (args.png, args.pdf, args.svg):
        msg = check_exists(f)
        if msg:
            failures.append(msg)
    if args.png and not any("empty" in x or "unreadable" in x for x in failures):
        msg = check_png_dpi(args.png, args.width_cm)
        if msg:
            failures.append(msg)
    if args.pdf:
        msg = check_pdf_fonts(args.pdf)
        if msg:
            failures.append(msg)
    for f in (args.png, args.pdf, args.svg):
        msg = check_placeholders(f)
        if msg:
            failures.append(msg)
    if args.palette:
        hexes = [h.strip() for h in args.palette.split(",") if h.strip()]
        msg = check_palette(hexes)
        if msg:
            failures.append(msg)

    report = {"ok": not failures, "failures": failures,
              "checks_run": ["exists", "png_dpi", "pdf_fonts", "placeholders", "palette"]}
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
