#!/usr/bin/env python3
"""Reusable publication-visualization helpers.

Single import surface for the rules this skill enforces:
  - colourblind-safe + greyscale-distinguishable palette (Okabe-Ito);
  - chart selection by data type x analysis goal, with rejections explained;
  - error-bar semantics (SD / SEM / CI) declared, never guessed;
  - significance markers tied to a real test;
  - a matplotlib style tuned for single-column print;
  - export that yields PDF/SVG (vector) + PNG at >= 300 dpi at the target width;
  - a standalone caption builder.

Dependencies: matplotlib, numpy (the declared `scientific-python` toolchain).
No network. No hardcoded paths.

CLI usage:
  python vizlib.py palette            # print palette + greyscale luma check
  python vizlib.py suggest --goal compare --x categorical --y continuous
  python vizlib.py suggest --goal distribution --x continuous
"""
from __future__ import annotations

import argparse
import math
import sys
from typing import List, Optional, Tuple

import numpy as np

try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
    HAS_MPL = True
except Exception:  # pragma: no cover
    HAS_MPL = False


# Okabe-Ito colourblind-safe palette (hex), greyscale luma below.
OKABE_ITO = {
    "orange": "#E69F00",
    "sky_blue": "#56B4E9",
    "bluish_green": "#009E73",
    "yellow": "#F0E442",
    "blue": "#0072B2",
    "vermillion": "#D55E00",
    "reddish_purple": "#CC79A7",
    "black": "#000000",
}

# Greyscale-print-safe alternatives ordered by luma separation.
GREYSAFE = ["#000000", "#5A5A5A", "#9A9A9A", "#D0D0D0", "#E8E8E8"]


def luminance(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    def lin(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def greyscale_check(hexes: List[str], min_delta: float = 0.08) -> Tuple[bool, List[str]]:
    """True if every pair differs by >= min_delta in greyscale luma."""
    lums = [luminance(h) for h in hexes]
    problems: List[str] = []
    for i in range(len(lums)):
        for j in range(i + 1, len(lums)):
            if abs(lums[i] - lums[j]) < min_delta:
                problems.append(f"{hexes[i]} vs {hexes[j]} (Δluma={abs(lums[i]-lums[j]):.3f})")
    return (not problems), problems


def palette_for(n: int) -> List[str]:
    """Return n distinguishable colours; fall back to greysafe when too many."""
    ordered = list(OKABE_ITO.values())
    if n <= len(ordered):
        return ordered[:n]
    return GREYSAFE * ((n // len(GREYSAFE)) + 1)


# ---- chart selection --------------------------------------------------------

def suggest_chart(x_type: str, y_type: Optional[str], goal: str) -> dict:
    """Map data structure + analysis goal to a recommended chart and rejections.

    x_type/y_type in {continuous, ordered_categorical, unordered_categorical,
    time, count}. goal in {distribution, comparison, trend, correlation,
    composition}.
    """
    g = goal.lower().strip()
    if g == "compare":
        g = "comparison"
    elif g in ("relationship", "relation", "associate", "association"):
        g = "correlation"
    x = x_type.lower()
    y = (y_type or "").lower()

    def norm(t: str) -> str:
        t = t.lower()
        if t == "categorical":
            return "unordered_categorical"
        if t in ("datetime", "date"):
            return "time"
        return t

    x = norm(x)
    y = norm(y) if y else y

    if g == "distribution":
        if x == "continuous":
            return {"recommend": ["histogram", "KDE/density", "box plot + strip"],
                    "why": "continuous variable -> show shape/spread, not counts of categories",
                    "reject": ["pie chart", "bar chart"],
                    "reject_why": "pie/bar imply discrete categories; they destroy the distribution shape"}
        if x in ("unordered_categorical", "ordered_categorical"):
            return {"recommend": ["bar chart (sorted by value)"],
                    "why": "categorical counts -> length encoding on a shared baseline",
                    "reject": ["pie chart"],
                    "reject_why": "angles/areas are read less accurately than lengths"}

    if g == "comparison":
        if x in ("unordered_categorical", "ordered_categorical") and y == "continuous":
            return {"recommend": ["bar chart + error bars", "box/violin plot if n large"],
                    "why": "compare groups -> position/length on a shared zero baseline",
                    "reject": ["pie chart", "stacked area"],
                    "reject_why": "pie hides magnitudes; stacked area is for composition over an ordered axis"}

    if g == "trend":
        if x == "time" and y == "continuous":
            return {"recommend": ["line plot (markers only if sampled)"],
                    "why": "time is ordered -> connect points; bars would imply discrete bins",
                    "reject": ["side-by-side bar chart"],
                    "reject_why": "bars break the temporal order and overstate discreteness"}
        if x == "continuous" and y == "continuous":
            return {"recommend": ["scatter + regression line with CI band"],
                    "why": "two continuous variables -> position encodes the relationship",
                    "reject": ["line plot if x is unordered"],
                    "reject_why": "lines imply an order that may not exist"}

    if g == "correlation":
        if x == "continuous" and y == "continuous":
            return {"recommend": ["scatter plot", "heatmap for many variables"],
                    "why": "position is the highest-accuracy channel for correlation",
                    "reject": ["bar chart"],
                    "reject_why": "bars collapse the paired structure"}

    if g == "composition":
        if x == "time" or x == "ordered_categorical":
            return {"recommend": ["stacked area / 100% stacked bar"],
                    "why": "parts of a whole over an ordered axis",
                    "reject": ["pie chart when > 4 categories"],
                    "reject_why": ">4 slices are unreadable; use bars instead"}
        if x == "unordered_categorical":
            return {"recommend": ["100% stacked bar or grouped bar"],
                    "why": "compare part-to-whole across unordered categories with lengths",
                    "reject": ["pie chart"],
                    "reject_why": "angles are read inaccurately"}

    return {"recommend": ["scatter", "bar", "box plot"],
            "why": "generic fallback: prefer position/length encoding",
            "reject": [],
            "reject_why": ""}


# ---- statistics helpers ------------------------------------------------------

def error_bar_advice(n: int, values: Optional[np.ndarray] = None) -> dict:
    """State what an error bar means before plotting it."""
    if n < 2:
        return {"choice": None, "reason": "n < 2: no dispersion can be estimated",
                "n": n}
    if n < 10:
        return {"choice": "SD or individual points",
                "reason": "n small: SD shows spread; CI/SEM would overstate precision",
                "n": n}
    return {"choice": "SEM or 95% CI (state which)",
            "reason": "n >= 10: interval reflects precision of the mean; label it explicitly",
            "n": n}


def significance_marker(p: float, alpha: float = 0.05) -> str:
    if p is None or (isinstance(p, float) and math.isnan(p)):
        return "not_tested"
    if p < 0.001:
        return "***"
    if p < 0.01:
        return "**"
    if p < alpha:
        return "*"
    return "ns"


# ---- matplotlib style & export ----------------------------------------------

def apply_style(base_font_size: float = 8.0, width_cm: float = 8.9) -> None:
    if not HAS_MPL:
        raise RuntimeError("matplotlib is not importable; install the scientific-python toolchain")
    plt.rcParams.update({
        "font.size": base_font_size,
        "axes.titlesize": base_font_size,
        "axes.labelsize": base_font_size,
        "xtick.labelsize": base_font_size - 1,
        "ytick.labelsize": base_font_size - 1,
        "legend.fontsize": base_font_size - 1,
        "lines.linewidth": 0.8,
        "axes.linewidth": 0.6,
        "xtick.major.width": 0.6,
        "ytick.major.width": 0.6,
        "font.family": "sans-serif",
        "svg.fonttype": "none",
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "figure.dpi": 100,
        "savefig.dpi": 300,
        "axes.grid": False,
    })
    # Prefer a CJK-capable font so Chinese labels do not render as tofu.
    cjk = _cjk_fonts()
    if cjk:
        plt.rcParams["font.sans-serif"] = cjk + list(plt.rcParams["font.sans-serif"])
    # Keep both dimensions in inches; width_cm is only a physical-size input.
    ratio = 0.75 if width_cm < 10 else 0.55
    height_in = width_cm * ratio / 2.54
    plt.rcParams["figure.figsize"] = (width_cm / 2.54, height_in)


def _cjk_fonts() -> List[str]:
    if not HAS_MPL:
        return []
    names = {f.name for f in font_manager.fontManager.ttflist}
    preferred = [n for n in names if "CJK" in n or "WenQuanYi" in n or "SimHei" in n
                 or "Heiti" in n or "Source Han" in n or "PingFang" in n]
    return sorted(preferred)[:3]


def _resolve_fonts() -> List[str]:
    return _cjk_fonts()


def save_figure(fig, out_base: str, width_cm: float = 8.9, dpi: int = 300,
                formats: Optional[List[str]] = None) -> dict:
    """Export vector + raster at print resolution, then verify the PNG header."""
    if not HAS_MPL:
        raise RuntimeError("matplotlib is not importable")
    if formats is None:
        formats = ["pdf", "svg", "png"]
    fig.set_size_inches(width_cm / 2.54, fig.get_size_inches()[1])
    written = []
    for fmt in formats:
        path = f"{out_base}.{fmt}"
        fig.savefig(path, format=fmt, dpi=dpi, bbox_inches="tight",
                    pad_inches=0.02, facecolor="white")
        written.append(path)
    # Report PNG physical dpi for the record.
    png = f"{out_base}.png"
    w_cm, h_cm, eff_dpi = read_png_geometry(png)
    return {"files": written, "width_cm": w_cm, "height_cm": h_cm,
            "effective_dpi": eff_dpi, "font_check": _resolve_fonts()}


def read_png_geometry(path: str) -> Tuple[Optional[float], Optional[float], Optional[float]]:
    """Parse PNG IHDR/pHYs chunks (standard library only)."""
    import struct
    try:
        with open(path, "rb") as fh:
            data = fh.read()
    except OSError:
        return None, None, None
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return None, None, None
    width = height = None
    ppm_x = ppm_y = None
    i = 8
    while i + 8 <= len(data):
        length = struct.unpack(">I", data[i:i + 4])[0]
        ctype = data[i + 4:i + 8]
        chunk = data[i + 8:i + 8 + length]
        if ctype == b"IHDR":
            width, height = struct.unpack(">II", chunk[:8])
        elif ctype == b"pHYs":
            ppm_x, ppm_y, unit = struct.unpack(">IIB", chunk[:9])
            if unit != 1:  # not per metre
                ppm_x = ppm_y = None
        i += 12 + length
    if width and ppm_x and ppm_y:
        dpi = round(ppm_x / 39.3701, 1)
        # 1 metre = 100 cm, so width_cm = width_px * 100 / pixels_per_metre.
        return round(width * 100.0 / ppm_x, 3), round(height * 100.0 / ppm_y, 3), dpi
    return None, None, None


def build_caption(panel_labels: Optional[List[str]] = None, *, data_source: str = "",
                  n: Optional[int] = None, units: str = "", error_bar: str = "",
                  test: str = "", alpha: float = 0.05, notes: str = "") -> str:
    """Assemble a figure caption that can be read without the main text."""
    parts: List[str] = []
    if panel_labels:
        parts.append(f"Panels: {', '.join(panel_labels)}.")
    if n is not None:
        parts.append(f"n = {n}" + (f" ({units})" if units else "") + ".")
    if error_bar:
        parts.append(f"Error bars show {error_bar}.")
    if test:
        parts.append(f"Statistical test: {test}; significance marked at alpha = {alpha}.")
    if data_source:
        parts.append(f"Data source: {data_source}.")
    if notes:
        parts.append(notes)
    return " ".join(parts)


def verify_axes(fig) -> List[str]:
    """Return a list of axis problems (empty means pass)."""
    problems: List[str] = []
    for ax in fig.get_axes():
        if not ax.get_xlabel():
            problems.append(f"axis {id(ax)}: missing x label (include variable name + unit)")
        if not ax.get_ylabel():
            problems.append(f"axis {id(ax)}: missing y label (include variable name + unit)")
        if ax.get_xscale() == "log" and "log" not in (ax.get_xlabel() or "").lower():
            problems.append(f"axis {id(ax)}: log scale not declared in the label")
        if ax.get_yscale() == "log" and "log" not in (ax.get_ylabel() or "").lower():
            problems.append(f"axis {id(ax)}: log scale not declared in the label")
    return problems


def _cli(argv: List[str]) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("palette")
    s = sub.add_parser("suggest")
    s.add_argument("--goal", required=True)
    s.add_argument("--x", required=True)
    s.add_argument("--y", default=None)
    args = p.parse_args(argv)
    if args.cmd == "palette":
        ok, probs = greyscale_check(list(OKABE_ITO.values()))
        print(json.dumps({"palette": OKABE_ITO, "greyscale_ok": ok,
                          "greyscale_problems": probs}, indent=2))
        return 0
    if args.cmd == "suggest":
        print(json.dumps(suggest_chart(args.x, args.y, args.goal), indent=2))
        return 0
    return 1


if __name__ == "__main__":
    import json
    sys.exit(_cli(sys.argv[1:]))
