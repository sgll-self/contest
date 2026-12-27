#!/usr/bin/env python3
"""Export a matplotlib Figure to TIFF/PDF/EPS and measure the real output file.

Usage: python export_artwork.py <requirements.json> <figure_script.py> <output_dir>
The figure script must define make_figure() and return a matplotlib Figure.
"""
from __future__ import annotations

import importlib.util
import json
import math
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, Iterable, Tuple

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import colors as mcolors
from matplotlib import transforms as mtransforms
from matplotlib.image import _ImageBase
from matplotlib.patches import PathPatch
from matplotlib.text import Text
from matplotlib.textpath import TextPath
import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
for import_dir in (HERE, HERE / "scripts"):
    if import_dir.is_dir() and str(import_dir) not in sys.path:
        sys.path.insert(0, str(import_dir))
try:
    from common_case import init_result, mirror_contract_outputs, read_json, source_records, write_json
except ImportError:  # direct standalone invocation outside the Skill layout
    def read_json(path: Path) -> Any:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    def write_json(path: Path, data: Any) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    def init_result(case: Dict[str, Any]) -> Dict[str, Any]:
        return {"case_id": case.get("case_id", case.get("id", "standalone_export")), "status": "partial", "sources": [], "uncertainty": [], "change_log": [], "artifacts": {}}
    def mirror_contract_outputs(result: Dict[str, Any], case: Dict[str, Any], out_dir: Path, artifacts: Dict[str, Path]) -> None:
        contract = case.get("output_contract", {})
        if isinstance(contract, dict):
            for key, target in contract.items():
                if isinstance(target, str) and (out_dir / target).is_file():
                    result[key] = target
    def source_records(paths: Any, input_dir: Any = None) -> list:
        return [{"path": str(p)} for p in paths]


def walk(obj: Any) -> Iterable[Tuple[str, Any]]:
    if isinstance(obj, dict):
        for key, value in obj.items():
            yield str(key), value
            yield from walk(value)
    elif isinstance(obj, list):
        for value in obj:
            yield from walk(value)


def setting(req: Dict[str, Any], names: Tuple[str, ...], default: Any = None) -> Any:
    normalized = {re.sub(r"[^a-z0-9]", "", n.lower()): n for n in names}
    for key, value in walk(req):
        if re.sub(r"[^a-z0-9]", "", key.lower()) in normalized and not isinstance(value, (dict, list)):
            return value
    for key, value in walk(req):
        if re.sub(r"[^a-z0-9]", "", key.lower()) in normalized and isinstance(value, list):
            return value
    return default


def number(value: Any, default: float | None = None) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def dimensions_mm(req: Dict[str, Any], fig: Any) -> Tuple[float, float]:
    """Resolve exact width and height while retaining source aspect when possible."""
    size = setting(req, ("size_mm", "dimensions_mm", "physical_size_mm"))
    current = fig.get_size_inches()
    source_w_mm, source_h_mm = float(current[0]) * 25.4, float(current[1]) * 25.4
    if source_w_mm <= 0 or source_h_mm <= 0:
        raise ValueError("Figure has non-positive physical dimensions")
    if isinstance(size, list) and len(size) >= 2:
        width_mm, height_mm = float(size[0]), float(size[1])
    else:
        physical = req.get("physical_size") or req.get("page_size") or {}
        merged = dict(req)
        if isinstance(physical, dict):
            merged.update(physical)
        width_mm = number(setting(merged, ("width_mm", "figure_width_mm", "page_width_mm")), source_w_mm)
        height_mm = number(setting(merged, ("height_mm", "figure_height_mm", "page_height_mm")))
        width_in = number(setting(merged, ("width_in", "width_inches", "figure_width_in")))
        height_in = number(setting(merged, ("height_in", "height_inches", "figure_height_in")))
        if width_in is not None:
            width_mm = width_in * 25.4
        if height_in is not None:
            height_mm = height_in * 25.4
        max_height = number(setting(merged, ("max_height_mm", "height_max_mm", "maximum_height_mm")))
        if height_mm is None:
            height_mm = width_mm * source_h_mm / source_w_mm
        if max_height is not None:
            height_mm = min(height_mm, max_height)
    if width_mm is None or height_mm is None or width_mm <= 0 or height_mm <= 0:
        raise ValueError("Resolved export dimensions must be positive")
    return float(width_mm), float(height_mm)


def load_figure(script: Path, req: Dict[str, Any]) -> Any:
    family = setting(req, ("font_family", "required_font", "font"), None)
    matplotlib.rcParams.update({
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "svg.fonttype": "none",
        "axes.unicode_minus": True,
    })
    if isinstance(family, str) and family.strip():
        matplotlib.rcParams["font.family"] = family.strip()
    spec = importlib.util.spec_from_file_location("contest_figure_input", script)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load figure script: {script}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if not hasattr(module, "make_figure"):
        raise AttributeError("Input script does not define make_figure()")
    fig = module.make_figure()
    if not isinstance(fig, matplotlib.figure.Figure):
        raise TypeError("make_figure() did not return matplotlib.figure.Figure")
    # The input script may change rcParams; the export contract takes precedence.
    matplotlib.rcParams["pdf.fonttype"] = 42
    matplotlib.rcParams["ps.fonttype"] = 42
    matplotlib.rcParams["axes.unicode_minus"] = True
    return fig


def enforce_line_width(fig: Any, minimum: float | None) -> list[float]:
    """Apply the minimum to every stroked Matplotlib artist, including ticks and patches."""
    measured: list[float] = []
    if minimum is None:
        return measured
    for ax in fig.axes:
        # Tick mark Line2D objects are not all reached by fig.findobj().
        ax.tick_params(axis="both", which="both", width=minimum)
    for artist in fig.findobj():
        try:
            widths = artist.get_linewidth()
            width = float(widths[0] if isinstance(widths, (list, tuple, np.ndarray)) else widths)
            if 0 < width < minimum:
                artist.set_linewidth(minimum)
                width = minimum
            if width > 0:
                measured.append(width)
        except (AttributeError, TypeError, ValueError):
            continue
    return measured


def _white_composited_colors(value: Any, inherited_alpha: float | None) -> Tuple[Any, int]:
    """Composite translucent RGB(A) colors over white without darkening them."""
    if value is None or isinstance(value, str) and value.lower() in {"none", "transparent"}:
        return value, 0
    try:
        rgba = mcolors.to_rgba_array(value)
    except (ValueError, TypeError):
        return value, 0
    changed = 0
    output = []
    alpha_multiplier = 1.0 if inherited_alpha is None else float(inherited_alpha)
    for color in rgba:
        alpha = float(np.clip(color[3] * alpha_multiplier, 0.0, 1.0))
        if alpha <= 0:
            output.append((1.0, 1.0, 1.0, 1.0))
            changed += 1
        elif alpha >= 1.0 - 1e-12:
            output.append((float(color[0]), float(color[1]), float(color[2]), 1.0))
            if color[3] < 1.0 or inherited_alpha is not None:
                changed += 1
        else:
            rgb = alpha * np.asarray(color[:3], dtype=float) + (1.0 - alpha)
            output.append((float(rgb[0]), float(rgb[1]), float(rgb[2]), 1.0))
            changed += 1
    if isinstance(value, np.ndarray) and value.ndim == 2:
        return np.asarray(output), changed
    if isinstance(value, list) and value and isinstance(value[0], (list, tuple, np.ndarray)):
        return np.asarray(output), changed
    return output[0], changed


def _flatten_axes_image(artist: Any) -> bool:
    """Composite RGBA/colormapped image data over white without rasterizing the figure."""
    array = artist.get_array()
    alpha = artist.get_alpha()
    if array is None:
        return False
    raw = np.ma.asarray(array)
    has_rgba = raw.ndim == 3 and raw.shape[-1] == 4
    if alpha is None and not has_rgba:
        return False
    if raw.ndim == 2:
        rgba = np.ma.asarray(artist.cmap(artist.norm(raw))).filled(1.0)
    elif raw.ndim == 3 and raw.shape[-1] in {3, 4}:
        scale = float(np.iinfo(raw.dtype).max) if np.issubdtype(raw.dtype, np.integer) else 1.0
        values = raw.filled(scale).astype(float) / scale
        rgba = np.ones((*raw.shape[:2], 4), dtype=float)
        rgba[..., :3] = values[..., :3]
        if raw.shape[-1] == 4:
            rgba[..., 3] = values[..., 3]
    else:
        raise ValueError(f"Unsupported image array shape {raw.shape}")
    if alpha is not None:
        rgba[..., 3] *= np.asarray(alpha, dtype=float)
    opacity = np.clip(rgba[..., 3], 0.0, 1.0)[..., None]
    composited = opacity * np.clip(rgba[..., :3], 0.0, 1.0) + (1.0 - opacity)
    artist.set_data(composited)
    artist.set_alpha(None)
    return True


def flatten_transparency(fig: Any) -> Dict[str, int]:
    """Remove scalar, color and image alpha with white-background compositing."""
    changes = 0
    composited_images = 0
    disabled_rasterization = 0
    unsupported_images = 0
    accessors = (
        ("get_color", "set_color"), ("get_facecolor", "set_facecolor"),
        ("get_edgecolor", "set_edgecolor"), ("get_markerfacecolor", "set_markerfacecolor"),
        ("get_markeredgecolor", "set_markeredgecolor"),
    )
    for artist in fig.findobj():
        if hasattr(artist, "get_rasterized") and artist.get_rasterized():
            artist.set_rasterized(False)
            disabled_rasterization += 1
        if isinstance(artist, _ImageBase):
            try:
                if _flatten_axes_image(artist):
                    composited_images += 1
            except (AttributeError, TypeError, ValueError):
                unsupported_images += 1
            continue
        alpha = artist.get_alpha() if hasattr(artist, "get_alpha") else None
        scalar_alpha = float(alpha) if isinstance(alpha, (int, float, np.floating)) else None
        for getter_name, setter_name in accessors:
            try:
                getter, setter = getattr(artist, getter_name), getattr(artist, setter_name)
                converted, count = _white_composited_colors(getter(), scalar_alpha)
                if count:
                    setter(converted)
                    changes += count
            except (AttributeError, TypeError, ValueError):
                continue
        if scalar_alpha is not None and hasattr(artist, "set_alpha"):
            try:
                artist.set_alpha(None)
            except (TypeError, ValueError):
                pass
    return {"composited_color_fields": changes, "composited_images": composited_images, "vector_rasterization_disabled": disabled_rasterization, "unsupported_alpha_images": unsupported_images}


def outline_text_to_paths(fig: Any) -> Dict[str, Any]:
    """Replace visible text with display-positioned vector outlines, no fonts."""
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    converted = 0
    failures: list[str] = []
    excluded_ticks: set[Any] = set()
    for ax in fig.axes:
        for axis, limits in ((ax.xaxis, ax.get_xlim()), (ax.yaxis, ax.get_ylim())):
            lower, upper = min(limits), max(limits)
            for tick in list(axis.majorTicks) + list(axis.minorTicks):
                location = tick.get_loc()
                if location < lower or location > upper:
                    excluded_ticks.update((tick.label1, tick.label2))
    for text in list(fig.findobj(Text)):
        if text in excluded_ticks or not text.get_visible() or not str(text.get_text()):
            continue
        try:
            bbox = text.get_window_extent(renderer=renderer)
            if bbox.width <= 0 or bbox.height <= 0:
                continue
            _, line_layout, _ = text._get_layout(renderer)
            position_x, position_y = text.get_transform().transform(text.get_unitless_position())
            new_patches = []
            for line, _, (offset_x, offset_y) in line_layout:
                clean_line, _ = text._preprocess_math(line)
                if not clean_line:
                    continue
                path = TextPath((0, 0), clean_line, size=text.get_fontsize(), prop=text.get_fontproperties(), usetex=text.get_usetex())
                display_transform = mtransforms.Affine2D().scale(fig.dpi / 72.0).rotate_deg(float(text.get_rotation())).translate(position_x + offset_x, position_y + offset_y)
                path = display_transform.transform_path(path)
                # Backend-neutral mapping: custom figure artists must use normalized
                # Figure coordinates, not Agg pixel coordinates interpreted as PDF points.
                path = fig.transFigure.inverted().transform_path(path)
                patch = PathPatch(path, facecolor=text.get_color(), edgecolor="none", transform=fig.transFigure, clip_on=False, zorder=text.get_zorder())
                patch.set_path_effects(text.get_path_effects())
                new_patches.append(patch)
            for patch in new_patches:
                fig.add_artist(patch)
            text.set_visible(False)
            converted += 1
        except Exception as exc:
            failures.append(f"{type(exc).__name__}: {exc}")
    return {"text_objects_outlined": converted, "outline_failures": failures}


def border_ratio(image: Image.Image) -> float:
    rgb = np.asarray(image.convert("RGB"), dtype=np.int16)
    if rgb.size == 0:
        return 1.0
    nonwhite = np.any(rgb < 245, axis=2)
    border = np.concatenate((nonwhite[0, :], nonwhite[-1, :], nonwhite[:, 0], nonwhite[:, -1]))
    return float(np.mean(border))


def _overlap_size(first: Any, second: Any) -> Tuple[float, float]:
    return (
        max(0.0, min(first.x1, second.x1) - max(first.x0, second.x0)),
        max(0.0, min(first.y1, second.y1) - max(first.y0, second.y0)),
    )


def _axis_decorator_texts(ax: Any) -> Iterable[Any]:
    for text in (ax.title, ax._left_title, ax._right_title, ax.xaxis.label, ax.yaxis.label):
        if text.get_visible() and str(text.get_text()):
            yield text
    for axis, limits in ((ax.xaxis, ax.get_xlim()), (ax.yaxis, ax.get_ylim())):
        lower, upper = min(limits), max(limits)
        for tick in list(axis.majorTicks) + list(axis.minorTicks):
            if not lower <= tick.get_loc() <= upper:
                continue
            for text in (tick.label1, tick.label2):
                if text.get_visible() and str(text.get_text()):
                    yield text


def avoid_figure_text_collisions(fig: Any, max_adjustments: int = 8) -> Dict[str, Any]:
    """Reserve space for Figure-level footnotes/titles only when bboxes collide."""
    adjustments: list[Dict[str, Any]] = []
    remaining: list[Dict[str, Any]] = []
    for _ in range(max_adjustments + 1):
        fig.canvas.draw()
        renderer = fig.canvas.get_renderer()
        collisions = []
        for figure_text in fig.texts:
            if not figure_text.get_visible() or not str(figure_text.get_text()):
                continue
            figure_box = figure_text.get_window_extent(renderer=renderer)
            for ax in fig.axes:
                for axis_text in _axis_decorator_texts(ax):
                    axis_box = axis_text.get_window_extent(renderer=renderer)
                    width, height = _overlap_size(figure_box, axis_box)
                    if width > 1.0 and height > 1.0:
                        collisions.append((width * height, figure_text, axis_text, figure_box, axis_box, width, height))
        if not collisions:
            remaining = []
            break
        _, figure_text, axis_text, figure_box, axis_box, width, height = max(collisions, key=lambda item: item[0])
        remaining = [{"figure_text": str(figure_text.get_text()), "axis_text": str(axis_text.get_text()), "overlap_px": [width, height]}]
        if len(adjustments) >= max_adjustments:
            break
        params = fig.subplotpars
        vertical_gap = (height + 0.04 * fig.dpi) / fig.bbox.height
        horizontal_gap = (width + 0.04 * fig.dpi) / fig.bbox.width
        kwargs: Dict[str, float] = {}
        if figure_box.y0 + figure_box.y1 <= axis_box.y0 + axis_box.y1:
            kwargs["bottom"] = min(params.top - 0.25, params.bottom + vertical_gap)
        elif figure_box.y0 + figure_box.y1 >= axis_box.y0 + axis_box.y1:
            kwargs["top"] = max(params.bottom + 0.25, params.top - vertical_gap)
        elif figure_box.x0 + figure_box.x1 <= axis_box.x0 + axis_box.x1:
            kwargs["left"] = min(params.right - 0.25, params.left + horizontal_gap)
        else:
            kwargs["right"] = max(params.left + 0.25, params.right - horizontal_gap)
        key = next(iter(kwargs))
        if kwargs[key] <= 0 or kwargs[key] >= 1 or abs(kwargs[key] - getattr(params, key)) < 1e-6:
            break
        if fig.get_layout_engine() is not None:
            fig.set_layout_engine("none")
        fig.subplots_adjust(**kwargs)
        adjustments.append({"parameter": key, "value": kwargs[key], "figure_text": str(figure_text.get_text()), "axis_text": str(axis_text.get_text())})
    return {"adjustments": adjustments, "remaining_collisions": remaining}


def export_tiff(fig: Any, target: Path, req: Dict[str, Any], dpi: int, mode: str, compression: str, work: Path) -> Dict[str, Any]:
    png = work / "native_render.png"
    fig.savefig(png, format="png", dpi=dpi, facecolor=fig.get_facecolor(), edgecolor="none", transparent=False)
    with Image.open(png) as source:
        source.load()
        if source.mode in {"RGBA", "LA"}:
            rgba = source.convert("RGBA")
            background = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
            background.alpha_composite(rgba)
            source = background.convert("RGB")
        converted = source.convert(mode) if source.mode != mode else source.copy()
        save_kwargs: Dict[str, Any] = {"dpi": (dpi, dpi)}
        if compression.lower() not in {"none", "raw", "uncompressed"}:
            save_kwargs["compression"] = compression
        converted.save(target, format="TIFF", **save_kwargs)
        preview_image = converted if converted.mode in {"RGB", "L"} else converted.convert("RGB")
        preview_image.save(work / "preview.png", format="PNG")
    return {"native_raster_pixels": list(Image.open(png).size), "rasterization_dpi": dpi}


def audit_native_image_resolution(fig: Any, required_dpi: int) -> list[Dict[str, Any]]:
    """Measure native image detail separately from renderer-resampled PDF pixels."""
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    records: list[Dict[str, Any]] = []
    for image in fig.findobj(_ImageBase):
        array = image.get_array()
        if array is None:
            continue
        shape = np.asarray(array).shape
        if len(shape) < 2:
            continue
        pixel_height, pixel_width = int(shape[0]), int(shape[1])
        bbox = image.get_window_extent(renderer=renderer)
        if bbox.width <= 0 or bbox.height <= 0:
            continue
        native_x = float(pixel_width * fig.dpi / bbox.width)
        native_y = float(pixel_height * fig.dpi / bbox.height)
        preserve = bool(min(native_x, native_y) < required_dpi - 0.5)
        records.append({
            "artist": image.__class__.__name__, "source_pixels": [pixel_width, pixel_height],
            "native_effective_dpi": [native_x, native_y], "native_source_below_requested_dpi": preserve,
        })
    return records


def export_vector(fig: Any, target: Path, fmt: str, transparency_allowed: bool, outline: bool, dpi: int) -> Dict[str, Any]:
    # Do not use bbox_inches='tight': that changes the requested physical size.
    details: Dict[str, Any] = {}
    if not transparency_allowed:
        details["transparency_flattening"] = flatten_transparency(fig)
    if outline:
        details["font_outlining"] = outline_text_to_paths(fig)
    fig.canvas.draw()
    # A small real oversampling margin avoids sub-threshold effective DPI from
    # integer pixel rounding at PDF placement boundaries.
    raster_dpi = max(dpi + 1, int(math.ceil(dpi * 1.001)))
    details["rasterization_dpi"] = raster_dpi
    fig.savefig(target, format=fmt, dpi=raster_dpi, facecolor=fig.get_facecolor(), edgecolor="none", transparent=False)
    return details


def inspect_raster(path: Path) -> Dict[str, Any]:
    with Image.open(path) as im:
        im.load()
        dpi = im.info.get("dpi", (None, None))
        dpi_x = number(dpi[0] if isinstance(dpi, (tuple, list)) and dpi else dpi)
        width_mm = im.width * 25.4 / dpi_x if dpi_x else None
        height_mm = im.height * 25.4 / dpi_x if dpi_x else None
        return {
            "readable": True, "format": im.format, "pixels": [im.width, im.height], "dpi": [dpi_x, number(dpi[1]) if isinstance(dpi, (tuple, list)) and len(dpi) > 1 else dpi_x],
            "mode": im.mode, "compression": im.info.get("compression", "raw"), "size_mm": [width_mm, height_mm],
            "border_content_ratio": border_ratio(im), "info": {k: str(v) for k, v in im.info.items() if k not in {"icc_profile", "exif"}},
        }


def inspect_pdf(path: Path, preview: Path) -> Dict[str, Any]:
    import pymupdf
    doc = pymupdf.open(path)
    if doc.page_count != 1:
        raise ValueError(f"PDF must contain exactly one page, found {doc.page_count}")
    page = doc[0]
    rect = page.rect
    fonts = []
    for item in page.get_fonts(full=True):
        xref = int(item[0])
        try:
            extracted = doc.extract_font(xref)
            embedded = bool(extracted and extracted[3])
        except Exception:
            embedded = False
        fonts.append({"name": item[3], "type": item[2], "embedded": embedded, "xref": xref})
    drawings = page.get_drawings()
    line_widths = [float(d["width"]) for d in drawings if number(d.get("width"), 0) and float(d["width"]) > 0]
    image_records = []
    all_image_dpi = []
    transparency_details = []
    for item in page.get_images(full=True):
        xref, smask, pixel_width, pixel_height = int(item[0]), int(item[1]), int(item[2]), int(item[3])
        if smask:
            transparency_details.append(f"image xref {xref} has SMask xref {smask}")
        rectangles = page.get_image_rects(xref)
        dpi_values = []
        for image_rect in rectangles:
            if image_rect.width > 0 and image_rect.height > 0:
                dpi_x = pixel_width * 72.0 / image_rect.width
                dpi_y = pixel_height * 72.0 / image_rect.height
                dpi_values.extend([dpi_x, dpi_y])
        all_image_dpi.extend(dpi_values)
        image_records.append({"xref": xref, "pixels": [pixel_width, pixel_height], "placements": len(rectangles), "effective_dpi": [round(v, 4) for v in dpi_values]})
    try:
        resources = doc.xref_get_key(page.xref, "Resources")[1]
        for reference in re.finditer(r"/([A-Za-z0-9_.-]+)\s+(\d+)\s+0\s+R", resources or ""):
            name, xref_text = reference.group(1), reference.group(2)
            resource_object = doc.xref_object(int(xref_text), compressed=True)
            for key in ("ca", "CA"):
                alpha_match = re.search(rf"/{key}\s+([0-9]+(?:\.[0-9]+)?)", resource_object)
                if alpha_match and float(alpha_match.group(1)) < 1.0:
                    transparency_details.append(f"resource {name} /{key}={alpha_match.group(1)}")
            smask_match = re.search(r"/SMask\s+(/[^\s/]+|\d+\s+0\s+R|<<)", resource_object)
            if smask_match and smask_match.group(1) != "/None":
                transparency_details.append(f"resource {name} has soft mask")
        group_type = doc.xref_get_key(page.xref, "Group/S")
        if len(group_type) == 2 and "Transparency" in group_type[1]:
            transparency_details.append("page transparency group")
    except Exception as exc:
        transparency_details.append(f"transparency inspection incomplete: {type(exc).__name__}: {exc}")
    pix = page.get_pixmap(matrix=pymupdf.Matrix(1.5, 1.5), alpha=False)
    pix.save(preview)
    with Image.open(preview) as im:
        ratio = border_ratio(im)
    data = {
        "readable": True, "format": "PDF", "pages": doc.page_count,
        "size_mm": [rect.width * 25.4 / 72.0, rect.height * 25.4 / 72.0],
        "fonts": fonts, "vector_path_count": len(drawings), "image_count": len(image_records),
        "images": image_records, "minimum_image_dpi": min(all_image_dpi) if all_image_dpi else None,
        "minimum_line_width_pt": min(line_widths) if line_widths else None,
        "line_widths_pt": line_widths, "text_characters": len(page.get_text("text").strip()),
        "transparency_details": transparency_details, "has_transparency": bool(transparency_details),
        "border_content_ratio": ratio,
    }
    doc.close()
    return data


def inspect_eps(path: Path, preview: Path) -> Dict[str, Any]:
    raw = path.read_bytes()
    text = raw.decode("latin-1", errors="replace")
    if not text.startswith("%!PS"):
        raise ValueError("EPS lacks %!PS header")
    match = re.search(r"^%%HiResBoundingBox:\s*([\d.\-]+)\s+([\d.\-]+)\s+([\d.\-]+)\s+([\d.\-]+)", text, re.M)
    if not match:
        match = re.search(r"^%%BoundingBox:\s*([\d.\-]+)\s+([\d.\-]+)\s+([\d.\-]+)\s+([\d.\-]+)", text, re.M)
    size_mm = None
    if match:
        x0, y0, x1, y1 = [float(v) for v in match.groups()]
        size_mm = [(x1 - x0) * 25.4 / 72.0, (y1 - y0) * 25.4 / 72.0]
    fonts_declared = sorted(set(re.findall(r"^%%DocumentFonts:\s*(.+)$", text, re.M)))
    embedded_fonts = re.findall(r"^%%BeginFont:\s*(.+)$", text, re.M)
    if "/FontType 42 def" in text and "/sfnts[" in text:
        embedded_fonts += re.findall(r"/FontName\s*/([^\s/]+)\s+def", text)
    embedded_fonts = sorted(set(embedded_fonts))
    line_widths = [float(v) for v in re.findall(r"(?<![\w.])([0-9]+(?:\.[0-9]+)?)\s+setlinewidth\b", text) if float(v) > 0]
    text_operators = re.findall(r"\b(?:show|ashow|widthshow|awidthshow|kshow)\b", text)
    transparency_details = re.findall(r"^.*(?:setopacityalpha|setconstantalpha|\/SMask\b|\/ca\s|\/CA\s).*$", text, re.M)
    data: Dict[str, Any] = {
        "readable": bool(match), "format": "EPS", "pages": 1 if match else None, "size_mm": size_mm,
        "fonts_declared": fonts_declared, "fonts_embedded": embedded_fonts, "has_type3_fonts": bool(re.search(r"/FontType\s+3\b", text)),
        "vector_path_count": len(re.findall(r"\b(?:moveto|lineto|curveto|m|l|c)\b", text)),
        "image_count": len(re.findall(r"\b(?:colorimage|image)\b", text)),
        "minimum_line_width_pt": min(line_widths) if line_widths else None, "line_widths_pt": line_widths,
        "text_operator_count": len(text_operators), "transparency_details": transparency_details,
        "has_transparency": bool(transparency_details), "preview_rendered": False,
    }
    try:
        import pymupdf
        doc = pymupdf.open(path)
        pix = doc[0].get_pixmap(matrix=pymupdf.Matrix(1.5, 1.5), alpha=False)
        pix.save(preview)
        with Image.open(preview) as im:
            data["border_content_ratio"] = border_ratio(im)
        data["preview_rendered"] = True
        doc.close()
    except Exception as exc:
        data["preview_limitation"] = f"No EPS renderer available: {type(exc).__name__}"
    return data


def close_enough(actual: Any, required: Any, tolerance: float = 0.02) -> bool:
    if isinstance(required, (list, tuple)) and isinstance(actual, (list, tuple)):
        return len(actual) >= len(required) and all(close_enough(a, r, tolerance) for a, r in zip(actual, required))
    a, r = number(actual), number(required)
    if a is None or r is None:
        return str(actual).strip().lower() == str(required).strip().lower()
    return math.isclose(a, r, rel_tol=tolerance, abs_tol=0.05)


def run(requirements_path: Path, figure_script: Path, out_dir: Path) -> int:
    req = read_json(requirements_path)
    out_dir.mkdir(parents=True, exist_ok=True)
    fmt = str(setting(req, ("format", "file_format", "output_format"), Path(str(req.get("file_name", "artwork.pdf"))).suffix.lstrip("."))).lower()
    fmt = "tif" if fmt == "tiff" else fmt
    if fmt not in {"tif", "pdf", "eps"}:
        raise ValueError(f"Unsupported export format: {fmt}")
    default_name = "artwork.tiff" if fmt == "tif" else "artwork." + fmt
    file_name = str(req.get("file_name") or setting(req, ("file_name", "filename", "output_file"), default_name))
    relative = Path(file_name)
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError("file_name must be a safe relative path")
    target = out_dir / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    dpi = int(number(setting(req, ("dpi", "resolution_dpi", "resolution"), 300), 300))
    if not 1 <= dpi <= 2400:
        raise ValueError(f"Unsupported resolution: {dpi}")
    mode_raw = str(setting(req, ("color_mode", "colour_mode", "mode"), "RGB") or "RGB").upper()
    mode = {"GRAY": "L", "GREYSCALE": "L", "GRAYSCALE": "L", "L": "L"}.get(mode_raw, mode_raw)
    if mode not in {"RGB", "CMYK", "L"}:
        raise ValueError(f"Unsupported TIFF color mode: {mode}")
    compression_raw = setting(req, ("compression", "tiff_compression"), None)
    compression = "raw" if compression_raw is None else str(compression_raw)
    compression = {"lzw": "tiff_lzw", "adobe_deflate": "tiff_adobe_deflate", "deflate": "tiff_adobe_deflate", "none": "raw", "raw": "raw"}.get(compression.lower(), compression)
    min_line = number(setting(req, ("min_line_width_pt", "minimum_line_width_pt", "line_width_min_pt")))
    transparency_raw = setting(req, ("transparency_allowed", "allow_transparency"), False)
    transparency_allowed = transparency_raw is True or str(transparency_raw).strip().lower() in {"true", "1", "yes"}
    fonts_raw = setting(req, ("fonts", "font_embedding", "embed_fonts"), "embed")
    font_mode = "embed" if fonts_raw is True else "outline" if fonts_raw is False else str(fonts_raw).strip().lower()
    if fmt in {"pdf", "eps"} and font_mode not in {"embed", "outline"}:
        raise ValueError(f"Unsupported fonts requirement: {font_mode}")

    fig = load_figure(figure_script, req)
    width_mm, height_mm = dimensions_mm(req, fig)
    fig.set_size_inches(width_mm / 25.4, height_mm / 25.4, forward=True)
    if bool(setting(req, ("tight_layout", "prevent_clipping"), True)):
        try:
            fig.tight_layout(pad=0.4)
        except Exception:
            pass
    layout_details: Dict[str, Any] = {}
    if bool(setting(req, ("tight_layout", "prevent_clipping"), True)):
        layout_details = avoid_figure_text_collisions(fig)
    line_widths = enforce_line_width(fig, min_line)
    export_details: Dict[str, Any] = {"figure_text_layout": layout_details}
    with tempfile.TemporaryDirectory(prefix="artwork_export_") as tmp:
        work = Path(tmp)
        if fmt == "tif":
            export_details.update(export_tiff(fig, target, req, dpi, mode, compression, work))
            if (work / "preview.png").is_file():
                (out_dir / "preview.png").write_bytes((work / "preview.png").read_bytes())
        else:
            export_details["native_image_resolution"] = audit_native_image_resolution(fig, dpi)
            export_details.update(export_vector(fig, target, fmt, transparency_allowed, font_mode == "outline", dpi))
    plt.close(fig)

    preview = out_dir / "preview.png"
    measured = inspect_raster(target) if fmt == "tif" else inspect_pdf(target, preview) if fmt == "pdf" else inspect_eps(target, preview)
    checks: Dict[str, Dict[str, Any]] = {}

    def check(name: str, required: Any, value: Any, passed: bool, source: str) -> None:
        checks[name] = {"required": required, "measured": value, "pass": bool(passed), "measurement_source": source}

    expected_format = "TIFF" if fmt == "tif" else fmt.upper()
    check("file_readable", True, measured.get("readable"), measured.get("readable") is True, "reopened exported file")
    check("format", expected_format, measured.get("format"), str(measured.get("format")).upper() == expected_format and measured.get("pages", 1) == 1, "file parser and single-page check")
    size_mm = measured.get("size_mm") or [None, None]
    measured_width = number(size_mm[0] if len(size_mm) > 0 else None)
    measured_height = number(size_mm[1] if len(size_mm) > 1 else None)
    check("width_mm", width_mm, measured_width, measured_width is not None and abs(measured_width - width_mm) <= 0.5, "actual page box or TIFF pixels and DPI")
    max_height = number(setting(req, ("max_height_mm", "height_max_mm", "maximum_height_mm")))
    height_required: Any = f"<= {max_height:g}" if max_height is not None else height_mm
    height_pass = measured_height is not None and ((measured_height <= max_height + 0.05) if max_height is not None else abs(measured_height - height_mm) <= 0.5)
    check("height_mm", height_required, measured_height, height_pass, "actual page box or TIFF pixels and DPI")
    if fmt == "tif":
        measured_dpi = number((measured.get("dpi") or [None])[0])
        check("dpi", dpi, measured_dpi, measured_dpi is not None and abs(measured_dpi - dpi) <= max(0.1, dpi * 0.001), "TIFF metadata after native rasterization")
        measured_color = "Grayscale" if measured.get("mode") == "L" else measured.get("mode")
        required_color = "Grayscale" if mode == "L" else mode
        check("color_mode", required_color, measured_color, measured_color == required_color, "Pillow image mode")
        if compression_raw is not None:
            actual_compression = str(measured.get("compression") or "raw")
            check("compression", "LZW", "LZW" if actual_compression == "tiff_lzw" else actual_compression, actual_compression == "tiff_lzw", "Pillow TIFF compression tag")
        if not transparency_allowed:
            check("transparency", "none", "none" if measured.get("mode") in {"RGB", "CMYK", "L"} else measured.get("mode"), measured.get("mode") in {"RGB", "CMYK", "L"}, "TIFF mode contains no alpha channel")
    else:
        check("vector_content", True, {"paths": measured.get("vector_path_count"), "images": measured.get("image_count")}, number(measured.get("vector_path_count"), 0) > 0, "PDF drawing operators/EPS source inspection")
        if font_mode == "embed":
            if fmt == "pdf":
                font_records = measured.get("fonts", [])
                has_text = int(measured.get("text_characters") or 0) > 0
                font_pass = all(f["embedded"] and str(f["type"]).lower() != "type3" for f in font_records) and (bool(font_records) or not has_text)
                font_measured: Any = "TrueType" if font_pass else font_records
                font_source = "PyMuPDF embedded-font extraction and text extraction"
            else:
                font_records = measured.get("fonts_embedded", [])
                has_text = int(measured.get("text_operator_count") or 0) > 0
                font_pass = (bool(font_records) or not has_text) and not measured.get("has_type3_fonts")
                font_measured = "TrueType" if font_pass else {"embedded": font_records, "text_operators": measured.get("text_operator_count"), "type3": measured.get("has_type3_fonts")}
                font_source = "EPS font dictionaries, glyph data and text operators"
        else:
            if fmt == "pdf":
                font_pass = not measured.get("fonts") and int(measured.get("text_characters") or 0) == 0
                font_measured = "outline" if font_pass else {"fonts": measured.get("fonts"), "text_characters": measured.get("text_characters")}
                font_source = "PDF font list and text extraction after path conversion"
            else:
                font_pass = not measured.get("fonts_embedded") and int(measured.get("text_operator_count") or 0) == 0
                font_measured = "outline" if font_pass else {"fonts": measured.get("fonts_embedded"), "text_operators": measured.get("text_operator_count")}
                font_source = "EPS font and text-operator inspection after path conversion"
            font_pass = font_pass and not export_details.get("font_outlining", {}).get("outline_failures")
        check("fonts", font_mode, font_measured, font_pass, font_source)
        observed_min = measured.get("minimum_line_width_pt")
        if min_line is not None:
            check("min_line_width_pt", f">= {min_line:g}", observed_min, observed_min is not None and observed_min + 1e-6 >= min_line, "actual PDF drawing widths/EPS setlinewidth operators")
        if fmt == "pdf" and int(measured.get("image_count") or 0) > 0:
            observed_dpi = measured.get("minimum_image_dpi")
            check("dpi", f">= {dpi}", observed_dpi, observed_dpi is not None and observed_dpi + 1e-6 >= dpi, "embedded pixel dimensions divided by actual PDF placement size")
        native_records = export_details.get("native_image_resolution", [])
        native_minima = [min(item["native_effective_dpi"]) for item in native_records]
        insufficient_native = [item for item in native_records if item.get("native_source_below_requested_dpi")]
        if insufficient_native:
            check("native_image_dpi", f">= {dpi}", min(native_minima), False, "native source pixels and pre-export placement; renderer resampling is not counted as recovered detail")
        if not transparency_allowed:
            check("transparency", "none", measured.get("transparency_details") or "none", not measured.get("has_transparency"), "PDF ExtGState/SMask/page-group or EPS transparency-operator inspection")
    max_mb = number(setting(req, ("max_file_size_mb", "file_size_max_mb")))
    max_bytes = number(setting(req, ("max_file_size_bytes", "file_size_max_bytes")))
    max_kb = number(setting(req, ("max_file_size_kb", "file_size_max_kb")))
    limit_bytes = max_bytes or (max_kb * 1024 if max_kb else None) or (max_mb * 1024 * 1024 if max_mb else None)
    size_bytes = target.stat().st_size
    size_mb = size_bytes / (1024 * 1024)
    check("file_size_mb", f"<= {max_mb:g}" if max_mb is not None else "not specified", size_mb, limit_bytes is None or size_bytes <= limit_bytes, "filesystem byte count divided by 1024^2")
    ratio = measured.get("border_content_ratio")
    if ratio is not None:
        check("edge_clearance", "no detected edge clipping", {"border_content_ratio": ratio, "heuristic_threshold": 0.02}, ratio <= 0.02, "rendered preview border heuristic; inspect preview visually")
    if layout_details.get("remaining_collisions"):
        check("figure_text_clearance", "no Figure-level text overlap", layout_details["remaining_collisions"], False, "Figure and axis text bounding boxes after bounded layout adjustment")
    limitations = ["Edge clearance is a rendered-border heuristic, not a claim of external viewer compatibility."]
    if fmt == "eps" and not measured.get("preview_rendered"):
        limitations.append("EPS preview could not be rendered; no visual compatibility is claimed.")
    if layout_details.get("remaining_collisions"):
        limitations.append("Figure-level text collision remains after bounded layout adjustment; inspect the actual preview.")
    if any(item.get("native_source_below_requested_dpi") for item in export_details.get("native_image_resolution", [])):
        limitations.append("A native embedded bitmap is below the requested effective DPI; native resolution is reported separately and renderer resampling is not counted as restored detail.")
    preflight = {
        "file": str(relative), "all_pass": all(item["pass"] for item in checks.values()), "checks": checks,
        "export": {"format": expected_format, "requested_dpi": dpi if fmt == "tif" else None, **export_details},
        "limitations": limitations,
    }
    write_json(out_dir / "preflight.json", preflight)

    case_path = requirements_path.parent / "case.json"
    if not case_path.is_file() and figure_script.parent / "case.json" != case_path:
        case_path = figure_script.parent / "case.json"
    case = read_json(case_path) if case_path.is_file() else {"case_id": "standalone_export"}
    result = init_result(case)
    artifacts = {str(relative): target, "preflight.json": out_dir / "preflight.json", "preview.png": preview}
    mirror_contract_outputs(result, case, out_dir, artifacts)
    result["status"] = "success" if preflight["all_pass"] else "partial"
    result["sources"] = source_records([requirements_path, figure_script])
    result["artifacts"] = {p.name: str(p.relative_to(out_dir)) for p in artifacts.values() if p.is_file()}
    result["uncertainty"] = [f"Preflight check failed: {name}" for name, item in checks.items() if not item["pass"]] + preflight["limitations"]
    result["change_log"] = [f"Executed make_figure() from {figure_script.name}; exported {relative}; reopened and measured actual file."]
    write_json(out_dir / "result.json", result)
    print(json.dumps({"status": result["status"], "file": str(relative), "all_pass": preflight["all_pass"], "checks": len(checks)}, ensure_ascii=False))
    return 0


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 3:
        print("Usage: export_artwork.py <requirements.json> <figure_script.py> <output_dir>", file=sys.stderr)
        return 2
    req, script, out = Path(args[0]).resolve(), Path(args[1]).resolve(), Path(args[2]).resolve()
    try:
        return run(req, script, out)
    except Exception as exc:
        out.mkdir(parents=True, exist_ok=True)
        failure = {"all_pass": False, "checks": {"export_execution": {"required": "successful export", "measured": f"{type(exc).__name__}: {exc}", "pass": False, "measurement_source": "Python exception"}}}
        write_json(out / "preflight.json", failure)
        write_json(out / "result.json", {"case_id": "unknown_case", "status": "failed", "sources": [{"path": str(req)}, {"path": str(script)}], "uncertainty": [str(exc)], "change_log": [], "artifacts": {"preflight": "preflight.json"}})
        print(json.dumps({"status": "failed", "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
