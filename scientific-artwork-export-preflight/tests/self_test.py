#!/usr/bin/env python3
"""Run disposable integration tests; generated images stay outside the Skill."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import sys


CASES = [
    (
        "tiff_rgb_lzw", True,
        {
            "file_name": "figure_rgb.tiff", "format": "TIFF",
            "width_mm": 100, "height_mm": 70, "dpi": 300,
            "color_mode": "RGB", "compression": "LZW",
            "font_family": "DejaVu Sans", "min_line_width_pt": 0.5,
            "transparent_background": False, "max_file_size_mb": 20,
        },
    ),
    (
        "tiff_cmyk_deflate", True,
        {
            "file": {"name": "figure_cmyk.tiff", "format": "tiff", "compression": "deflate"},
            "page": {"width_mm": 80, "height_mm": 55},
            "resolution": {"dpi": 400}, "color": {"mode": "CMYK"},
            "font": {"family": "DejaVu Sans"}, "minimum_line_width_pt": 0.5,
            "max_file_size": {"value": 20, "unit": "MiB"},
        },
    ),
    (
        "pdf_vector_embedded", True,
        {
            "file_name": "figure_vector.pdf", "format": "PDF",
            "physical_size": [160, 100], "dimension_units": "mm",
            "resolution_dpi": 300, "color_space": "RGB",
            "embed_fonts": True, "preserve_vector": True,
            "font_family": "DejaVu Sans", "min_line_width_pt": 0.6,
            "transparent": False, "max_file_size_kb": 5000,
        },
    ),
    (
        "eps_vector_embedded", True,
        {
            "file_name": "figure_vector.eps", "format": "EPS",
            "width": 120, "height": 80, "units": "mm", "dpi": 300,
            "color_mode": "RGB", "font_embedding": True,
            "font_family": "DejaVu Sans", "preserve_vector": True,
            "min_line_width_pt": 0.6, "flatten_transparency": True,
            "transparent": False, "max_file_size_mb": 5,
        },
    ),
    (
        "pdf_transparent", True,
        {
            "file_name": "figure_transparent.pdf", "format": "PDF",
            "width_mm": 100, "height_mm": 70, "dpi": 300,
            "color_mode": "RGB", "font_family": "DejaVu Sans",
            "embed_fonts": True, "preserve_vector": True,
            "min_line_width_pt": 0.5, "transparent_background": True,
            "flatten_transparency": False,
        },
    ),
    (
        "tiff_rgba_transparent", True,
        {
            "file_name": "figure_alpha.tiff", "format": "TIFF",
            "width_mm": 89, "height_mm": 60, "dpi": 300,
            "color_mode": "RGBA", "compression": "LZW",
            "font_family": "DejaVu Sans", "transparent_background": True,
            "min_line_width_pt": 0.5,
        },
    ),
    (
        "tiff_gray_jpeg", True,
        {
            "file_name": "figure_gray.tiff", "format": "TIFF",
            "width_mm": 70, "height_mm": 50, "dpi": 150,
            "color_mode": "grayscale", "compression": "JPEG",
            "font_family": "DejaVu Sans", "min_line_width_pt": 0.5,
            "max_file_size_mb": 2,
        },
    ),
    (
        "pdf_cmyk_flattened", True,
        {
            "file_name": "figure_cmyk.pdf", "format": "PDF",
            "width_mm": 160, "height_mm": 100, "dpi": 300,
            "color_mode": "CMYK", "font_family": "DejaVu Sans",
            "embed_fonts": True, "preserve_vector": True,
            "min_line_width_pt": 0.6, "transparent_background": False,
            "flatten_transparency": True, "max_file_size_mb": 5,
        },
    ),
    (
        "eps_cmyk", True,
        {
            "file_name": "figure_cmyk.eps", "format": "EPS",
            "width": 5.0, "height": 3.5, "units": "in", "dpi": 300,
            "color_mode": "CMYK", "font_family": "DejaVu Sans",
            "embed_fonts": True, "preserve_vector": True,
            "min_line_width_pt": 0.6, "transparent_background": False,
            "flatten_transparency": True,
        },
    ),
    (
        "eps_transparency_negative_control", False,
        {
            "file_name": "impossible_alpha.eps", "format": "EPS",
            "width_mm": 100, "height_mm": 70, "dpi": 300,
            "font_family": "DejaVu Sans", "embed_fonts": True,
            "transparent_background": True, "flatten_transparency": False,
        },
    ),
    (
        "low_native_raster_dpi_negative_control", False,
        {
            "file_name": "native_raster.pdf", "format": "PDF",
            "width_mm": 120, "height_mm": 85, "dpi": 300,
            "min_source_image_dpi": 300, "font_family": "DejaVu Sans",
            "embed_fonts": True, "preserve_vector": True,
        },
        "make_figure_raster.py",
    ),
    (
        "tiff_impossible_size_negative_control", False,
        {
            "file_name": "too_large.tiff", "width_mm": 100, "height_mm": 70,
            "dpi": 300, "color_mode": "RGB", "compression": "none",
            "font_family": "DejaVu Sans", "max_file_size_bytes": 100,
        },
    ),
    (
        "unavailable_font_negative_control", False,
        {
            "file_name": "font_failure.pdf", "format": "PDF",
            "width_mm": 100, "height_mm": 70, "dpi": 300,
            "font_family": "Definitely-Not-An-Installed-Font-8321",
            "embed_fonts": True, "preserve_vector": True,
        },
    ),
    (
        "overlap_negative_control", False,
        {
            "file_name": "text_overlap.tiff", "format": "TIFF",
            "width_mm": 100, "height_mm": 70, "dpi": 300,
            "color_mode": "RGB", "compression": "LZW",
            "font_family": "DejaVu Sans", "min_line_width_pt": 0.5,
        },
        "make_figure_overlap.py",
    ),
]


def main() -> int:
    skill = Path(__file__).resolve().parents[1]
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python tests/self_test.py /path/to/disposable-validation-dir")
    validation = Path(sys.argv[1]).resolve()
    validation.mkdir(parents=True, exist_ok=True)
    summaries = []
    failures = 0
    for case in CASES:
        name, expected_pass, configuration = case[:3]
        figure_script = skill / "tests" / (case[3] if len(case) > 3 else "make_figure_demo.py")
        case_dir = validation / name
        if case_dir.exists():
            shutil.rmtree(case_dir)
        case_dir.mkdir(parents=True)
        requirement_path = case_dir / "requirements.json"
        output_dir = case_dir / "output"
        requirement_path.write_text(json.dumps(configuration, indent=2) + "\n", encoding="utf-8")
        completed = subprocess.run(
            [sys.executable, str(skill / "export_artwork.py"), str(requirement_path), str(figure_script), str(output_dir)],
            text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=240,
        )
        result_path = output_dir / "result.json"
        preflight_path = output_dir / "preflight.json"
        if not result_path.is_file() or not preflight_path.is_file():
            actual_pass = False
            failed = ["missing result.json or preflight.json"]
        else:
            result = json.loads(result_path.read_text(encoding="utf-8"))
            preflight = json.loads(preflight_path.read_text(encoding="utf-8"))
            actual_pass = bool(result.get("all_pass"))
            failed = [key for key, check in preflight.get("checks", {}).items() if not check.get("pass")]
            assert result.get("all_pass") == preflight.get("all_pass")
        behavior_ok = actual_pass == expected_pass
        failures += int(not behavior_ok)
        summaries.append({
            "case": name, "expected_all_pass": expected_pass, "actual_all_pass": actual_pass,
            "expected_behavior_observed": behavior_ok, "failed_checks": failed,
            "returncode": completed.returncode,
            "stdout": completed.stdout[-1000:], "stderr": completed.stderr[-1000:],
        })
        print(f"{name}: all_pass={actual_pass}, expected={expected_pass}, failed={failed}")
    summary_path = validation / "self_test_summary.json"
    summary_path.write_text(json.dumps(summaries, indent=2) + "\n", encoding="utf-8")
    print(f"summary: {summary_path}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
