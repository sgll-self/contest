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
import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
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
    size = setting(req, ("size_mm", "dimensions_mm", "physical_size_mm"))
    if isinstance(size, list) and len(size) >= 2:
        return float(size[0]), float(size[1])
    physical = req.get("physical_size") or req.get("page_size") or {}
    if isinstance(physical, dict):
        merged = dict(req)
        merged.update(physical)
        req = merged
    w_mm = number(setting(req, ("width_mm", "figure_width_mm", "page_width_mm")))
    h_mm = number(setting(req, ("height_mm", "figure_height_mm", "page_height_mm")))
    w_in = number(setting(req, ("width_in", "width_inches", "figure_width_in")))
    h_in = number(setting(req, ("height_in", "height_inches", "figure_height_in")))
    if w_mm and h_mm:
        return w_mm, h_mm
    if w_in and h_in:
        return w_in * 25.4, h_in * 25.4
    current = fig.get_size_inches()
    return float(current[0]) * 25.4, float(current[1]) * 25.4


def load_figure(script: Path, req: Dict[str, Any]) -> Any:
    family = setting(req, ("font_family", "required_font", "font"), None)
    matplotlib.rcParams.update({
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "svg.fonttype": "none",
        "axes.unicode_minus": False,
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
    return fig


def enforce_line_width(fig: Any, minimum: float | None) -> list[float]:
    measured: list[float] = []
    for ax in fig.axes:
        artists = list(ax.lines) + list(ax.spines.values())
        for collection in ax.collections:
            try:
                artists.append(collection)
            except Exception:
                pass
        for artist in artists:
            try:
                widths = artist.get_linewidth()
                width = float(widths[0] if isinstance(widths, (list, tuple, np.ndarray)) else widths)
                if minimum is not None and 0 < width < minimum:
                    artist.set_linewidth(minimum)
                    width = minimum
                if width > 0:
                    measured.append(width)
            except (AttributeError, TypeError, ValueError):
                continue
    return measured


def border_ratio(image: Image.Image) -> float:
    rgb = np.asarray(image.convert("RGB"), dtype=np.int16)
    if rgb.size == 0:
        return 1.0
    nonwhite = np.any(rgb < 245, axis=2)
    border = np.concatenate((nonwhite[0, :], nonwhite[-1, :], nonwhite[:, 0], nonwhite[:, -1]))
    return float(np.mean(border))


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
        converted.save(work / "preview.png", format="PNG")
    return {"native_raster_pixels": list(Image.open(png).size), "rasterization_dpi": dpi}


def export_vector(fig: Any, target: Path, fmt: str) -> None:
    # Do not use bbox_inches='tight': that changes the requested physical size.
    fig.savefig(target, format=fmt, facecolor=fig.get_facecolor(), edgecolor="none", transparent=False)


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
    if doc.page_count < 1:
        raise ValueError("PDF has no pages")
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
    pix = page.get_pixmap(matrix=pymupdf.Matrix(1.5, 1.5), alpha=False)
    pix.save(preview)
    with Image.open(preview) as im:
        ratio = border_ratio(im)
    data = {
        "readable": True, "format": "PDF", "pages": doc.page_count,
        "size_mm": [rect.width * 25.4 / 72.0, rect.height * 25.4 / 72.0],
        "fonts": fonts, "vector_path_count": len(page.get_drawings()), "image_count": len(page.get_images(full=True)),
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
    # Matplotlib Type-42 EPS fonts are embedded as /sfnts without a DSC
    # %%BeginFont comment. Treat them as embedded only when both the TrueType
    # font dictionary and glyph data are present.
    if "/FontType 42 def" in text and "/sfnts[" in text:
        embedded_fonts += re.findall(r"/FontName\s*/([^\s/]+)\s+def", text)
    embedded_fonts = sorted(set(embedded_fonts))
    data: Dict[str, Any] = {
        "readable": bool(match), "format": "EPS", "size_mm": size_mm,
        "fonts_declared": fonts_declared, "fonts_embedded": embedded_fonts,
        "vector_path_count": len(re.findall(r"\b(?:moveto|lineto|curveto|m|l|c)\b", text)),
        "image_operator_count": len(re.findall(r"\b(?:colorimage|image)\b", text)),
        "preview_rendered": False,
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
    mode_raw = str(setting(req, ("color_mode", "colour_mode", "mode"), "RGB")).upper()
    mode = {"GRAY": "L", "GREYSCALE": "L", "GRAYSCALE": "L"}.get(mode_raw, mode_raw)
    if mode not in {"RGB", "CMYK", "L"}:
        raise ValueError(f"Unsupported TIFF color mode: {mode}")
    compression = str(setting(req, ("compression", "tiff_compression"), "tiff_lzw"))
    compression = {"lzw": "tiff_lzw", "adobe_deflate": "tiff_adobe_deflate", "deflate": "tiff_adobe_deflate", "none": "raw"}.get(compression.lower(), compression)
    min_line = number(setting(req, ("min_line_width_pt", "minimum_line_width_pt", "line_width_min_pt")))

    fig = load_figure(figure_script, req)
    width_mm, height_mm = dimensions_mm(req, fig)
    fig.set_size_inches(width_mm / 25.4, height_mm / 25.4, forward=True)
    if bool(setting(req, ("tight_layout", "prevent_clipping"), True)):
        try:
            fig.tight_layout(pad=0.4)
        except Exception:
            pass
    line_widths = enforce_line_width(fig, min_line)
    export_details: Dict[str, Any] = {}
    with tempfile.TemporaryDirectory(prefix="artwork_export_") as tmp:
        work = Path(tmp)
        if fmt == "tif":
            export_details = export_tiff(fig, target, req, dpi, mode, compression, work)
            if (work / "preview.png").is_file():
                (out_dir / "preview.png").write_bytes((work / "preview.png").read_bytes())
        else:
            export_vector(fig, target, fmt)
    plt.close(fig)

    preview = out_dir / "preview.png"
    measured = inspect_raster(target) if fmt == "tif" else inspect_pdf(target, preview) if fmt == "pdf" else inspect_eps(target, preview)
    checks: Dict[str, Dict[str, Any]] = {}

    def check(name: str, required: Any, value: Any, passed: bool, source: str) -> None:
        checks[name] = {"required": required, "measured": value, "pass": bool(passed), "measurement_source": source}

    check("file_readable", True, measured.get("readable"), measured.get("readable") is True, "reopened exported file")
    expected_format = "TIFF" if fmt == "tif" else fmt.upper()
    check("format", expected_format, measured.get("format"), str(measured.get("format")).upper() == expected_format, "file parser")
    check("physical_size_mm", [width_mm, height_mm], measured.get("size_mm"), close_enough(measured.get("size_mm"), [width_mm, height_mm], 0.005), "file dimensions and DPI/page box")
    if fmt == "tif":
        check("resolution_dpi", dpi, measured.get("dpi"), close_enough((measured.get("dpi") or [None])[0], dpi, 0.001), "TIFF metadata after native rasterization")
        check("color_mode", mode, measured.get("mode"), measured.get("mode") == mode, "Pillow image mode")
        required_compression = "raw" if compression == "raw" else compression
        actual_compression = str(measured.get("compression") or "raw")
        check("compression", required_compression, actual_compression, actual_compression.lower() == required_compression.lower(), "Pillow TIFF tag")
    else:
        check("vector_content", True, {"paths": measured.get("vector_path_count"), "images": measured.get("image_count", measured.get("image_operator_count"))}, number(measured.get("vector_path_count"), 0) > 0, "PDF drawing operators/EPS source inspection")
        if fmt == "pdf":
            fonts = measured.get("fonts", [])
            embedded = bool(fonts) and all(f["embedded"] for f in fonts)
            check("font_embedding", setting(req, ("embed_fonts", "font_embedding"), True), fonts, embedded if fonts else False, "PyMuPDF font extraction")
        else:
            fonts = measured.get("fonts_embedded", [])
            embed_required = bool(setting(req, ("embed_fonts", "font_embedding"), False))
            check("font_embedding", embed_required, {"embedded": fonts, "declared": measured.get("fonts_declared")}, bool(fonts) if embed_required else True, "EPS DSC BeginFont inspection")
    if min_line is not None:
        observed_min = min(line_widths) if line_widths else None
        check("minimum_line_width_pt", min_line, observed_min, observed_min is not None and observed_min + 1e-6 >= min_line, "matplotlib artist introspection after export settings")
    max_bytes = number(setting(req, ("max_file_size_bytes", "file_size_max_bytes")))
    max_kb = number(setting(req, ("max_file_size_kb", "file_size_max_kb")))
    max_mb = number(setting(req, ("max_file_size_mb", "file_size_max_mb")))
    limit = max_bytes or (max_kb * 1024 if max_kb else None) or (max_mb * 1024 * 1024 if max_mb else None)
    size_bytes = target.stat().st_size
    check("file_size_bytes", {"maximum": limit} if limit else "not specified", size_bytes, size_bytes <= limit if limit else True, "filesystem stat")
    ratio = measured.get("border_content_ratio")
    if ratio is not None:
        check("edge_clearance", "no detected edge clipping", {"border_content_ratio": ratio, "heuristic_threshold": 0.02}, ratio <= 0.02, "rendered preview border heuristic; inspect preview visually")
    elif fmt == "eps":
        check("edge_clearance", "not measurable without EPS renderer", measured.get("preview_limitation"), not bool(setting(req, ("require_rendered_preview",), False)), "structural EPS inspection only")
    preflight = {
        "file": str(relative), "all_pass": all(item["pass"] for item in checks.values()), "checks": checks,
        "export": {"format": expected_format, "requested_dpi": dpi if fmt == "tif" else None, **export_details},
        "limitations": ["Edge clearance is a rendered-border heuristic, not a claim of external viewer compatibility."] + (["EPS preview could not be rendered; no visual compatibility is claimed."] if fmt == "eps" and not measured.get("preview_rendered") else []),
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
