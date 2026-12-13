#!/usr/bin/env python3
"""Export a Matplotlib make_figure() figure and preflight the exported file.

Usage:
    python export_artwork.py requirements.json figure_script.py output_dir

The input figure script must define make_figure() and return one matplotlib
Figure. No scientific data are changed. The exported page is never cropped with
bbox_inches='tight', because doing so would change its physical dimensions.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import traceback
import warnings
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterable

import matplotlib

matplotlib.use("Agg", force=True)
import matplotlib.colors as mcolors
from matplotlib import font_manager, rcParams
from matplotlib.lines import Line2D
from matplotlib.collections import Collection
from matplotlib.patches import Patch
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
import numpy as np
from PIL import Image

SCHEMA_VERSION = "1.0"
MISSING = object()
CORE_PDF_FONTS = {
    "courier", "courierbold", "courieroblique", "courierboldoblique",
    "helvetica", "helveticabold", "helveticaoblique", "helveticaboldoblique",
    "timesroman", "timesbold", "timesitalic", "timesbolditalic",
    "symbol", "zapfdingbats",
}


class RequirementError(ValueError):
    """Invalid, ambiguous, or unsafe input requirements."""


def norm(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value).lower())


def as_bool(value: Any, default: bool = False) -> bool:
    if value is MISSING or value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "y", "on", "required", "preserve", "transparent"}:
        return True
    if text in {"0", "false", "no", "n", "off", "none", "flatten", "opaque"}:
        return False
    raise RequirementError(f"Cannot parse boolean value: {value!r}")


def as_float(value: Any) -> float:
    if isinstance(value, bool):
        raise RequirementError(f"Expected a number, got {value!r}")
    if isinstance(value, (int, float)):
        return float(value)
    match = re.search(r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?", str(value))
    if not match:
        raise RequirementError(f"Expected a number, got {value!r}")
    return float(match.group(0))


def number_unit(value: Any, default_unit: str) -> tuple[float, str]:
    if isinstance(value, dict):
        number = value.get("value", value.get("size", value.get("amount", MISSING)))
        if number is MISSING:
            raise RequirementError(f"Missing numeric value in {value!r}")
        unit = str(value.get("unit", value.get("units", default_unit)))
        return as_float(number), unit
    if isinstance(value, (list, tuple)) and len(value) == 2:
        return as_float(value[0]), str(value[1])
    text = str(value).strip().lower()
    number = as_float(text)
    match = re.search(r"(?:mm|cm|inch|inches|in|pt|point|points|px|pixel|pixels|kb|kib|mb|mib|gb|bytes?|b)\s*$", text)
    return number, (match.group(0) if match else default_unit)


def to_inches(value: Any, default_unit: str = "mm") -> float:
    number, unit = number_unit(value, default_unit)
    unit = norm(unit)
    if unit == "mm":
        return number / 25.4
    if unit == "cm":
        return number / 2.54
    if unit in {"in", "inch", "inches"}:
        return number
    if unit in {"pt", "point", "points"}:
        return number / 72.0
    raise RequirementError(f"Unsupported physical dimension unit: {unit!r}")


def finite_positive(value: float, label: str) -> float:
    if not math.isfinite(value) or value <= 0:
        raise RequirementError(f"{label} must be finite and positive, got {value}")
    return value


def safe_output_path(output_dir: Path, file_name: str) -> Path:
    relative = Path(file_name)
    if relative.is_absolute() or ".." in relative.parts:
        raise RequirementError("file_name must be a safe relative path inside output_dir")
    root = output_dir.resolve()
    destination = (output_dir / relative).resolve()
    if destination != root and root not in destination.parents:
        raise RequirementError("file_name escapes output_dir")
    destination.parent.mkdir(parents=True, exist_ok=True)
    return destination


class Requirements:
    """Read common flat and nested requirement spellings without inventing values."""

    def __init__(self, raw: dict[str, Any]):
        if not isinstance(raw, dict):
            raise RequirementError("The requirements JSON root must be an object")
        self.raw = raw
        self._root = {norm(key): value for key, value in raw.items()}
        self._leaves: list[tuple[str, str, Any]] = []

        def walk(value: Any, path: tuple[str, ...]) -> None:
            if isinstance(value, dict):
                for key, child in value.items():
                    walk(child, path + (str(key),))
            else:
                self._leaves.append((norm(path[-1]) if path else "", norm(".".join(path)), value))

        walk(raw, ())
        self.file_name = self._required_string("file_name", "filename", "output_file", "output_name")
        extension = Path(self.file_name).suffix.lower().lstrip(".")
        requested_format = self.get("format", "file_format", "output_format", default=MISSING)
        inferred_format = self.canonical_format(requested_format if requested_format is not MISSING else extension)
        if extension and self.canonical_format(extension) != inferred_format:
            raise RequirementError("file_name extension disagrees with the requested format")
        self.format = inferred_format
        self.width_in = self._dimension("width")
        self.height_in = self._dimension("height")
        if (self.width_in is None) != (self.height_in is None):
            raise RequirementError("width and height must be supplied together")
        if self.width_in is None:
            size = self.get("physical_size", "figure_size", "page_size", "size", default=MISSING)
            if size is not MISSING:
                default_unit = str(self.get("dimension_units", "size_units", "units", default="mm"))
                if isinstance(size, dict):
                    self.width_in = to_inches(size.get("width", size.get("w")), default_unit)
                    self.height_in = to_inches(size.get("height", size.get("h")), default_unit)
                elif isinstance(size, (list, tuple)) and len(size) >= 2:
                    self.width_in = to_inches(size[0], default_unit)
                    self.height_in = to_inches(size[1], default_unit)
                else:
                    raise RequirementError("size must contain width and height")
        if self.width_in is not None:
            self.width_in = finite_positive(self.width_in, "width")
            self.height_in = finite_positive(self.height_in, "height")
        dpi_value = self.get("dpi", "resolution_dpi", "raster_dpi", "resolution", default=MISSING)
        if isinstance(dpi_value, dict):
            dpi_value = dpi_value.get("dpi", dpi_value.get("value", MISSING))
        if dpi_value is MISSING and isinstance(self.raw.get("resolution"), (int, float, str)):
            dpi_value = self.raw["resolution"]
        self.dpi_required = dpi_value is not MISSING
        self.dpi = finite_positive(as_float(dpi_value), "dpi") if self.dpi_required else 300.0
        color_value = self.get("color_mode", "colour_mode", "color_space", "colour_space", "colorspace", default=MISSING)
        self.color_required = color_value is not MISSING
        self.color_mode = self.canonical_color(color_value if self.color_required else "RGB")
        transparent_value = self.get("transparent_background", "background_transparent", "transparency", "transparent", default=MISSING)
        self.transparent = as_bool(transparent_value, False)
        flatten_value = self.get("flatten_transparency", "flatten_alpha", default=MISSING)
        self.flatten = as_bool(flatten_value, self.format == "eps")
        background = self.get("background", "background_color", "background_colour", default="#FFFFFF")
        self.background = mcolors.to_rgba(background)
        self.font_family = self.get("font_family", "font", "typeface", default=MISSING)
        if isinstance(self.font_family, dict):
            self.font_family = self.font_family.get("family", self.font_family.get("name", MISSING))
        self.font_path = self.get("font_path", "font_file", default=MISSING)
        self.font_size = self.get("font_size_pt", "text_size_pt", default=MISSING)
        self.min_font_size = self.get("min_font_size_pt", "minimum_font_size_pt", default=MISSING)
        self.allow_font_substitution = as_bool(self.get("allow_font_substitution", default=False))
        embed_value = self.get("embed_fonts", "font_embedding", "font_embedded", "embed_font", default=MISSING)
        self.font_embed_required = embed_value is not MISSING
        self.embed_fonts = as_bool(embed_value, self.format in {"pdf", "eps"})
        vector_value = self.get("preserve_vector", "vector_preserved", "keep_vector", "vector", default=MISSING)
        self.vector_required = vector_value is not MISSING
        self.preserve_vector = as_bool(vector_value, self.format in {"pdf", "eps"})
        line_value = self.get("min_line_width_pt", "minimum_line_width_pt", "line_width_min_pt", default=MISSING)
        self.min_line_width = as_float(line_value) if line_value is not MISSING else None
        if self.min_line_width is not None and self.min_line_width < 0:
            raise RequirementError("min_line_width_pt cannot be negative")
        compression_value = self.get("compression", "tiff_compression", "compression_method", default=MISSING)
        self.compression_required = compression_value is not MISSING
        self.compression = self.canonical_compression(compression_value if self.compression_required else "lzw")
        self.max_bytes = self._file_size_limit()
        self.min_source_dpi_value = self.get("min_source_image_dpi", "minimum_source_dpi", default=MISSING)
        self.min_source_dpi = as_float(self.min_source_dpi_value) if self.min_source_dpi_value is not MISSING else None

    def _required_string(self, *names: str) -> str:
        value = self.get(*names, default=MISSING)
        if value is MISSING or not str(value).strip():
            raise RequirementError(f"Missing required field {names[0]}")
        return str(value)

    def get(self, *names: str, default: Any = MISSING) -> Any:
        keys = [norm(name) for name in names]
        for key in keys:
            if key in self._root:
                return self._root[key]
        matches = [(path, value) for leaf, path, value in self._leaves for key in keys if leaf == key or path == key]
        if matches:
            matches.sort(key=lambda item: (len(item[0]), item[0]))
            return matches[0][1]
        return default

    def _dimension(self, kind: str) -> float | None:
        for unit in ("mm", "cm", "in", "inch", "pt"):
            value = self.get(f"{kind}_{unit}", f"figure_{kind}_{unit}", f"page_{kind}_{unit}", default=MISSING)
            if value is not MISSING:
                return to_inches(value, unit)
        value = self.get(kind, f"figure_{kind}", f"page_{kind}", f"physical_{kind}", f"finished_{kind}", default=MISSING)
        if value is MISSING:
            return None
        default_unit = str(self.get("dimension_units", "size_units", "units", default="mm"))
        return to_inches(value, default_unit)

    def _file_size_limit(self) -> int | None:
        units = {
            "bytes": 1, "byte": 1, "b": 1,
            "kb": 1000, "kib": 1024,
            "mb": 1000**2, "mib": 1024**2,
            "gb": 1000**3, "gib": 1024**3,
        }
        for suffix, multiplier in units.items():
            value = self.get(f"max_file_size_{suffix}", f"max_size_{suffix}", f"file_size_max_{suffix}", default=MISSING)
            if value is not MISSING:
                return max(0, int(as_float(value) * multiplier))
        value = self.get("max_file_size", "file_size_limit", "max_size", default=MISSING)
        if value is MISSING:
            return None
        if isinstance(value, dict):
            amount = as_float(value.get("value", value.get("max")))
            unit = norm(value.get("unit", value.get("units", "bytes")))
        else:
            amount, unit = number_unit(value, "mb")
            unit = norm(unit)
        if unit not in units:
            raise RequirementError(f"Unsupported file-size unit: {unit!r}")
        return max(0, int(amount * units[unit]))

    @staticmethod
    def canonical_format(value: Any) -> str:
        key = norm(value)
        mapping = {"tif": "tiff", "tiff": "tiff", "pdf": "pdf", "eps": "eps", "ps": "eps", "epsf": "eps"}
        if key not in mapping:
            raise RequirementError(f"Unsupported output format: {value!r}; expected TIFF, PDF, or EPS")
        return mapping[key]

    @staticmethod
    def canonical_color(value: Any) -> str:
        key = norm(value)
        mapping = {
            "rgb": "RGB", "rgba": "RGBA", "cmyk": "CMYK", "devicecmyk": "CMYK",
            "devicergb": "RGB", "gray": "L", "grey": "L", "grayscale": "L", "greyscale": "L",
            "devicegray": "L", "grey8": "L", "gray8": "L", "monochrome": "L", "l": "L",
        }
        if key not in mapping:
            raise RequirementError(f"Unsupported color mode: {value!r}")
        return mapping[key]

    @staticmethod
    def canonical_compression(value: Any) -> str:
        key = norm(value)
        mapping = {
            "none": "none", "uncompressed": "none", "raw": "none", "1": "none",
            "lzw": "lzw", "lempelzivwelch": "lzw",
            "deflate": "deflate", "zip": "deflate", "adobedeflate": "deflate", "flatedecode": "flate", "flate": "flate", "zlib": "deflate",
            "jpeg": "jpeg", "jpg": "jpeg", "packbits": "packbits",
        }
        if key not in mapping:
            raise RequirementError(f"Unsupported compression: {value!r}")
        return mapping[key]


def load_figure(script_path: Path) -> Figure:
    script_path = script_path.resolve()
    specification = importlib.util.spec_from_file_location(f"playground_figure_{os.getpid()}", script_path)
    if specification is None or specification.loader is None:
        raise ImportError(f"Cannot import figure script: {script_path}")
    module = importlib.util.module_from_spec(specification)
    sys.path.insert(0, str(script_path.parent))
    try:
        specification.loader.exec_module(module)
    finally:
        sys.path.pop(0)
    make_figure = getattr(module, "make_figure", None)
    if not callable(make_figure):
        raise TypeError("The figure script does not define callable make_figure()")
    figure = make_figure()
    if not isinstance(figure, Figure):
        raise TypeError(f"make_figure() returned {type(figure).__name__}, not matplotlib.figure.Figure")
    return figure


def requested_font_name(value: Any) -> str | None:
    if value is MISSING or value is None:
        return None
    if isinstance(value, (list, tuple)):
        return str(value[0]) if value else None
    return str(value).split(",")[0].strip()


def resolve_font(requested: str | None, font_path: Any) -> tuple[str | None, str | None, str | None]:
    """Return applied family, font file, and honest substitution warning."""
    if font_path is not MISSING:
        path = Path(str(font_path)).expanduser()
        if not path.is_file():
            raise RequirementError(f"font_path does not name an existing file: {path}")
        font_manager.fontManager.addfont(str(path))
        embedded_name = font_manager.FontProperties(fname=str(path)).get_name()
        if requested is None:
            requested = embedded_name
    if requested is None:
        return None, None, None
    try:
        path = font_manager.findfont(font_manager.FontProperties(family=requested), fallback_to_default=False)
        return requested, path, None
    except ValueError:
        aliases = {
            "arial": "Liberation Sans",
            "helvetica": "Liberation Sans",
            "times new roman": "Liberation Serif",
            "times": "Nimbus Roman",
            "courier new": "Liberation Mono",
        }
        substitute = aliases.get(requested.lower())
        if substitute:
            try:
                path = font_manager.findfont(font_manager.FontProperties(family=substitute), fallback_to_default=False)
                return substitute, path, f"Requested font {requested!r} is unavailable; substituted {substitute!r}."
            except ValueError:
                pass
        fallback = "DejaVu Sans"
        path = font_manager.findfont(font_manager.FontProperties(family=fallback), fallback_to_default=True)
        return fallback, path, f"Requested font {requested!r} is unavailable; substituted {fallback!r}."


def configure_matplotlib(requirements: Requirements) -> tuple[str | None, str | None, list[str]]:
    requested = requested_font_name(requirements.font_family)
    applied, font_path, font_messages = resolve_font(requested, requirements.font_path)
    if applied:
        rcParams["font.family"] = "sans-serif"
        rcParams["font.sans-serif"] = [applied, "DejaVu Sans"]
    rcParams["axes.unicode_minus"] = True
    rcParams["mathtext.fontset"] = "dejavusans"
    rcParams["pdf.fonttype"] = 42 if requirements.embed_fonts else 3
    rcParams["ps.fonttype"] = 42 if requirements.embed_fonts else 3
    rcParams["pdf.use14corefonts"] = not requirements.embed_fonts
    rcParams["pdf.compression"] = 6
    rcParams["savefig.bbox"] = None
    rcParams["savefig.pad_inches"] = 0.0
    return requested, applied, font_messages or []


def iter_artists(figure: Figure) -> Iterable[Any]:
    yield from figure.findobj(include_self=True)


def opaque_rgba(value: Any, background: tuple[float, ...], alpha_multiplier: float = 1.0) -> Any:
    colors = np.asarray(mcolors.to_rgba_array(value), dtype=float)
    alpha = np.clip(colors[:, 3] * alpha_multiplier, 0.0, 1.0)
    backdrop = np.asarray(background[:3], dtype=float)
    colors[:, :3] = colors[:, :3] * alpha[:, None] + backdrop[None, :] * (1.0 - alpha[:, None])
    colors[:, 3] = np.where(alpha <= 0.0, 0.0, 1.0)
    return colors[0] if colors.shape[0] == 1 else colors


def flatten_common_artist_alpha(figure: Figure, background: tuple[float, ...]) -> int:
    """Flatten ordinary vector colors without converting the page to an image.

    Images with alpha are left for the backend/preflight to report: preblending
    pixels here would alter scientific image data without their display context.
    """
    adjusted = 0
    for artist in figure.findobj(include_self=True):
        alpha = artist.get_alpha() if hasattr(artist, "get_alpha") else None
        multiplier = 1.0 if alpha is None else float(alpha)
        changed = False
        try:
            if isinstance(artist, Line2D):
                artist.set_color(opaque_rgba(artist.get_color(), background, multiplier))
                changed = True
            elif isinstance(artist, matplotlib.text.Text):
                artist.set_color(opaque_rgba(artist.get_color(), background, multiplier))
                changed = True
            elif isinstance(artist, (Patch, Collection)):
                face = artist.get_facecolor()
                edge = artist.get_edgecolor()
                if np.asarray(face).size:
                    artist.set_facecolor(opaque_rgba(face, background, multiplier))
                if np.asarray(edge).size:
                    artist.set_edgecolor(opaque_rgba(edge, background, multiplier))
                changed = True
            if changed and alpha is not None and hasattr(artist, "set_alpha"):
                artist.set_alpha(1.0)
            adjusted += int(changed)
        except (TypeError, ValueError, AttributeError):
            # Unsupported artists remain untouched; PDF transparency resources
            # and rendering checks will report any unresolved alpha truthfully.
            continue
    return adjusted


def style_figure(figure: Figure, requirements: Requirements, applied_font: str | None) -> dict[str, Any]:
    font_scale = 1.0
    if requirements.width_in is not None:
        original_width, original_height = figure.get_size_inches()
        font_scale = min(1.0, requirements.width_in / original_width, requirements.height_in / original_height)
        figure.set_size_inches(requirements.width_in, requirements.height_in, forward=True)
    texts = list(figure.findobj(match=matplotlib.text.Text))
    if applied_font:
        for text in texts:
            text.set_family(applied_font)
    if requirements.font_size is not MISSING:
        size = as_float(requirements.font_size)
        for text in texts:
            text.set_fontsize(size)
    elif font_scale < 1.0:
        # Preserve the source design's relative typography when its physical
        # page is reduced, instead of shrinking axes while leaving huge text.
        for text in texts:
            text.set_fontsize(text.get_fontsize() * font_scale)
    if requirements.min_font_size is not MISSING:
        minimum = as_float(requirements.min_font_size)
        for text in texts:
            if text.get_fontsize() < minimum:
                text.set_fontsize(minimum)
    changed_strokes = 0
    if requirements.min_line_width is not None:
        minimum = requirements.min_line_width
        for artist in iter_artists(figure):
            if isinstance(artist, Line2D):
                width = artist.get_linewidth()
                if width > 0 and width < minimum:
                    artist.set_linewidth(minimum)
                    changed_strokes += 1
            elif hasattr(artist, "get_linewidth") and hasattr(artist, "set_linewidth"):
                try:
                    value = artist.get_linewidth()
                    if np.isscalar(value) and float(value) > 0 and float(value) < minimum:
                        artist.set_linewidth(minimum)
                        changed_strokes += 1
                except (TypeError, ValueError, AttributeError):
                    pass
            if hasattr(artist, "get_linewidths") and hasattr(artist, "set_linewidths"):
                try:
                    widths = np.asarray(artist.get_linewidths(), dtype=float)
                    adjusted = np.where(widths > 0, np.maximum(widths, minimum), widths)
                    if not np.array_equal(widths, adjusted):
                        artist.set_linewidths(adjusted)
                        changed_strokes += 1
                except (TypeError, ValueError, AttributeError):
                    pass
    figure.patch.set_facecolor(requirements.background)
    figure.patch.set_alpha(0.0 if requirements.transparent else 1.0)
    if requirements.transparent:
        for axis in figure.axes:
            axis.patch.set_visible(False)
    flattened_alpha = flatten_common_artist_alpha(figure, requirements.background) if requirements.flatten else 0
    return {"adjusted_strokes": changed_strokes, "proportional_font_scale": font_scale, "vector_artists_alpha_flattened": flattened_alpha}


def draw_and_measure_layout(figure: Figure) -> dict[str, Any]:
    canvas = FigureCanvasAgg(figure)
    canvas.draw()
    renderer = canvas.get_renderer()
    tight = figure.get_tightbbox(renderer)
    page = figure.bbox
    if tight is None:
        return {"bounds_px": None, "page_px": [float(page.width), float(page.height)], "clipped": False}
    # Figure.get_tightbbox() returns inches, unlike get_window_extent().
    bounds = [float(tight.x0 * figure.dpi), float(tight.y0 * figure.dpi), float(tight.x1 * figure.dpi), float(tight.y1 * figure.dpi)]
    tight = matplotlib.transforms.Bbox.from_extents(*bounds)
    tolerance = 1.5
    clipped = (
        not all(math.isfinite(value) for value in bounds)
        or tight.x0 < -tolerance or tight.y0 < -tolerance
        or tight.x1 > page.width + tolerance or tight.y1 > page.height + tolerance
    )
    return {"bounds_px": bounds, "page_px": [float(page.width), float(page.height)], "clipped": bool(clipped)}


def fit_layout_without_cropping(figure: Figure, min_font_size: float | None = None) -> dict[str, Any]:
    """Repair out-of-page labels while retaining the specified page size."""
    initial = draw_and_measure_layout(figure)
    actions: list[str] = []
    if initial["clipped"]:
        try:
            figure.set_layout_engine("tight", pad=0.25)
            draw_and_measure_layout(figure)
            actions.append("tight_layout")
        except Exception:
            actions.append("tight_layout_unavailable")
        current = draw_and_measure_layout(figure)
        # Freeze the one-time tight_layout result before manually positioning
        # axes; otherwise every draw reapplies it and undoes the adjustment.
        figure.set_layout_engine("none")
        # Fixed-position axes do not always respond to tight_layout. Shrink and
        # center them iteratively instead of cropping the output page.
        for _ in range(8):
            if not current["clipped"]:
                break
            positions = [axis.get_position() for axis in figure.axes]
            if not positions:
                break
            for axis, position in zip(figure.axes, positions):
                factor = 0.90
                x0 = 0.5 + (position.x0 - 0.5) * factor
                y0 = 0.5 + (position.y0 - 0.5) * factor
                axis.set_position([x0, y0, position.width * factor, position.height * factor])
            actions.append("shrink_fixed_axes_0.90")
            current = draw_and_measure_layout(figure)
        text_artists = list(figure.texts)
        for axis in figure.axes:
            text_artists.extend(axis.texts)
            text_artists.extend([axis.title, axis._left_title, axis._right_title, axis.xaxis.label, axis.yaxis.label])
        text_artists = list(dict.fromkeys(text for text in text_artists if text.get_visible()))
        if current["clipped"] and text_artists:
            canvas = FigureCanvasAgg(figure)
            canvas.draw()
            renderer = canvas.get_renderer()
            margin = 3.0
            page_width, page_height = float(figure.bbox.width), float(figure.bbox.height)
            for text in text_artists:
                bounds = text.get_window_extent(renderer=renderer)
                available_width, available_height = page_width - 2 * margin, page_height - 2 * margin
                scale = min(1.0, available_width / bounds.width if bounds.width > 0 else 1.0, available_height / bounds.height if bounds.height > 0 else 1.0)
                if scale < 1.0:
                    text.set_fontsize(max(min_font_size or 1.0, text.get_fontsize() * scale * 0.98))
            canvas.draw()
            renderer = canvas.get_renderer()
            for text in text_artists:
                bounds = text.get_window_extent(renderer=renderer)
                if not all(math.isfinite(value) for value in bounds.extents):
                    continue
                dx = margin - bounds.x0 if bounds.x0 < margin else page_width - margin - bounds.x1 if bounds.x1 > page_width - margin else 0.0
                dy = margin - bounds.y0 if bounds.y0 < margin else page_height - margin - bounds.y1 if bounds.y1 > page_height - margin else 0.0
                if dx or dy:
                    position = text.get_position()
                    transform = text.get_transform()
                    display_position = transform.transform(position)
                    adjusted_position = transform.inverted().transform((display_position[0] + dx, display_position[1] + dy))
                    text.set_position(adjusted_position)
            actions.append("fit_figure_and_annotation_text")
            current = draw_and_measure_layout(figure)
    final = draw_and_measure_layout(figure)
    return {"actions": actions, "initial": initial, "final": final}


def measure_major_text_overlap(figure: Figure) -> dict[str, Any]:
    """Detect material overlaps among titles, labels, and annotations.

    Tick labels and legend internals are intentionally excluded: their ordinary
    spacing is backend/layout-engine controlled and produces false pair matches.
    """
    canvas = FigureCanvasAgg(figure)
    canvas.draw()
    renderer = canvas.get_renderer()
    artists = list(figure.texts)
    for axis in figure.axes:
        artists.extend(axis.texts)
        artists.extend([axis.title, axis._left_title, axis._right_title, axis.xaxis.label, axis.yaxis.label])
    records = []
    for artist in dict.fromkeys(artists):
        if not artist.get_visible() or not artist.get_text().strip():
            continue
        bounds = artist.get_window_extent(renderer=renderer)
        if bounds.width > 0 and bounds.height > 0 and all(math.isfinite(value) for value in bounds.extents):
            records.append((artist.get_text(), bounds))
    overlaps = []
    for index, (first_text, first) in enumerate(records):
        for second_text, second in records[index + 1:]:
            intersection = first.overlaps(second)
            if not intersection:
                continue
            x0, y0 = max(first.x0, second.x0), max(first.y0, second.y0)
            x1, y1 = min(first.x1, second.x1), min(first.y1, second.y1)
            area = max(0.0, x1 - x0) * max(0.0, y1 - y0)
            fraction = area / min(first.width * first.height, second.width * second.height)
            if area > 4.0 and fraction > 0.12:
                overlaps.append({
                    "first": first_text[:100], "second": second_text[:100],
                    "intersection_area_px2": float(area), "smaller_text_area_fraction": float(fraction),
                })
    return {"threshold": {"area_px2": 4.0, "smaller_text_area_fraction": 0.12}, "overlaps": overlaps}


def source_effective_image_dpi(figure: Figure) -> list[dict[str, Any]]:
    """Report original raster-array detail; never describe upsampling as recovery."""
    canvas = FigureCanvasAgg(figure)
    canvas.draw()
    renderer = canvas.get_renderer()
    figure_dpi = float(figure.dpi)
    records: list[dict[str, Any]] = []
    for axis in figure.axes:
        for image in axis.images:
            array = image.get_array()
            if array is None or getattr(array, "ndim", 0) < 2:
                continue
            bbox = image.get_window_extent(renderer=renderer)
            width_in = bbox.width / figure_dpi
            height_in = bbox.height / figure_dpi
            x_dpi = float(array.shape[1] / width_in) if width_in > 0 else None
            y_dpi = float(array.shape[0] / height_in) if height_in > 0 else None
            records.append({"source_pixels": [int(array.shape[1]), int(array.shape[0])], "x_dpi": x_dpi, "y_dpi": y_dpi})
    return records


@contextmanager
def captured_warnings():
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        yield caught


def save_source_reference(figure: Figure, dpi: float, transparent: bool, background: tuple[float, ...]) -> Image.Image:
    buffer = io.BytesIO()
    figure.savefig(
        buffer, format="png", dpi=dpi, transparent=transparent,
        facecolor=(0, 0, 0, 0) if transparent else background,
        edgecolor="none", bbox_inches=None, pad_inches=0,
    )
    buffer.seek(0)
    with Image.open(buffer) as image:
        return image.convert("RGBA")


def tiff_compression_argument(required: str) -> str:
    return {
        "none": "raw", "lzw": "tiff_lzw", "deflate": "tiff_adobe_deflate",
        "jpeg": "jpeg", "packbits": "packbits",
    }.get(required, "tiff_lzw")


def export_tiff(figure: Figure, path: Path, requirements: Requirements) -> None:
    canvas = FigureCanvasAgg(figure)
    figure.set_dpi(requirements.dpi)
    canvas.draw()
    rgba = np.asarray(canvas.buffer_rgba()).copy()
    image = Image.fromarray(rgba, mode="RGBA")
    if requirements.transparent and requirements.color_mode == "RGBA":
        output = image
    else:
        backdrop = Image.new("RGBA", image.size, tuple(int(round(channel * 255)) for channel in requirements.background))
        backdrop.alpha_composite(image)
        flattened = backdrop.convert("RGB")
        output = flattened if requirements.color_mode == "RGB" else flattened.convert(requirements.color_mode)
    kwargs: dict[str, Any] = {
        "format": "TIFF",
        "dpi": (requirements.dpi, requirements.dpi),
        "compression": tiff_compression_argument(requirements.compression),
    }
    if requirements.compression == "jpeg":
        kwargs["quality"] = 95
        kwargs["subsampling"] = 0
    output.save(path, **kwargs)
    if requirements.max_bytes is not None and requirements.compression == "jpeg":
        quality = 90
        while path.stat().st_size > requirements.max_bytes and quality >= 20:
            output.save(path, quality=quality, **{key: value for key, value in kwargs.items() if key != "quality"})
            quality -= 10


def ghostscript() -> str | None:
    return shutil.which("gs") or shutil.which("gswin64c")


def run_command(command: list[str], timeout: int = 180) -> dict[str, Any]:
    try:
        completed = subprocess.run(
            command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, errors="replace", timeout=timeout, check=False,
        )
        return {
            "returncode": completed.returncode,
            "stdout": completed.stdout[-8000:], "stderr": completed.stderr[-8000:],
        }
    except (OSError, subprocess.TimeoutExpired) as error:
        return {"returncode": None, "stdout": "", "stderr": str(error)}


def postprocess_vector(source: Path, destination: Path, requirements: Requirements) -> dict[str, Any]:
    executable = ghostscript()
    if executable is None:
        return {"ok": False, "message": "Ghostscript is required for requested color conversion or transparency flattening"}
    is_pdf = requirements.format == "pdf"
    device = "pdfwrite" if is_pdf else "eps2write"
    command = [
        executable, "-q", "-dSAFER", "-dNOPAUSE", "-dBATCH", f"-sDEVICE={device}",
        "-dAutoRotatePages=/None", "-dEmbedAllFonts=true", "-dSubsetFonts=true",
        "-dDownsampleColorImages=false", "-dDownsampleGrayImages=false", "-dDownsampleMonoImages=false",
    ]
    # Alpha is composited on ordinary vector artists before this step. Keeping
    # PDF 1.7 avoids pdfwrite's full-page raster fallback for zero-alpha edges.
    command.append("-dCompatibilityLevel=1.7")
    if requirements.color_mode == "CMYK":
        command += ["-sProcessColorModel=DeviceCMYK", "-sColorConversionStrategy=CMYK", "-dOverrideICC"]
    elif requirements.color_mode == "L":
        command += ["-sProcessColorModel=DeviceGray", "-sColorConversionStrategy=Gray", "-dOverrideICC"]
    elif requirements.color_mode == "RGB":
        command += ["-sProcessColorModel=DeviceRGB", "-sColorConversionStrategy=RGB", "-dOverrideICC"]
    if not is_pdf:
        command.append("-dEPSCrop")
    command += [f"-sOutputFile={destination}", str(source)]
    result = run_command(command)
    result["ok"] = result["returncode"] == 0 and destination.is_file() and destination.stat().st_size > 0
    return result


def restore_eps_page_bounds(original: Path, converted: Path) -> None:
    """Retain the source DSC page extents after eps2write color conversion."""
    source = original.read_bytes().decode("latin1", errors="strict")
    target = converted.read_bytes().decode("latin1", errors="strict")
    for key in ("BoundingBox", "HiResBoundingBox"):
        match = re.search(rf"^%%{key}:.*$", source, re.MULTILINE)
        if match:
            target, count = re.subn(rf"^%%{key}:.*$", match.group(0), target, count=1, flags=re.MULTILINE)
            if count != 1:
                raise ValueError(f"Converted EPS has no {key} record to restore")
    converted.write_bytes(target.encode("latin1"))


def export_vector(figure: Figure, path: Path, requirements: Requirements) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="artwork-export-") as temporary:
        original = Path(temporary) / f"direct.{requirements.format}"
        figure.savefig(
            original, format=requirements.format, dpi=requirements.dpi,
            transparent=requirements.transparent and requirements.format == "pdf",
            facecolor="none" if requirements.transparent and requirements.format == "pdf" else requirements.background,
            edgecolor=requirements.background if requirements.flatten and not requirements.transparent else "none",
            bbox_inches=None, pad_inches=0,
            metadata={"Creator": "export_artwork.py"},
        )
        needs_conversion = requirements.color_mode in {"CMYK", "L"}
        # Ordinary vector alpha is already flattened by style_figure(). Do not
        # invoke a PDF 1.3 raster fallback merely to change the PDF version.
        if needs_conversion:
            converted = Path(temporary) / f"converted.{requirements.format}"
            result = postprocess_vector(original, converted, requirements)
            if result["ok"]:
                if requirements.format == "eps":
                    restore_eps_page_bounds(original, converted)
                shutil.copyfile(converted, path)
            else:
                shutil.copyfile(original, path)
            return result
        shutil.copyfile(original, path)
        return {"ok": True, "message": "Direct Matplotlib vector export"}


def actual_tiff_properties(path: Path) -> dict[str, Any]:
    with Image.open(path) as image:
        image.load()
        tags = image.tag_v2
        resolution_unit = int(tags.get(296, 2))
        x_resolution = float(tags.get(282, image.info.get("dpi", (0, 0))[0]))
        y_resolution = float(tags.get(283, image.info.get("dpi", (0, 0))[1]))
        if resolution_unit == 3:
            x_resolution *= 2.54
            y_resolution *= 2.54
        compression_code = int(tags.get(259, 1))
        compression_map = {1: "none", 5: "lzw", 7: "jpeg", 8: "deflate", 32773: "packbits", 32946: "deflate"}
        dpi = [x_resolution, y_resolution]
        return {
            "format": image.format,
            "mode": image.mode,
            "pixels": [int(image.width), int(image.height)],
            "dpi": dpi,
            "size_in": [image.width / x_resolution if x_resolution else None, image.height / y_resolution if y_resolution else None],
            "resolution_unit": resolution_unit,
            "compression_code": compression_code,
            "compression": compression_map.get(compression_code, f"unknown_{compression_code}"),
            "has_alpha": "A" in image.getbands() or "transparency" in image.info,
        }


def indirect(value: Any) -> Any:
    try:
        return value.get_object()
    except AttributeError:
        return value


def inspect_pdf(path: Path) -> dict[str, Any]:
    from pypdf import PdfReader

    reader = PdfReader(str(path), strict=False)
    if reader.is_encrypted:
        raise ValueError("Encrypted PDF cannot be preflighted without a password")
    if len(reader.pages) != 1:
        raise ValueError(f"Expected one page, found {len(reader.pages)}")
    page = reader.pages[0]
    width_pt = float(page.mediabox.width)
    height_pt = float(page.mediabox.height)
    fonts: list[dict[str, Any]] = []
    images: list[dict[str, Any]] = []
    graphics_states: list[dict[str, Any]] = []
    visited: set[int] = set()

    def resources_walk(resources: Any) -> None:
        resources = indirect(resources)
        if not resources or id(resources) in visited:
            return
        visited.add(id(resources))
        for name, reference in indirect(resources.get("/ExtGState", {})).items():
            state = indirect(reference)
            fill_alpha = float(indirect(state.get("/ca", 1.0)))
            stroke_alpha = float(indirect(state.get("/CA", 1.0)))
            graphics_states.append({"name": str(name), "fill_alpha": fill_alpha, "stroke_alpha": stroke_alpha})
        for reference in indirect(resources.get("/Font", {})).values():
            font = indirect(reference)
            descriptor = indirect(font.get("/FontDescriptor", {}))
            base_font = str(font.get("/BaseFont", "unknown")).lstrip("/")
            descendant = indirect(font.get("/DescendantFonts", []))
            if descendant:
                first = indirect(descendant[0])
                descriptor = indirect(first.get("/FontDescriptor", descriptor))
            embedded = any(descriptor and descriptor.get(key) is not None for key in ("/FontFile", "/FontFile2", "/FontFile3"))
            fonts.append({
                "name": base_font, "subtype": str(font.get("/Subtype", "unknown")),
                "embedded": bool(embedded), "file": str(font),
            })
        for name, reference in indirect(resources.get("/XObject", {})).items():
            xobject = indirect(reference)
            subtype = str(xobject.get("/Subtype", ""))
            if subtype == "/Image":
                images.append({
                    "name": str(name), "pixels": [int(xobject.get("/Width", 0)), int(xobject.get("/Height", 0))],
                    "color_space": str(xobject.get("/ColorSpace", "unknown")),
                    "smask": xobject.get("/SMask") is not None,
                })
            elif subtype == "/Form":
                resources_walk(xobject.get("/Resources", {}))

    resources_walk(page.get("/Resources", {}))
    contents = page.get_contents()
    content = contents.get_data() if contents is not None else b""
    latin = content.decode("latin1", errors="replace")
    widths = [float(value) for value in re.findall(r"(?<!\S)([-+]?(?:\d+(?:\.\d*)?|\.\d+))\s+w(?!\w)", latin)]
    positive_widths = [value for value in widths if value > 0]
    transparency = bool(re.search(rb"/SMask\b|/S\s*/Transparency\b", content))
    resources_text = str(page.get("/Resources", {}))
    if "/SMask" in resources_text or any(item["smask"] for item in images):
        transparency = True
    partial_alpha = any(
        0.0 < state["fill_alpha"] < 1.0 or 0.0 < state["stroke_alpha"] < 1.0
        for state in graphics_states
    )
    first_state = re.search(r"/([^\s/]+)\s+gs(?!\w)", latin)
    background_state = next((state for state in graphics_states if state["name"] == f"/{first_state.group(1)}"), None) if first_state else None
    background_transparent = bool(background_state and background_state["fill_alpha"] == 0.0)
    transparency = transparency or partial_alpha or background_transparent
    colors = set()
    if re.search(r"(?<!\S)(?:[-+\d.]+\s+){2}[-+\d.]+\s+(?:rg|RG)(?!\w)", latin) or "/DeviceRGB" in resources_text:
        colors.add("RGB")
    if re.search(r"(?<!\S)(?:[-+\d.]+\s+){3}[-+\d.]+\s+(?:k|K)(?!\w)", latin) or "/DeviceCMYK" in resources_text:
        colors.add("CMYK")
    if re.search(r"(?<!\S)[-+\d.]+\s+(?:g|G)(?!\w)", latin) or "/DeviceGray" in resources_text:
        colors.add("Gray")
    for image in images:
        space = image["color_space"]
        if "CMYK" in space:
            colors.add("CMYK")
        elif "RGB" in space or "ICCBased" in space:
            colors.add("RGB")
        elif "Gray" in space:
            colors.add("Gray")
    path_ops = bool(re.search(r"(?<!\S)(?:m|l|c|v|y|re)(?!\w)", latin))
    text_ops = "BT" in latin and "ET" in latin
    return {
        "format": "PDF", "pages": len(reader.pages), "size_pt": [width_pt, height_pt],
        "size_in": [width_pt / 72.0, height_pt / 72.0],
        "fonts": fonts, "images": images, "transparency": transparency,
        "background_transparent": background_transparent, "background_graphics_state": background_state,
        "graphics_states": graphics_states,
        "colors": sorted(colors), "vector_paths": path_ops, "text_operators": text_ops,
        "raster_only": bool(images) and not path_ops and not text_ops,
        "positive_line_widths_pt": positive_widths,
        "stream_filters": sorted(set(re.findall(r"/Filter\s*(?:\[\s*)?/([A-Za-z0-9]+)", content.decode("latin1", errors="replace")))),
    }


def inspect_eps(path: Path) -> dict[str, Any]:
    raw = path.read_bytes()
    if not raw.startswith(b"%!PS"):
        raise ValueError("EPS header is missing")
    text = raw.decode("latin1", errors="replace")
    match = re.search(r"^%%HiResBoundingBox:\s*([-+\d.]+)\s+([-+\d.]+)\s+([-+\d.]+)\s+([-+\d.]+)", text, re.MULTILINE)
    if match:
        x0, y0, x1, y1 = [float(value) for value in match.groups()]
        width_pt, height_pt = x1 - x0, y1 - y0
    else:
        match = re.search(r"^%%BoundingBox:\s*(\d+)\s+(\d+)\s+(\d+)\s+(\d+)", text, re.MULTILINE)
        if not match:
            raise ValueError("EPS bounding box is missing")
        x0, y0, x1, y1 = [float(value) for value in match.groups()]
        width_pt, height_pt = x1 - x0, y1 - y0
    widths = [float(value) for value in re.findall(r"(?<!\S)([-+]?(?:\d+(?:\.\d*)?|\.\d+))\s+(?:w|setlinewidth)(?!\w)", text)]
    positive_widths = [value for value in widths if value > 0]
    font_names = sorted(set(
        re.findall(r"/([A-Za-z0-9+_.-]+)\s+(?:findfont|FontDirectory|definefont)", text)
        + re.findall(r"/FontName\s*/([A-Za-z0-9+_.-]+)", text)
    ))
    colors = set()
    if "setrgbcolor" in text:
        colors.add("RGB")
    if "setcmykcolor" in text:
        colors.add("CMYK")
    if "setgray" in text:
        colors.add("Gray")
    return {
        "format": "EPS", "size_pt": [width_pt, height_pt], "size_in": [width_pt / 72.0, height_pt / 72.0],
        "fonts": [{"name": name, "embedded": True} for name in font_names],
        "font_names_detected": font_names,
        "font_program_markers": bool(re.search(r"/FontType\s+\d+|/%!Font|beginbfchar|FontFile", text)),
        "images": [{"detected": True}] if re.search(r"(?:colorimage|imagemask|/ImageType\s+\d+)", text) else [],
        "colors": sorted(colors),
        "vector_paths": bool(re.search(r"(?<!\S)(?:m|l|c|re|moveto|lineto|curveto)(?!\w)", text)),
        "text_operators": "findfont" in text or "show" in text,
        "raster_only": bool(re.search(r"(?:colorimage|imagemask)", text)) and "findfont" not in text,
        "positive_line_widths_pt": positive_widths,
        "transparency": False,
        "stream_filters": [],
    }


def inspect_vector(path: Path, requirements: Requirements) -> dict[str, Any]:
    return inspect_pdf(path) if requirements.format == "pdf" else inspect_eps(path)


def render_vector(path: Path, requirements: Requirements, destination: Path, dpi: float) -> dict[str, Any]:
    executable = ghostscript()
    if executable is None:
        return {"ok": False, "message": "Ghostscript not found; rendering was not verified"}
    command = [
        executable, "-q", "-dSAFER", "-dNOPAUSE", "-dBATCH", "-dFirstPage=1", "-dLastPage=1",
        "-sDEVICE=pngalpha", f"-r{dpi:.12g}", "-dTextAlphaBits=4", "-dGraphicsAlphaBits=4",
        "-dAutoRotatePages=/None", f"-sOutputFile={destination}",
    ]
    if requirements.format == "eps":
        command.append("-dEPSCrop")
    command.append(str(path))
    result = run_command(command)
    result["ok"] = result["returncode"] == 0 and destination.is_file()
    return result


def visual_comparison(reference: Image.Image, output: Image.Image, allow_resolution_change: bool = False, compare_alpha: bool = True) -> dict[str, Any]:
    source = reference.convert("RGBA")
    actual = output.convert("RGBA")
    original_size = [int(actual.width), int(actual.height)]
    size_delta = [actual.width - source.width, actual.height - source.height]
    if actual.size != source.size:
        actual = actual.resize(source.size, Image.Resampling.LANCZOS)
    source_array = np.asarray(source, dtype=np.float32) / 255.0
    actual_array = np.asarray(actual, dtype=np.float32) / 255.0
    raw_rgba_mae = float(np.mean(np.abs(source_array - actual_array)))
    source_premultiplied = np.concatenate((source_array[:, :, :3] * source_array[:, :, 3:4], source_array[:, :, 3:4]), axis=2)
    actual_premultiplied = np.concatenate((actual_array[:, :, :3] * actual_array[:, :, 3:4], actual_array[:, :, 3:4]), axis=2)
    premultiplied_rgba_mae = float(np.mean(np.abs(source_premultiplied - actual_premultiplied)))
    white = np.ones_like(source_array[:, :, :3])
    source_rgb = source_array[:, :, :3] * source_array[:, :, 3:4] + white * (1 - source_array[:, :, 3:4])
    actual_rgb = actual_array[:, :, :3] * actual_array[:, :, 3:4] + white * (1 - actual_array[:, :, 3:4])
    composited_mae = float(np.mean(np.abs(source_rgb - actual_rgb)))
    alpha_mae = float(np.mean(np.abs(source_array[:, :, 3] - actual_array[:, :, 3])))
    dimensions_ok = allow_resolution_change or max(abs(value) for value in size_delta) <= 3
    alpha_ok = alpha_mae <= 0.08 if compare_alpha else True
    passed = premultiplied_rgba_mae <= 0.08 if compare_alpha else True
    passed = passed and alpha_ok and composited_mae <= 0.06 and dimensions_ok
    return {
        "source_pixels": [int(source.width), int(source.height)], "output_pixels": original_size,
        "pixel_size_delta": [int(value) for value in size_delta],
        "raw_rgba_mae": raw_rgba_mae, "premultiplied_rgba_mae": premultiplied_rgba_mae,
        "composited_rgb_mae": composited_mae, "alpha_mae": alpha_mae,
        "comparison_tolerance": {"premultiplied_rgba_mae": 0.08 if compare_alpha else None, "alpha_mae": 0.08 if compare_alpha else None, "composited_rgb_mae": 0.06, "max_pixel_size_delta": None if allow_resolution_change else 3},
        "alpha_comparison_performed": compare_alpha,
        "resolution_change_expected": allow_resolution_change,
        "pass": bool(passed),
    }


def normalized_font_family(value: str) -> str:
    value = re.sub(r"^[A-Z]{6}\+", "", value)
    value = re.sub(r"(?:[-_,]?(?:bold|italic|oblique|regular|mt|ps|psmt))+$", "", value, flags=re.I)
    return norm(value)


def font_matches(requested: str | None, applied: str | None, actual_fonts: list[dict[str, Any]], allow_substitution: bool) -> bool:
    if requested is None:
        return True
    if applied is None or normalized_font_family(applied) != normalized_font_family(requested):
        if not allow_substitution:
            return False
    if not actual_fonts:
        return applied is not None and (allow_substitution or normalized_font_family(applied) == normalized_font_family(requested))
    accepted = {normalized_font_family(requested)}
    if allow_substitution and applied:
        accepted.add(normalized_font_family(applied))
    names = {normalized_font_family(str(font.get("name", ""))) for font in actual_fonts}
    return any(any(candidate and (candidate in name or name in candidate) for name in names) for candidate in accepted)


def check_transparency_output(path: Path, properties: dict[str, Any], requirements: Requirements, rendered: Image.Image | None) -> bool:
    if requirements.format == "tiff":
        if requirements.transparent:
            has_transparent_pixels = rendered is not None and bool(np.any(np.asarray(rendered.convert("RGBA"))[:, :, 3] < 250))
            return requirements.color_mode == "RGBA" and properties.get("has_alpha", False) and has_transparent_pixels
        return not properties.get("has_alpha", False)
    if requirements.format == "eps":
        return not requirements.transparent
    if requirements.transparent:
        return bool(properties.get("background_transparent", False))
    if requirements.flatten:
        return not properties.get("transparency", False)
    return not bool(properties.get("background_transparent", False))


def write_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def add_check(report: dict[str, Any], name: str, required: Any, measured: Any, passed: bool, method: str | None = None) -> None:
    check = {"required": required, "measured": measured, "pass": bool(passed)}
    if method:
        check["method"] = method
    report["checks"][name] = check


def export_and_preflight(requirement_path: Path, script_path: Path, output_dir: Path) -> int:
    output_dir.mkdir(parents=True, exist_ok=True)
    preflight_path = output_dir / "preflight.json"
    result_path = output_dir / "result.json"
    report: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "all_pass": False,
        "checks": {},
        "warnings": [],
        "errors": [],
        "measurement_policy": "Properties are read from the exported file; source-only constraints are identified separately.",
    }
    artifact: Path | None = None
    caught_messages: list[str] = []
    try:
        raw_requirements = json.loads(requirement_path.read_text(encoding="utf-8"))
        requirements = Requirements(raw_requirements)
        artifact = safe_output_path(output_dir, requirements.file_name)
        report["artifact"] = artifact.name
        requested_font, applied_font, font_messages = configure_matplotlib(requirements)
        report["warnings"].extend(font_messages)
        with captured_warnings() as caught:
            figure = load_figure(script_path)
        caught_messages.extend(str(item.message) for item in caught)
        styling = style_figure(figure, requirements, applied_font)
        figure.set_dpi(requirements.dpi)
        with captured_warnings() as caught:
            layout = fit_layout_without_cropping(figure, as_float(requirements.min_font_size) if requirements.min_font_size is not MISSING else None)
            text_overlap = measure_major_text_overlap(figure)
            source_images = source_effective_image_dpi(figure)
            render_dpi = min(max(requirements.dpi, 96.0), 180.0)
            reference = save_source_reference(figure, render_dpi, requirements.transparent, requirements.background)
            postprocess = export_vector(figure, artifact, requirements) if requirements.format in {"pdf", "eps"} else None
            if requirements.format == "tiff":
                export_tiff(figure, artifact, requirements)
        caught_messages.extend(str(item.message) for item in caught)
        report["layout"] = layout
        report["styling"] = styling
        report["source_raster_images"] = source_images
        if postprocess and not postprocess.get("ok"):
            report["errors"].append({"stage": "vector_postprocess", "message": postprocess.get("stderr", postprocess.get("message", "failed"))})
        report["file"] = {
            "path": requirements.file_name,
            "bytes": artifact.stat().st_size,
            "sha256": sha256(artifact),
        }
        add_check(report, "file_exists", True, artifact.is_file() and artifact.stat().st_size > 0, artifact.is_file() and artifact.stat().st_size > 0, "Filesystem stat")
        header = artifact.read_bytes()[:8]
        format_ok = (
            (requirements.format == "tiff" and header[:4] in {b"II*\x00", b"MM\x00*"})
            or (requirements.format == "pdf" and header.startswith(b"%PDF-"))
            or (requirements.format == "eps" and header.startswith(b"%!PS"))
        )
        add_check(report, "file_format", requirements.format, {"header": header.decode("latin1", errors="replace"), "extension": artifact.suffix}, format_ok, "Magic bytes and file_name extension")
        with captured_warnings() as caught:
            properties = actual_tiff_properties(artifact) if requirements.format == "tiff" else inspect_vector(artifact, requirements)
        caught_messages.extend(str(item.message) for item in caught)
        report["measured_file_properties"] = properties
        add_check(report, "readable", True, {"format": properties["format"], "parsed": True}, True, "Pillow full decode" if requirements.format == "tiff" else "PDF object parser / EPS DSC parser")
        rendered: Image.Image | None = None
        with tempfile.TemporaryDirectory(prefix="artwork-preflight-") as temporary:
            if requirements.format == "tiff":
                with Image.open(artifact) as final_image:
                    rendered = final_image.convert("RGBA")
                render_result = {"ok": True, "message": "TIFF fully decoded by Pillow"}
            else:
                render_path = Path(temporary) / "render.png"
                render_result = render_vector(artifact, requirements, render_path, render_dpi)
                if render_result["ok"]:
                    with Image.open(render_path) as image:
                        rendered = image.convert("RGBA")
                else:
                    report["errors"].append({"stage": "render", "message": render_result.get("stderr", render_result.get("message", "failed"))})
            add_check(report, "renderable", True, render_result, bool(render_result.get("ok")), "Ghostscript render" if requirements.format != "tiff" else "Pillow pixel decode")
            if rendered is not None:
                visual = visual_comparison(
                    reference, rendered,
                    allow_resolution_change=requirements.format == "tiff",
                    compare_alpha=not (requirements.format == "pdf" and requirements.transparent),
                )
                visual_pass = bool(visual["pass"] and not layout["final"]["clipped"])
                add_check(report, "visual_integrity", {"comparison_pass": True, "artists_within_page": True}, {"comparison": visual, "layout": layout["final"]}, visual_pass, "Actual output render versus pre-export canvas at the same comparison DPI; no tight bounding-box export")
        # Every check below is explicit; missing optional requirements are not invented.
        if requirements.format != "tiff" and rendered is None:
            add_check(report, "visual_integrity", True, "Not measured: output rendering failed", False)
        add_check(report, "layout_within_page", True, layout["final"], not layout["final"]["clipped"], "Matplotlib tight artist bounds at the fixed output page size")
        add_check(report, "major_text_overlap", "No significant title, axis-label, or annotation overlap", text_overlap, not text_overlap["overlaps"], "Pairwise actual display bounding boxes after layout; tick labels and legend internals excluded")
        if requirements.width_in is not None and properties.get("size_in") and all(properties["size_in"]):
            required_mm = [requirements.width_in * 25.4, requirements.height_in * 25.4]
            measured_mm = [float(value) * 25.4 for value in properties["size_in"]]
            # A raster cannot represent fractional pixels. Permit at most one
            # output pixel of quantization while enforcing exact DPI tags.
            size_tolerance_mm = max(0.05, 25.4 / requirements.dpi + 0.005) if requirements.format == "tiff" else 0.05
            size_pass = all(abs(actual - expected) <= size_tolerance_mm for actual, expected in zip(measured_mm, required_mm))
            add_check(report, "physical_size", {"width_mm": required_mm[0], "height_mm": required_mm[1], "tolerance_mm": size_tolerance_mm}, {"width_mm": measured_mm[0], "height_mm": measured_mm[1]}, size_pass, "TIFF pixels/resolution or PDF/EPS page bounding box; raster tolerance accounts for indivisible pixels")
        if requirements.format == "tiff":
            required_pixels = None
            if requirements.width_in is not None:
                required_pixels = [int(round(requirements.width_in * requirements.dpi)), int(round(requirements.height_in * requirements.dpi))]
                properties["expected_pixels_rounded"] = required_pixels
            measured_dpi = properties["dpi"]
            dpi_pass = all(abs(value - requirements.dpi) <= 0.01 for value in measured_dpi)
            if required_pixels:
                dpi_pass = dpi_pass and all(abs(actual - expected) <= 1 for actual, expected in zip(properties["pixels"], required_pixels))
            add_check(report, "dpi", requirements.dpi, {"x_dpi": measured_dpi[0], "y_dpi": measured_dpi[1], "pixels": properties["pixels"], "expected_pixels_if_dimensions_given": required_pixels}, dpi_pass, "TIFF XResolution/YResolution, resolution unit, and actual pixel matrix")
            add_check(report, "color_mode", requirements.color_mode, properties["mode"], properties["mode"] == requirements.color_mode, "Decoded TIFF photometric sample mode")
            add_check(report, "compression", requirements.compression, {"name": properties["compression"], "tag_259": properties["compression_code"]}, properties["compression"] == requirements.compression, "TIFF tag 259")
        else:
            if requirements.dpi_required:
                no_rasters = not properties.get("images")
                source_dpi_ok = all(
                    record["x_dpi"] is not None and record["y_dpi"] is not None
                    and record["x_dpi"] >= requirements.dpi and record["y_dpi"] >= requirements.dpi
                    for record in source_images
                )
                add_check(report, "dpi", requirements.dpi, {"vector_output_dpi_intrinsic": False, "export_rasterization_dpi": requirements.dpi, "embedded_images": properties.get("images", []), "source_image_effective_dpi": source_images}, no_rasters or source_dpi_ok, "DPI is not intrinsic to vectors; for embedded rasters compare original array samples with final display size")
            if requirements.color_required:
                detected = properties.get("colors", [])
                required_color = "Gray" if requirements.color_mode == "L" else requirements.color_mode
                color_pass = required_color in detected if detected else False
                if requirements.color_mode == "RGBA":
                    color_pass = "RGB" in detected or not detected
                add_check(report, "color_space", required_color, detected, color_pass, "PDF graphics operators and XObject color spaces / EPS color operators")
            if requirements.compression_required:
                filters = properties.get("stream_filters", [])
                expected = "flate" if requirements.compression == "deflate" else requirements.compression
                compression_pass = expected in filters if expected != "none" else not filters
                add_check(report, "stream_compression", expected, filters, compression_pass, "Filters parsed from the actual PDF/EPS streams")
            add_check(report, "vector_preserved", requirements.preserve_vector, {"paths": properties.get("vector_paths"), "text_operators": properties.get("text_operators"), "raster_only": properties.get("raster_only")}, (properties.get("vector_paths", False) or properties.get("text_operators", False)) and not properties.get("raster_only", False) if requirements.preserve_vector else True, "Actual PDF content stream / EPS operators; full-page raster substitution is not vector preservation")
            actual_fonts = properties.get("fonts", [])
            if requirements.embed_fonts:
                embedded_pass = bool(actual_fonts) and all(font.get("embedded", False) for font in actual_fonts)
                if requirements.format == "eps" and actual_fonts:
                    embedded_pass = bool(properties.get("font_program_markers", False)) and all(font.get("embedded", False) for font in actual_fonts)
                add_check(report, "font_embedding", True, actual_fonts, embedded_pass, "PDF font descriptor FontFile entries / EPS embedded font-program markers")
        if requirements.font_family is not MISSING:
            actual_fonts = properties.get("fonts", [])
            family_pass = font_matches(requested_font, applied_font, actual_fonts, requirements.allow_font_substitution)
            if requirements.format in {"pdf", "eps"} and properties.get("text_operators") and not actual_fonts:
                family_pass = False
            add_check(report, "font_family", requested_font, {"applied": applied_font, "actual_file_fonts": actual_fonts, "substitution_allowed": requirements.allow_font_substitution}, family_pass, "Matplotlib resolved font plus font programs found in the actual vector file; TIFF additionally requires render comparison")
        actual_text_sizes = sorted(set(float(text.get_fontsize()) for text in figure.findobj(match=matplotlib.text.Text) if text.get_visible()))
        if requirements.font_size is not MISSING:
            expected_size = as_float(requirements.font_size)
            add_check(report, "font_size_pt", expected_size, actual_text_sizes, bool(actual_text_sizes) and all(abs(size - expected_size) < 1e-6 for size in actual_text_sizes), "Visible Matplotlib text properties after final layout and before the verified file export")
        if requirements.min_font_size is not MISSING:
            minimum_size = as_float(requirements.min_font_size)
            add_check(report, "min_font_size_pt", minimum_size, {"sizes_pt": actual_text_sizes, "minimum_pt": min(actual_text_sizes) if actual_text_sizes else None}, bool(actual_text_sizes) and min(actual_text_sizes) + 1e-6 >= minimum_size, "Visible Matplotlib text properties after final layout and before the verified file export")
        glyph_pattern = re.compile(r"missing from font|glyph\s+\d+\s+missing|font family .*not found|missing glyph", re.I)
        glyph_warnings = sorted(set(message for message in caught_messages if glyph_pattern.search(message)))
        add_check(report, "glyph_coverage", "No missing-glyph or unresolved-font warning", {"warnings": glyph_warnings}, not glyph_warnings, "Capture warnings from actual canvas draw, file export, and file reopen")
        if requirements.min_line_width is not None:
            if requirements.format in {"pdf", "eps"}:
                actual_widths = properties.get("positive_line_widths_pt", [])
                measured_minimum = min(actual_widths) if actual_widths else None
                line_pass = measured_minimum is not None and measured_minimum + 1e-6 >= requirements.min_line_width
                add_check(report, "min_line_width_pt", requirements.min_line_width, measured_minimum, line_pass, "Positive stroke-width operators parsed from actual vector content")
            else:
                source_widths = [float(line.get_linewidth()) for line in figure.findobj(match=Line2D) if line.get_visible() and line.get_linewidth() > 0]
                measured_minimum = min(source_widths) if source_widths else None
                line_pass = measured_minimum is not None and measured_minimum + 1e-6 >= requirements.min_line_width
                add_check(report, "min_line_width_pt", requirements.min_line_width, {"source_stroke_minimum_pt": measured_minimum, "rendered_file_compared": rendered is not None}, line_pass, "Source stroke settings verified in the actual raster by file comparison; raster files have no stroke-width metadata")
        transparency_pass = check_transparency_output(artifact, properties, requirements, rendered)
        add_check(report, "transparency", {"transparent_background": requirements.transparent, "flatten_transparency": requirements.flatten}, {"file_has_alpha_or_transparency": properties.get("has_alpha", properties.get("transparency")), "rendered_alpha_range": [int(np.asarray(rendered)[:, :, 3].min()), int(np.asarray(rendered)[:, :, 3].max())] if rendered is not None else None}, transparency_pass, "Actual TIFF alpha, PDF transparency resources and rendered alpha; EPS transparency is not supported")
        if requirements.max_bytes is not None:
            add_check(report, "max_file_size_bytes", requirements.max_bytes, artifact.stat().st_size, artifact.stat().st_size <= requirements.max_bytes, "Actual filesystem byte count")
        if requirements.min_source_dpi is not None:
            source_pass = bool(source_images) and all(
                record["x_dpi"] is not None and record["y_dpi"] is not None
                and min(record["x_dpi"], record["y_dpi"]) >= requirements.min_source_dpi
                for record in source_images
            )
            add_check(report, "min_source_image_dpi", requirements.min_source_dpi, source_images, source_pass, "Original array sample count divided by final displayed dimensions; does not claim recovered detail")
        font_warnings = [message for message in caught_messages if "findfont" in message.lower()]
        report["warnings"].extend(sorted(set(caught_messages)))
        if postprocess and not postprocess.get("ok"):
            add_check(report, "requested_postprocess_succeeded", True, postprocess, False, "Ghostscript actual return code and generated file")
        if font_warnings and not glyph_warnings:
            # Other unresolved-family warnings must remain visible; font_family
            # reports the requirement failure where one was explicitly requested.
            report["warnings"].extend(font_warnings)
        report["all_pass"] = all(check["pass"] for check in report["checks"].values())
        status = "success" if report["all_pass"] else "failed"
        write_json(preflight_path, report)
        result = {
            "status": status,
            "all_pass": report["all_pass"],
            "artifacts": [requirements.file_name, "preflight.json"],
            "preflight": "preflight.json",
            "checks_total": len(report["checks"]),
            "checks_failed": [name for name, check in report["checks"].items() if not check["pass"]],
        }
        write_json(result_path, result)
        print(json.dumps(result, ensure_ascii=False))
        return 0 if report["all_pass"] else 2
    except Exception as error:
        message = f"{type(error).__name__}: {error}"
        report["errors"].append({"stage": "export_or_preflight", "message": message, "traceback": traceback.format_exc()})
        if artifact is not None and artifact.is_file():
            report["file"] = {"path": artifact.name, "bytes": artifact.stat().st_size, "sha256": sha256(artifact)}
        add_check(report, "execution_completed", True, {"error": message}, False)
        report["all_pass"] = False
        write_json(preflight_path, report)
        result = {
            "status": "failed", "all_pass": False,
            "artifacts": ([artifact.name] if artifact is not None and artifact.is_file() else []) + ["preflight.json"],
            "preflight": "preflight.json", "error": message,
        }
        write_json(result_path, result)
        print(json.dumps(result, ensure_ascii=False), file=sys.stderr)
        return 2


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("requirements", type=Path, help="JSON export requirements")
    parser.add_argument("figure_script", type=Path, help="Python file defining make_figure()")
    parser.add_argument("output_dir", type=Path, help="Directory for artwork, preflight.json, and result.json")
    arguments = parser.parse_args()
    if not arguments.requirements.is_file():
        parser.error(f"requirements file not found: {arguments.requirements}")
    if not arguments.figure_script.is_file():
        parser.error(f"figure script not found: {arguments.figure_script}")
    return export_and_preflight(arguments.requirements, arguments.figure_script, arguments.output_dir)


if __name__ == "__main__":
    raise SystemExit(main())
