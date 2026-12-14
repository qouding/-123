#!/usr/bin/env python3
"""Export a matplotlib make_figure() script and preflight the real artifact.

Usage: export_artwork.py <requirements.json> <plot_script.py> <output_dir>
Requires matplotlib, Pillow, NumPy, pypdf, Ghostscript, and Poppler utilities.
"""

import argparse
import hashlib
import importlib.util
import io
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
import warnings
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
matplotlib.rcParams["pdf.fonttype"] = 42
matplotlib.rcParams["ps.fonttype"] = 42
matplotlib.rcParams["savefig.dpi"] = 300
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.collections import Collection
from matplotlib.figure import Figure
from matplotlib.image import AxesImage, FigureImage
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.text import Text
import numpy as np
from PIL import Image, ImageChops
from pypdf import PdfReader

FORMATS = {"TIFF", "PDF", "EPS"}
UNIT_TO_INCH = {
    "in": 1.0, "inch": 1.0, "inches": 1.0,
    "mm": 1.0 / 25.4, "millimeter": 1.0 / 25.4, "millimeters": 1.0 / 25.4,
    "cm": 1.0 / 2.54, "centimeter": 1.0 / 2.54, "centimeters": 1.0 / 2.54,
    "pt": 1.0 / 72.0, "point": 1.0 / 72.0, "points": 1.0 / 72.0,
}


def json_value(value):
    if isinstance(value, dict):
        return {str(key): json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_value(item) for item in value]
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, Path):
        return str(value)
    return value


def as_bool(value, default=False):
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"true", "yes", "1", "on", "required", "preserve", "transparent", "rgba"}:
            return True
        if normalized in {"false", "no", "0", "off", "not_required", "flatten", "opaque", "none"}:
            return False
    raise ValueError(f"cannot interpret boolean requirement: {value!r}")


def scoped_values(config, names):
    names = {name.lower() for name in names}
    queue = [config]
    while queue:
        current = queue.pop(0)
        if not isinstance(current, dict):
            continue
        for key, value in current.items():
            if key.lower() in names:
                return value
        for key in ("export", "output", "requirements", "technical_requirements", "figure", "image"):
            value = current.get(key)
            if isinstance(value, dict):
                queue.append(value)
    return None


def number(value, field):
    if isinstance(value, bool):
        raise ValueError(f"{field} must be numeric")
    if isinstance(value, (int, float)):
        result = float(value)
    elif isinstance(value, str):
        match = re.fullmatch(r"\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*", value)
        if not match:
            raise ValueError(f"{field} must be numeric: {value!r}")
        result = float(match.group(1))
    else:
        raise ValueError(f"{field} must be numeric")
    if not math.isfinite(result):
        raise ValueError(f"{field} must be finite")
    return result


def length_inches(value, unit):
    if isinstance(value, str) and not re.fullmatch(r"\s*[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?\s*", value):
        match = re.fullmatch(r"\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*([A-Za-z]+)\s*", value)
        if not match:
            raise ValueError(f"invalid physical dimension: {value!r}")
        value = float(match.group(1))
        unit = match.group(2)
    unit_key = str(unit or "in").strip().lower()
    if unit_key not in UNIT_TO_INCH:
        raise ValueError(f"unsupported physical unit: {unit}")
    result = number(value, "physical dimension") * UNIT_TO_INCH[unit_key]
    if result <= 0:
        raise ValueError("physical dimensions must be positive")
    return result


def parse_size(config, figure):
    if "width" in config or "height" in config:
        if "width" not in config or "height" not in config:
            raise ValueError("both width and height are required")
        unit = config.get("unit", config.get("units", "mm"))
        return length_inches(config["width"], unit), length_inches(config["height"], unit), True
    for suffix, unit in (("mm", "mm"), ("cm", "cm"), ("in", "in"), ("pt", "pt")):
        width = scoped_values(config, [f"width_{suffix}"])
        height = scoped_values(config, [f"height_{suffix}"])
        if width is not None or height is not None:
            if width is None or height is None:
                raise ValueError("both width and height are required")
            return length_inches(width, unit), length_inches(height, unit), True
    for key, unit in (("size_mm", "mm"), ("size_cm", "cm"), ("size_in", "in"), ("size_pt", "pt")):
        value = scoped_values(config, [key])
        if value is not None:
            if not isinstance(value, (list, tuple)) or len(value) != 2:
                raise ValueError(f"{key} must contain [width, height]")
            return length_inches(value[0], unit), length_inches(value[1], unit), True
    for key in ("physical_size", "page_size", "figure_size", "dimensions", "size", "figsize"):
        value = scoped_values(config, [key])
        if value is None:
            continue
        default_unit = scoped_values(config, ["size_unit", "dimension_unit", "units", "unit"]) or ("in" if key == "figsize" else "mm")
        if isinstance(value, dict):
            width = value.get("width", value.get("w"))
            height = value.get("height", value.get("h"))
            unit = value.get("unit", value.get("units", default_unit))
            if width is not None and height is not None:
                return length_inches(width, unit), length_inches(height, unit), True
            for suffix, suffix_unit in UNIT_TO_INCH.items():
                if f"width_{suffix}" in value and f"height_{suffix}" in value:
                    return length_inches(value[f"width_{suffix}"], suffix), length_inches(value[f"height_{suffix}"], suffix), True
        if isinstance(value, (list, tuple)) and len(value) == 2:
            return length_inches(value[0], default_unit), length_inches(value[1], default_unit), True
        if isinstance(value, str):
            match = re.fullmatch(r"\s*(.+?)\s*(?:x|×|by)\s*(.+?)\s*([A-Za-z]+)?\s*", value, re.I)
            if match:
                first, second, trailing_unit = match.groups()
                unit = trailing_unit or default_unit
                return length_inches(first, unit), length_inches(second, unit), True
        raise ValueError(f"unsupported size declaration for {key}: {value!r}")
    width, height = figure.get_size_inches()
    return float(width), float(height), False


def normalize_mode(config, fmt):
    value = scoped_values(config, ["color_mode", "colour_mode", "color_space", "colour_space", "mode"])
    if value is None:
        return "RGB" if fmt == "TIFF" else None
    mode = str(value).strip().upper().replace("DEVICE", "").replace("/", "")
    aliases = {"GRAY": "L", "GREY": "L", "GRAYSCALE": "L", "GREYSCALE": "L", "MONOCHROME": "L"}
    return aliases.get(mode, mode)


def normalize_compression(config):
    value = scoped_values(config, ["compression", "tiff_compression", "compression_method"])
    if value is None:
        return None
    normalized = str(value).strip().lower().replace("tiff_", "").replace("-", "_")
    aliases = {"zlib": "deflate", "adobe_deflate": "deflate", "uncompressed": "none", "raw": "none", "off": "none"}
    return aliases.get(normalized, normalized)


def load_figure(script_path):
    spec = importlib.util.spec_from_file_location("playground_plot_source", script_path)
    if spec is None or spec.loader is None:
        raise ValueError(f"cannot import plotting script: {script_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if not hasattr(module, "make_figure"):
        raise ValueError("plotting script does not define make_figure()")
    figure = module.make_figure()
    if not isinstance(figure, Figure):
        raise TypeError("make_figure() must return matplotlib.figure.Figure")
    return figure


def apply_figure_requirements(figure, config, size, dpi):
    figure.set_size_inches(size[0], size[1], forward=True)
    font = scoped_values(config, ["font_family", "font_name", "font"])
    if isinstance(font, dict):
        font = font.get("family", font.get("name"))
    if isinstance(font, list):
        font = font[0] if font else None
    font_path = None
    if font:
        font_path = font_manager.findfont(font_manager.FontProperties(family=str(font)), fallback_to_default=False)
        for text in figure.findobj(Text):
            text.set_family(str(font))
    exact_line = scoped_values(config, ["line_width_pt", "stroke_width_pt"])
    minimum_line = scoped_values(config, ["min_line_width_pt", "minimum_line_width_pt", "min_stroke_width_pt"])
    maximum_line = scoped_values(config, ["max_line_width_pt", "maximum_line_width_pt", "max_stroke_width_pt"])
    exact = number(exact_line, "line_width_pt") if exact_line is not None else None
    minimum = number(minimum_line, "min_line_width_pt") if minimum_line is not None else None
    maximum = number(maximum_line, "max_line_width_pt") if maximum_line is not None else None
    measured = []
    for artist in figure.findobj(lambda artist: isinstance(artist, (Line2D, Patch, Collection))):
        if not artist.get_visible() or not hasattr(artist, "get_linewidth"):
            continue
        try:
            widths = np.atleast_1d(np.asarray(artist.get_linewidth(), dtype=float)).tolist()
        except (TypeError, ValueError):
            continue
        updated = []
        for width in widths:
            value = exact if exact is not None else width
            if minimum is not None and width > 0:
                value = max(value, minimum)
            if maximum is not None and width > 0:
                value = min(value, maximum)
            updated.append(value)
        if updated and (exact is not None or minimum is not None or maximum is not None):
            try:
                artist.set_linewidth(updated[0] if len(updated) == 1 else updated)
            except (TypeError, ValueError):
                pass
        measured.extend(float(value) for value in updated if value > 0)
    def drawable_text(text):
        for axes in figure.axes:
            for axis_name, limits in (("x", axes.get_xlim()), ("y", axes.get_ylim())):
                axis = axes.xaxis if axis_name == "x" else axes.yaxis
                ticks = axis.get_major_ticks() + axis.get_minor_ticks()
                for tick in ticks:
                    if text is tick.label1 or text is tick.label2:
                        position = text.get_position()[0 if axis_name == "x" else 1]
                        return min(limits) <= position <= max(limits)
        return True

    figure.canvas.draw()
    renderer = figure.canvas.get_renderer()
    canvas = figure.bbox
    outside = []
    for text in figure.findobj(Text):
        if not text.get_visible() or not text.get_text().strip() or not drawable_text(text):
            continue
        try:
            box = text.get_window_extent(renderer=renderer)
        except Exception:
            continue
        if box.width <= 0 or box.height <= 0:
            continue
        if box.x0 < canvas.x0 - 1 or box.y0 < canvas.y0 - 1 or box.x1 > canvas.x1 + 1 or box.y1 > canvas.y1 + 1:
            outside.append(text.get_text())
    layout_adjusted = False
    if outside:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                figure.tight_layout()
            figure.canvas.draw()
            layout_adjusted = True
            renderer = figure.canvas.get_renderer()
            outside = []
            for text in figure.findobj(Text):
                if text.get_visible() and text.get_text().strip() and drawable_text(text):
                    box = text.get_window_extent(renderer=renderer)
                    if box.x0 < canvas.x0 - 1 or box.y0 < canvas.y0 - 1 or box.x1 > canvas.x1 + 1 or box.y1 > canvas.y1 + 1:
                        outside.append(text.get_text())
        except Exception:
            pass
    return {
        "font": str(font) if font else None,
        "font_path": font_path,
        "exact_line_pt": exact,
        "minimum_line_pt": minimum,
        "maximum_line_pt": maximum,
        "line_widths_pt": measured,
        "text_outside_canvas": outside,
        "layout_adjusted": layout_adjusted,
        "source_has_raster": bool(figure.findobj(lambda artist: isinstance(artist, (AxesImage, FigureImage)) or getattr(artist, "get_rasterized", lambda: False)())),
        "source_has_vector": bool(figure.findobj(lambda artist: isinstance(artist, (Line2D, Patch, Collection)))),
        "source_text_count": sum(1 for text in figure.findobj(Text) if text.get_visible() and text.get_text().strip()),
    }


def detect_format(path):
    with path.open("rb") as handle:
        header = handle.read(64)
    if header.startswith((b"II*\x00", b"MM\x00*")):
        return "TIFF"
    if header.startswith(b"%PDF-"):
        return "PDF"
    if header.startswith(b"%!PS") and b"EPSF-" in header:
        return "EPS"
    return "unknown"


def run_command(command, timeout=120):
    result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout, check=False)
    if result.returncode != 0:
        message = result.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"command failed ({Path(command[0]).name}): {message[-1200:]}")
    return result.stdout.decode("utf-8", errors="replace")


def eps_vector_rgb_to_cmyk(source, output):
    text = source.read_text(encoding="latin1")
    pattern = re.compile(r"([-+]?(?:\d+(?:\.\d*)?|\.\d+))\s+([-+]?(?:\d+(?:\.\d*)?|\.\d+))\s+([-+]?(?:\d+(?:\.\d*)?|\.\d+))\s+setrgbcolor\b")
    def replace(match):
        red, green, blue = [min(1.0, max(0.0, float(value))) for value in match.groups()]
        black = 1.0 - max(red, green, blue)
        if black >= 1.0 - 1e-12:
            cyan = magenta = yellow = 0.0
        else:
            cyan = (1.0 - red - black) / (1.0 - black)
            magenta = (1.0 - green - black) / (1.0 - black)
            yellow = (1.0 - blue - black) / (1.0 - black)
        return f"{cyan:.8f} {magenta:.8f} {yellow:.8f} {black:.8f} setcmykcolor"
    converted, count = pattern.subn(replace, text)
    if count == 0:
        raise ValueError("no literal RGB color operators found for vector EPS conversion")
    output.write_text(converted, encoding="latin1")


def ghostscript_convert(source, output, fmt, mode):
    if fmt == "PDF":
        device = "pdfwrite"
        extra = ["-dCompatibilityLevel=1.6"]
    else:
        device = "eps2write"
        extra = ["-dLanguageLevel=3"]
    strategy = {"CMYK": "CMYK", "L": "Gray", "RGB": "RGB"}.get(mode)
    if strategy is None:
        raise ValueError(f"Ghostscript color conversion is not supported for {mode}")
    process = {"CMYK": "/DeviceCMYK", "L": "/DeviceGray", "RGB": "/DeviceRGB"}[mode]
    command = [
        "gs", "-dSAFER", "-dBATCH", "-dNOPAUSE", f"-sDEVICE={device}", *extra,
        f"-sColorConversionStrategy={strategy}", f"-dProcessColorModel={process}",
        "-dAutoRotatePages=/None", f"-sOutputFile={output}", str(source),
    ]
    run_command(command)


def render_preview(path, fmt, output, reference_dpi=150):
    command = [
        "gs", "-dSAFER", "-dBATCH", "-dNOPAUSE", "-sDEVICE=pngalpha",
        "-dTextAlphaBits=4", "-dGraphicsAlphaBits=4", f"-r{reference_dpi}",
        "-dFirstPage=1", "-dLastPage=1", f"-sOutputFile={output}",
    ]
    if fmt == "EPS":
        command.append("-dEPSCrop")
    command.append(str(path))
    run_command(command)
    with Image.open(output) as image:
        image.load()
        return image.copy()


def flatten_rgba(image, background="#ffffff"):
    rgba = image.convert("RGBA")
    base = Image.new("RGBA", rgba.size, background)
    base.alpha_composite(rgba)
    return base.convert("RGB")


def compare_render(reference, actual, preview_path):
    reference = reference.convert("RGBA")
    actual = actual.convert("RGBA")
    actual_size = actual.size
    if reference.size != actual.size:
        reference = reference.resize(actual.size, Image.Resampling.LANCZOS)
    reference_rgb = np.asarray(flatten_rgba(reference), dtype=np.int16)
    actual_rgb = np.asarray(flatten_rgba(actual), dtype=np.int16)
    difference = np.abs(reference_rgb - actual_rgb)
    mae = float(np.mean(difference) / 255.0)
    changed_fraction = float(np.mean(np.max(difference, axis=2) > 16))
    alpha_difference = float(np.mean(np.abs(np.asarray(reference, dtype=np.int16)[:, :, 3] - np.asarray(actual, dtype=np.int16)[:, :, 3])) / 255.0)
    reference_foreground = float(np.mean(np.min(reference_rgb, axis=2) < 245))
    actual_foreground = float(np.mean(np.min(actual_rgb, axis=2) < 245))
    foreground_delta = abs(reference_foreground - actual_foreground)
    thumbnail = actual.copy()
    thumbnail.thumbnail((1800, 1800), Image.Resampling.LANCZOS)
    thumbnail.save(preview_path)
    passed = mae <= 0.06 and changed_fraction <= 0.25 and alpha_difference <= 0.03 and foreground_delta <= 0.025
    return {
        "mean_absolute_error": mae,
        "changed_pixel_fraction": changed_fraction,
        "alpha_mean_absolute_error": alpha_difference,
        "reference_foreground_fraction": reference_foreground,
        "actual_foreground_fraction": actual_foreground,
        "foreground_fraction_absolute_delta": foreground_delta,
        "actual_alpha_extrema": list(actual.getchannel("A").getextrema()),
        "render_pixels": list(actual_size),
        "comparison_note": "Rendered final artifact versus the same matplotlib figure; resampling used only for the comparison preview.",
    }, passed


def tiff_compression_name(value):
    return {
        1: "none", 5: "lzw", 8: "deflate", 32946: "deflate",
        32773: "packbits", 6: "jpeg", 7: "jpeg",
    }.get(value, f"tag_{value}")


def pdf_fonts(path):
    output = run_command(["pdffonts", str(path)])
    fonts = []
    for line in output.splitlines()[2:]:
        tokens = line.split()
        if len(tokens) >= 8:
            fonts.append({"name": tokens[0], "embedded": tokens[-5].lower() == "yes", "subset": tokens[-4].lower() == "yes", "unicode": tokens[-3].lower() == "yes"})
    return fonts


def pdf_details(path):
    reader = PdfReader(str(path), strict=False)
    page = reader.pages[0]
    box = page.mediabox
    width_pt, height_pt = float(box.width), float(box.height)
    contents = page.get_contents()
    data = b"" if contents is None else contents.get_data()
    resources = page.get("/Resources", {})
    image_count = 0
    color_spaces = set()
    try:
        resources = resources.get_object()
        xobjects = resources.get("/XObject", {})
        if hasattr(xobjects, "get_object"):
            xobjects = xobjects.get_object()
        for _, reference in getattr(xobjects, "items", lambda: [])():
            obj = reference.get_object()
            if obj.get("/Subtype") == "/Image":
                image_count += 1
                space = obj.get("/ColorSpace")
                if space:
                    color_spaces.add(str(space))
    except Exception:
        pass
    text = data.decode("latin1", errors="ignore")
    if re.search(r"(?:^|\s)(?:[-+\d.]+\s+){3}(?:rg|RG)(?:\s|$)", text) or "/DeviceRGB" in text:
        color_spaces.add("RGB")
    if re.search(r"(?:^|\s)(?:[-+\d.]+\s+){4}(?:k|K)(?:\s|$)", text) or "/DeviceCMYK" in text:
        color_spaces.add("CMYK")
    if re.search(r"(?:^|\s)[-+\d.]+\s+(?:g|G)(?:\s|$)", text) or "/DeviceGray" in text:
        color_spaces.add("L")
    path_ops = bool(re.search(r"(?:^|\s)(?:m|l|c|re)(?:\s|$)", text))
    line_widths = [float(value) for value in re.findall(r"([-+]?(?:\d+(?:\.\d*)?|\.\d+))\s+w(?:\s|$)", text)]
    ext_alpha = False
    try:
        ext = resources.get("/ExtGState", {})
        if hasattr(ext, "get_object"):
            ext = ext.get_object()
        for _, reference in getattr(ext, "items", lambda: [])():
            obj = reference.get_object()
            for key in ("/CA", "/ca"):
                if key in obj and float(obj[key]) < 1.0:
                    ext_alpha = True
    except Exception:
        pass
    group = page.get("/Group")
    transparency_group = bool(group and str(group.get_object().get("/S")) == "/Transparency")
    return {
        "pages": len(reader.pages), "width_mm": width_pt * 25.4 / 72.0, "height_mm": height_pt * 25.4 / 72.0,
        "image_count": image_count, "color_spaces": sorted(color_spaces), "has_vector_paths": path_ops,
        "fonts": pdf_fonts(path), "ext_gstate_alpha": ext_alpha, "transparency_group": transparency_group,
        "line_widths_pt": line_widths,
    }


def eps_details(path):
    data = path.read_bytes()
    text = data.decode("latin1", errors="ignore")
    match = re.search(r"^%%HiResBoundingBox:\s*([-+\d.]+)\s+([-+\d.]+)\s+([-+\d.]+)\s+([-+\d.]+)", text, re.M)
    if match is None:
        match = re.search(r"^%%BoundingBox:\s*([-+\d.]+)\s+([-+\d.]+)\s+([-+\d.]+)\s+([-+\d.]+)", text, re.M)
    if match is None:
        raise ValueError("EPS BoundingBox not found")
    x0, y0, x1, y1 = [float(value) for value in match.groups()]
    fonts = sorted(set(
        re.findall(r"/([A-Za-z0-9+_.-]+)\s+(?:findfont|selectfont)", text)
        + re.findall(r"/FontName\s+/([A-Za-z0-9+_.-]+)\s+def", text)
    ))
    embedded_markers = bool(re.search(r"%%BeginFont|/FontFile[23]?\b|\bsfnts\b|/FontType\s+42\b", text))
    color_spaces = []
    if "setrgbcolor" in text:
        color_spaces.append("RGB")
    if "setcmykcolor" in text:
        color_spaces.append("CMYK")
    if "setgray" in text:
        color_spaces.append("L")
    return {
        "pages": 1, "width_mm": (x1 - x0) * 25.4 / 72.0, "height_mm": (y1 - y0) * 25.4 / 72.0,
        "image_count": len(re.findall(r"/ImageType\s+1\b|\bcolorimage\b", text)),
        "color_spaces": color_spaces, "has_vector_paths": any(token in text for token in ("moveto", "lineto", "curveto")),
        "fonts": [{"name": name, "embedded": embedded_markers} for name in fonts],
        "embedded_font_markers": embedded_markers, "ext_gstate_alpha": False, "transparency_group": False,
        "line_widths_pt": [float(value) for value in re.findall(r"([-+]?(?:\d+(?:\.\d*)?|\.\d+))\s+(?:w|setlinewidth)\b", text)],
    }


def size_pass(measured, required):
    return all(abs(measured[key] - required[key]) <= max(0.06, required[key] * 0.002) for key in ("width_mm", "height_mm"))


def add_check(checks, name, required, measured, passed):
    checks[name] = {"required": json_value(required), "measured": json_value(measured), "pass": bool(passed)}


def export_and_preflight(requirements_path, script_path, output_dir):
    config = json.loads(requirements_path.read_text(encoding="utf-8"))
    if not isinstance(config, dict):
        raise ValueError("requirements JSON must contain an object")
    file_name = scoped_values(config, ["file_name", "filename", "output_file"])
    if not isinstance(file_name, str) or not file_name:
        raise ValueError("requirements must specify a non-empty file_name")
    relative = Path(file_name)
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError("file_name must remain inside the output directory")
    fmt_value = scoped_values(config, ["format", "file_format", "output_format"])
    suffix = relative.suffix.lower()
    extension_format = {".tif": "TIFF", ".tiff": "TIFF", ".pdf": "PDF", ".eps": "EPS"}.get(suffix)
    fmt = str(fmt_value).strip().upper().lstrip(".") if fmt_value else extension_format
    if fmt == "TIF":
        fmt = "TIFF"
    if fmt not in FORMATS or extension_format != fmt:
        raise ValueError(f"file_name extension and format must agree on TIFF, PDF, or EPS: {file_name}")
    output_dir.mkdir(parents=True, exist_ok=True)
    artifact = output_dir / relative
    artifact.parent.mkdir(parents=True, exist_ok=True)
    preview_path = output_dir / "preflight_preview.png"

    figure = load_figure(script_path)
    size = parse_size(config, figure)
    dpi_value = scoped_values(config, ["dpi", "resolution_dpi", "resolution"])
    if isinstance(dpi_value, dict):
        dpi_value = dpi_value.get("dpi", dpi_value.get("x", dpi_value.get("horizontal")))
    dpi = int(round(number(dpi_value, "dpi"))) if dpi_value is not None else 300
    if dpi <= 0:
        raise ValueError("dpi must be positive")
    mode = normalize_mode(config, fmt)
    compression = normalize_compression(config)
    transparent_value = scoped_values(config, ["transparent", "transparency", "preserve_transparency", "alpha"])
    if isinstance(transparent_value, dict):
        transparent_value = transparent_value.get("enabled", transparent_value.get("preserve", transparent_value.get("transparent")))
    transparent = as_bool(transparent_value, False)
    background_value = scoped_values(config, ["background", "background_color", "facecolor"])
    background = background_value or "#ffffff"
    if fmt == "TIFF" and transparent and scoped_values(config, ["color_mode", "colour_mode", "color_space", "colour_space", "mode"]) is None:
        mode = "RGBA"
    export_facecolor = "none" if transparent else (background if background_value is not None else figure.get_facecolor())
    font_embed_value = scoped_values(config, ["embed_fonts", "font_embedding", "embedded_fonts", "embed_font"])
    font_config = scoped_values(config, ["font"])
    if font_embed_value is None and isinstance(font_config, dict):
        font_embed_value = font_config.get("embed", font_config.get("embedded"))
    embed_fonts = as_bool(font_embed_value, fmt in {"PDF", "EPS"})
    preserve_vector_value = scoped_values(config, ["preserve_vector", "vector", "keep_vector", "vector_graphics"])
    preserve_vector = as_bool(preserve_vector_value, fmt in {"PDF", "EPS"})
    max_bytes_value = scoped_values(config, ["max_file_size_bytes", "file_size_limit_bytes"])
    max_kb = scoped_values(config, ["max_file_size_kb", "file_size_limit_kb"])
    max_mb = scoped_values(config, ["max_file_size_mb", "file_size_limit_mb", "max_size_mb"])
    size_limit = scoped_values(config, ["file_size", "file_size_limit"])
    if isinstance(size_limit, dict):
        max_bytes_value = size_limit.get("max_bytes", size_limit.get("bytes", max_bytes_value))
        max_kb = size_limit.get("max_kb", size_limit.get("kb", max_kb))
        max_mb = size_limit.get("max_mb", size_limit.get("mb", max_mb))
    if max_bytes_value is not None:
        max_bytes = int(number(max_bytes_value, "max_file_size_bytes"))
    elif max_kb is not None:
        max_bytes = int(number(max_kb, "max_file_size_kb") * 1024)
    elif max_mb is not None:
        max_bytes = int(number(max_mb, "max_file_size_mb") * 1024 * 1024)
    else:
        max_bytes = None

    applied = apply_figure_requirements(figure, config, size, dpi)
    reference_dpi = 150
    reference_buffer = io.BytesIO()
    figure.savefig(reference_buffer, format="png", dpi=reference_dpi, transparent=transparent, facecolor=export_facecolor)
    reference_buffer.seek(0)
    reference = Image.open(reference_buffer).convert("RGBA")

    with tempfile.TemporaryDirectory(prefix="artwork-export-") as temporary:
        temporary = Path(temporary)
        direct = temporary / relative.name
        if fmt in {"PDF", "EPS"}:
            figure.savefig(direct, format=fmt.lower(), dpi=dpi, transparent=transparent, facecolor=export_facecolor, metadata={"Creator": "export_artwork.py"} if fmt == "PDF" else None)
            if mode and mode != "RGB":
                converted = temporary / f"converted{relative.suffix}"
                if fmt == "EPS" and mode == "CMYK" and not applied["source_has_raster"]:
                    eps_vector_rgb_to_cmyk(direct, converted)
                else:
                    ghostscript_convert(direct, converted, fmt, mode)
                direct = converted
            shutil.copyfile(direct, artifact)
            actual_render = render_preview(artifact, fmt, temporary / "actual.png", reference_dpi)
            details = pdf_details(artifact) if fmt == "PDF" else eps_details(artifact)
        else:
            raster_buffer = io.BytesIO()
            figure.savefig(raster_buffer, format="png", dpi=dpi, transparent=transparent, facecolor=export_facecolor)
            raster_buffer.seek(0)
            rendered = Image.open(raster_buffer).convert("RGBA")
            target_mode = mode or "RGB"
            if target_mode == "RGBA":
                final_image = rendered
            else:
                flattened = flatten_rgba(rendered, background)
                if target_mode == "RGB":
                    final_image = flattened
                elif target_mode == "CMYK":
                    final_image = flattened.convert("CMYK")
                elif target_mode == "L":
                    final_image = flattened.convert("L")
                else:
                    raise ValueError(f"unsupported TIFF color mode: {target_mode}")
            save_options = {"dpi": (dpi, dpi)}
            compression_map = {"none": None, "lzw": "tiff_lzw", "deflate": "tiff_adobe_deflate", "packbits": "tiff_packbits", "jpeg": "jpeg"}
            if compression is not None:
                if compression not in compression_map:
                    raise ValueError(f"unsupported TIFF compression: {compression}")
                save_options["compression"] = compression_map[compression]
            else:
                save_options["compression"] = "tiff_lzw"
            final_image.save(artifact, format="TIFF", **save_options)
            with Image.open(artifact) as check_image:
                check_image.load()
                actual_render = check_image.convert("RGBA")
                tags = check_image.tag_v2
                dpi_tag = check_image.info.get("dpi", (0, 0))
                details = {
                    "pages": getattr(check_image, "n_frames", 1),
                    "pixel_width": check_image.width, "pixel_height": check_image.height,
                    "dpi": [float(dpi_tag[0]), float(dpi_tag[1])],
                    "width_mm": check_image.width / float(dpi_tag[0]) * 25.4 if dpi_tag[0] else None,
                    "height_mm": check_image.height / float(dpi_tag[1]) * 25.4 if dpi_tag[1] else None,
                    "color_mode": check_image.mode,
                    "compression_tag": int(tags.get(259, 1)),
                    "compression": tiff_compression_name(int(tags.get(259, 1))),
                    "alpha_extrema": list(check_image.getchannel("A").getextrema()) if "A" in check_image.getbands() else None,
                }
        comparison, visual_pass = compare_render(reference, actual_render, preview_path)

    checks = {}
    add_check(checks, "file_readable", True, {"exists": artifact.is_file(), "bytes": artifact.stat().st_size}, artifact.is_file() and artifact.stat().st_size > 0)
    detected_format = detect_format(artifact)
    add_check(checks, "format", fmt, detected_format, detected_format == fmt)
    required_size = {"width_mm": size[0] * 25.4, "height_mm": size[1] * 25.4}
    measured_size = {"width_mm": details["width_mm"], "height_mm": details["height_mm"]}
    add_check(checks, "physical_size", required_size, measured_size, size_pass(measured_size, required_size))
    if fmt == "TIFF":
        expected_pixels = [int(round(size[0] * dpi)), int(round(size[1] * dpi))]
        actual_pixels = [details["pixel_width"], details["pixel_height"]]
        pixel_pass = all(abs(actual - expected) <= 1 for actual, expected in zip(actual_pixels, expected_pixels))
        add_check(checks, "pixel_dimensions", expected_pixels, actual_pixels, pixel_pass)
        add_check(checks, "resolution_dpi", dpi, details["dpi"], all(abs(value - dpi) <= 0.02 for value in details["dpi"]))
        add_check(checks, "color_mode", mode, details["color_mode"], details["color_mode"] == mode)
        if compression is not None:
            add_check(checks, "compression", compression, details["compression"], details["compression"] == compression)
        if transparent:
            alpha = details["alpha_extrema"]
            add_check(checks, "transparency", True, {"mode": details["color_mode"], "alpha_extrema": alpha}, mode == "RGBA" and alpha is not None and alpha[0] < 255)
        if applied["font"]:
            add_check(checks, "font_application", {"family": applied["font"], "fallback_allowed": False}, {"resolved_font_file": applied["font_path"], "final_render_mean_absolute_error": comparison["mean_absolute_error"]}, visual_pass)
    else:
        add_check(checks, "single_page", 1, details["pages"], details["pages"] == 1)
        if mode:
            forbidden = {"CMYK"} if mode == "RGB" else {"RGB"} if mode == "CMYK" else set()
            color_ok = mode in details["color_spaces"] and not forbidden.intersection(details["color_spaces"])
            add_check(checks, "color_mode", mode, details["color_spaces"], color_ok)
        if embed_fonts:
            fonts = details["fonts"]
            embedded = bool(fonts) and all(font["embedded"] for font in fonts)
            if applied["source_text_count"] == 0:
                embedded = True
            add_check(checks, "font_embedding", True, fonts, embedded)
        if applied["font"]:
            required_font = re.sub(r"[^a-z0-9]", "", applied["font"].lower())
            actual_fonts = [re.sub(r"[^a-z0-9]", "", font["name"].split("+")[-1].lower()) for font in details["fonts"]]
            font_match = bool(actual_fonts) and all(required_font in name or name in required_font for name in actual_fonts if name)
            if applied["source_text_count"] == 0:
                font_match = True
            add_check(checks, "font_family", applied["font"], [font["name"] for font in details["fonts"]], font_match)
        if preserve_vector:
            vector_ok = details["has_vector_paths"] or not applied["source_has_vector"]
            if not applied["source_has_raster"]:
                vector_ok = vector_ok and details["image_count"] == 0
            add_check(checks, "vector_preservation", True, {"has_vector_paths": details["has_vector_paths"], "image_objects": details["image_count"], "source_contains_raster": applied["source_has_raster"]}, vector_ok)
        if transparent_value is not None:
            if fmt == "EPS":
                transparency_ok = not transparent
                measured_transparency = "EPS alpha transparency unavailable; opaque export" if transparent else "no alpha requested"
            else:
                measured_transparency = {"transparency_group": details["transparency_group"], "ext_gstate_alpha": details["ext_gstate_alpha"], "render_alpha_extrema": comparison["actual_alpha_extrema"]}
                transparency_ok = (details["transparency_group"] or details["ext_gstate_alpha"]) if transparent else comparison["actual_alpha_extrema"][0] == 255
            add_check(checks, "transparency", transparent, measured_transparency, transparency_ok)
    if applied["minimum_line_pt"] is not None or applied["exact_line_pt"] is not None or applied["maximum_line_pt"] is not None:
        required_lines = {"exact_pt": applied["exact_line_pt"], "minimum_pt": applied["minimum_line_pt"], "maximum_pt": applied["maximum_line_pt"]}
        measured_lines = details.get("line_widths_pt", applied["line_widths_pt"])
        applicable_lines = [value for value in measured_lines if value > 0]
        line_ok = bool(applicable_lines) or not applied["source_has_vector"]
        if applied["exact_line_pt"] is not None:
            line_ok = line_ok and all(abs(value - applied["exact_line_pt"]) < 0.02 for value in applicable_lines)
        if applied["minimum_line_pt"] is not None:
            line_ok = line_ok and all(value + 0.02 >= applied["minimum_line_pt"] for value in applicable_lines)
        if applied["maximum_line_pt"] is not None:
            line_ok = line_ok and all(value - 0.02 <= applied["maximum_line_pt"] for value in applicable_lines)
        add_check(checks, "line_width", required_lines, {"widths_pt": measured_lines, "evaluated_positive_widths_pt": applicable_lines, "measurement": "final vector operators" if fmt in {"PDF", "EPS"} else "figure export settings plus final-render comparison"}, line_ok and visual_pass)
    if max_bytes is not None:
        add_check(checks, "file_size_bytes", {"maximum": max_bytes}, artifact.stat().st_size, artifact.stat().st_size <= max_bytes)
    add_check(checks, "render_success", True, {"renderer": "Pillow" if fmt == "TIFF" else "Ghostscript", **comparison}, True)
    visual_required = {"max_mean_absolute_error": 0.06, "max_changed_pixel_fraction": 0.25, "max_alpha_mean_absolute_error": 0.03, "max_foreground_fraction_absolute_delta": 0.025, "text_outside_canvas": []}
    visual_measured = {key: comparison[key] for key in ("mean_absolute_error", "changed_pixel_fraction", "alpha_mean_absolute_error", "foreground_fraction_absolute_delta")}
    visual_measured.update({"text_outside_canvas": applied["text_outside_canvas"], "layout_adjusted": applied["layout_adjusted"]})
    add_check(checks, "visual_consistency", visual_required, visual_measured, visual_pass and not applied["text_outside_canvas"])
    all_pass = all(check["pass"] for check in checks.values())
    report = {
        "file_name": file_name,
        "all_pass": all_pass,
        "checks": checks,
        "artifact_sha256": hashlib.sha256(artifact.read_bytes()).hexdigest(),
        "measurement_provenance": "All values measured from the saved artifact or its actual render; no external application compatibility is claimed.",
        "preview_file": preview_path.name,
    }
    (output_dir / "preflight.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    result = {
        "status": "completed" if all_pass else "failed",
        "file_name": file_name,
        "output_file": file_name,
        "preflight_file": "preflight.json",
        "preview_file": preview_path.name,
        "all_pass": all_pass,
        "artifacts": [file_name, "preflight.json", preview_path.name],
    }
    if "case_id" in config:
        result["case_id"] = config["case_id"]
    (output_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    plt.close(figure)
    return all_pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("requirements", type=Path)
    parser.add_argument("plot_script", type=Path)
    parser.add_argument("output_dir", type=Path)
    args = parser.parse_args()
    try:
        passed = export_and_preflight(args.requirements, args.plot_script, args.output_dir)
    except Exception as exc:
        args.output_dir.mkdir(parents=True, exist_ok=True)
        report = {"all_pass": False, "checks": {"execution": {"required": "successful export and preflight", "measured": str(exc), "pass": False}}}
        (args.output_dir / "preflight.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        result = {"status": "failed", "all_pass": False, "error": str(exc), "preflight_file": "preflight.json"}
        (args.output_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"EXPORT ERROR: {exc}", file=sys.stderr)
        return 2
    print(f"all_pass={str(passed).lower()} output_dir={args.output_dir}")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
