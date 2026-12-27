"""Structure-preserving SVG series style unification and audit."""
from __future__ import annotations

import copy
import hashlib
import json
import re
import shutil
import subprocess
from collections import Counter
from pathlib import Path
from typing import Any, Dict, Iterable, List, Tuple
from xml.etree import ElementTree as ET

SVG_NS = "http://www.w3.org/2000/svg"
DRAWING_TAGS = {"g", "path", "rect", "circle", "ellipse", "line", "polyline", "polygon", "text", "tspan", "textPath", "use", "image", "marker", "clipPath", "mask", "pattern", "linearGradient", "radialGradient", "stop"}
GEOMETRY_ATTRS = {"id", "class", "d", "x", "y", "dx", "dy", "x1", "x2", "y1", "y2", "cx", "cy", "r", "rx", "ry", "fx", "fy", "points", "width", "height", "transform", "href", "viewBox", "rotate", "textLength", "lengthAdjust", "offset", "gradientUnits", "gradientTransform", "patternUnits", "patternTransform", "spreadMethod", "markerWidth", "markerHeight", "refX", "refY", "orient", "markerUnits", "marker-start", "marker-mid", "marker-end", "clip-path", "mask"}


def local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def semantic_signature(root: ET.Element) -> Dict[str, Any]:
    geometry = []
    texts = []
    for el in root.iter():
        tag = local(el.tag)
        if tag == "text":
            texts.append("".join(el.itertext()))
        if tag in DRAWING_TAGS:
            attrs = {local(k): v for k, v in el.attrib.items() if local(k) in GEOMETRY_ATTRS}
            geometry.append({"tag": tag, "attrs": attrs})
    view = {k: root.attrib.get(k) for k in ("viewBox", "width", "height", "preserveAspectRatio")}
    return {"texts": texts, "geometry": geometry, "node_count": len(geometry), "canvas": view}


def style_values(root: ET.Element, name: str) -> List[str]:
    values = []
    for el in root.iter():
        if el.attrib.get(name):
            values.append(el.attrib[name].strip())
        style = el.attrib.get("style", "")
        for declaration in style.split(";"):
            if ":" in declaration:
                key, value = declaration.split(":", 1)
                if key.strip().lower() == name:
                    values.append(value.strip())
    return values


def derive_style(reference: Path, root: ET.Element) -> Dict[str, Any]:
    fonts = Counter(v for v in style_values(root, "font-family") if v)
    widths = Counter(v for v in style_values(root, "stroke-width") if v and v != "0")
    colors = Counter(v.lower() for name in ("fill", "stroke") for v in style_values(root, name) if re.match(r"^#[0-9a-fA-F]{6}$", v))
    return {
        "schema_version": "1.0",
        "reference_figure": reference.name,
        "font_family": fonts.most_common(1)[0][0] if fonts else "DejaVu Sans, Arial, sans-serif",
        "palette": [c for c, _ in colors.most_common()],
        "color_map": {},
        "stroke_width": None,
        "observed_reference_stroke_widths": dict(widths),
        "policy": "Fonts are unified conservatively; colors and stroke widths change only through explicit confirmed rules.",
    }


def parse_style(style: str) -> Dict[str, str]:
    result = {}
    for declaration in style.split(";"):
        if ":" in declaration:
            key, value = declaration.split(":", 1)
            result[key.strip().lower()] = value.strip()
    return result


def serialize_style(values: Dict[str, str]) -> str:
    return ";".join(f"{k}:{v}" for k, v in values.items())


def color_token(value: str) -> str:
    token = re.sub(r"\s+", "", value.strip().lower())
    if re.fullmatch(r"#[0-9a-f]{3}", token):
        token = "#" + "".join(ch * 2 for ch in token[1:])
    if re.fullmatch(r"#[0-9a-f]{4}", token):
        token = "#" + "".join(ch * 2 for ch in token[1:])
    rgb = re.fullmatch(r"rgb\((\d{1,3}),(\d{1,3}),(\d{1,3})\)", token)
    if rgb and all(int(v) <= 255 for v in rgb.groups()):
        token = "#" + "".join(f"{int(v):02x}" for v in rgb.groups())
    return token


def mapped_color(value: str, color_map: Dict[str, str]) -> str:
    token = color_token(value)
    if token in color_map:
        return color_map[token]
    # Preserve transparency when only the base RGB color is explicitly mapped.
    rgba = re.fullmatch(r"rgba\((\d{1,3}),(\d{1,3}),(\d{1,3}),([^)]+)\)", token)
    if rgba:
        base = color_token(f"rgb({rgba.group(1)},{rgba.group(2)},{rgba.group(3)})")
        target = color_map.get(base)
        if target:
            target_token = color_token(target)
            if re.fullmatch(r"#[0-9a-f]{6}", target_token):
                channels = [int(target_token[i:i + 2], 16) for i in (1, 3, 5)]
                return f"rgba({channels[0]},{channels[1]},{channels[2]},{rgba.group(4)})"
    if re.fullmatch(r"#[0-9a-f]{8}", token):
        target = color_map.get(token[:7])
        if target and re.fullmatch(r"#[0-9a-fA-F]{6}", target.strip()):
            return target + token[7:]
    return value


CSS_COLOR_RE = re.compile(r"(?P<prefix>(?:^|[;{])\s*(?:fill|stroke)\s*:\s*)(?P<value>#[0-9a-fA-F]{3,8}|rgba?\([^)]*\)|[A-Za-z]+)(?P<suffix>\s*(?:!important)?\s*)(?=[;}])")


def map_css_colors(css: str, color_map: Dict[str, str]) -> Tuple[str, int]:
    changes = 0

    def replace(match: re.Match[str]) -> str:
        nonlocal changes
        old = match.group("value")
        new = mapped_color(old, color_map)
        if new != old:
            changes += 1
        return match.group("prefix") + new + match.group("suffix")

    return CSS_COLOR_RE.sub(replace, css), changes


def normalized_color_map(config: Dict[str, Any]) -> Dict[str, str]:
    result = {}
    for key, value in (config.get("color_map") or {}).items():
        token = color_token(str(key))
        # Identity/equivalent mappings are intentional no-ops, not evidence that
        # an old color remains after processing.
        if color_token(str(value)) != token:
            result[token] = str(value)
    return result


def apply_style(root: ET.Element, config: Dict[str, Any]) -> Dict[str, int]:
    changes = Counter()
    font = config.get("font_family")
    stroke_width = config.get("stroke_width")
    color_map = normalized_color_map(config)
    for el in root.iter():
        tag = local(el.tag)
        if tag == "style":
            css, css_changes = map_css_colors("".join(el.itertext()), color_map)
            if css_changes:
                el.text = css
                changes["css_color_declarations"] += css_changes
            # Class names and selectors are immutable; only explicitly mapped
            # fill/stroke values are replaced.
            continue
        declarations = parse_style(el.attrib.get("style", ""))
        if font and tag in {"text", "tspan", "textPath"}:
            if el.attrib.get("font-family") != font:
                changes["font_attributes"] += 1
            el.attrib["font-family"] = str(font)
            declarations["font-family"] = str(font)
        if stroke_width not in {None, ""} and tag in {"path", "rect", "circle", "ellipse", "line", "polyline", "polygon"}:
            if el.attrib.get("stroke", "").lower() != "none" and declarations.get("stroke", "").lower() != "none":
                el.attrib["stroke-width"] = str(stroke_width)
                declarations["stroke-width"] = str(stroke_width)
                changes["stroke_width"] += 1
        for attr in ("fill", "stroke"):
            old = el.attrib.get(attr)
            if old:
                new = mapped_color(old, color_map)
                if new != old:
                    el.attrib[attr] = new
                    changes["color_attributes"] += 1
            old = declarations.get(attr)
            if old:
                new = mapped_color(old, color_map)
                if new != old:
                    declarations[attr] = new
                    changes["color_declarations"] += 1
        if declarations:
            el.attrib["style"] = serialize_style(declarations)
    return dict(changes)


def remaining_mapped_colors(root: ET.Element, config: Dict[str, Any]) -> List[str]:
    color_map = normalized_color_map(config)
    remaining: set[str] = set()
    for el in root.iter():
        for attr in ("fill", "stroke"):
            value = el.attrib.get(attr)
            if value and color_token(value) in color_map:
                remaining.add(value)
            value = parse_style(el.attrib.get("style", "")).get(attr)
            if value and color_token(value) in color_map:
                remaining.add(value)
        if local(el.tag) == "style":
            for match in CSS_COLOR_RE.finditer("".join(el.itertext())):
                value = match.group("value")
                if color_token(value) in color_map:
                    remaining.add(value)
    return sorted(remaining)


def canvas_aspect(root: ET.Element) -> float | None:
    view = root.attrib.get("viewBox", "").replace(",", " ").split()
    try:
        if len(view) == 4 and float(view[2]) > 0 and float(view[3]) > 0:
            return float(view[2]) / float(view[3])
        width = float(re.match(r"^[0-9.]+", root.attrib.get("width", "")).group(0))
        height = float(re.match(r"^[0-9.]+", root.attrib.get("height", "")).group(0))
        return width / height if width > 0 and height > 0 else None
    except (ValueError, AttributeError):
        return None


def render_svg(svg: Path, png: Path, dpi: int = 160) -> Dict[str, Any]:
    errors = []
    try:
        import cairosvg
        scale = max(1.0, dpi / 96.0)
        options: Dict[str, Any] = {"dpi": dpi, "scale": scale}
        root = ET.parse(svg).getroot()
        numeric_width = re.fullmatch(r"\s*([0-9]+(?:\.[0-9]+)?)(?:px)?\s*", root.attrib.get("width", ""))
        numeric_height = re.fullmatch(r"\s*([0-9]+(?:\.[0-9]+)?)(?:px)?\s*", root.attrib.get("height", ""))
        base_width = base_height = None
        if numeric_width and numeric_height:
            base_width, base_height = float(numeric_width.group(1)), float(numeric_height.group(1))
        else:
            view = root.attrib.get("viewBox", "").replace(",", " ").split()
            if len(view) == 4 and float(view[2]) > 0 and float(view[3]) > 0:
                # Without explicit output dimensions CairoSVG may use its
                # default 300x150 surface for a viewBox-only SVG, changing the
                # scientific canvas aspect even though the SVG is unchanged.
                base_width, base_height = float(view[2]), float(view[3])
        if base_width and base_height:
            options.pop("scale")
            options["output_width"] = max(1, round(base_width * scale))
            options["output_height"] = max(1, round(base_height * scale))
        cairosvg.svg2png(url=str(svg), write_to=str(png), **options)
        if png.is_file() and png.stat().st_size:
            return {"rendered": True, "renderer": "cairosvg", "dpi": dpi, "output_width": options.get("output_width"), "output_height": options.get("output_height"), "font_fidelity": "Cairo/CSS font stack applied; visual inspection still required"}
    except Exception as exc:
        errors.append(f"cairosvg: {type(exc).__name__}: {exc}")
    try:
        import pymupdf
        doc = pymupdf.open("svg", svg.read_bytes())
        pix = doc[0].get_pixmap(matrix=pymupdf.Matrix(dpi / 72, dpi / 72), alpha=True)
        pix.save(png)
        doc.close()
        return {"rendered": True, "renderer": "pymupdf-svg", "dpi": dpi, "font_fidelity": "unconfirmed: PyMuPDF may substitute fonts or interpret CSS differently; visual inspection required", "limitations": errors}
    except Exception as exc:
        errors.append(f"pymupdf: {type(exc).__name__}: {exc}")
    for command, args in (
        ("rsvg-convert", ["-d", str(dpi), "-p", str(dpi), "-o", str(png), str(svg)]),
        ("inkscape", [str(svg), "--export-type=png", f"--export-filename={png}", f"--export-dpi={dpi}"]),
    ):
        exe = shutil.which(command)
        if not exe:
            continue
        proc = subprocess.run([exe] + args, capture_output=True, text=True, timeout=90, check=False)
        if proc.returncode == 0 and png.is_file():
            return {"rendered": True, "renderer": command, "dpi": dpi}
        errors.append(f"{command}: exit {proc.returncode}: {proc.stderr[-300:]}")
    return {"rendered": False, "renderer": None, "limitations": errors}


def finalize_preview(png: Path, dpi: int) -> None:
    """Composite transparent previews on white without changing the SVG artwork."""
    from PIL import Image
    with Image.open(png) as source:
        rgba = source.convert("RGBA")
        background = Image.new("RGBA", source.size, (255, 255, 255, 255))
        preview = Image.alpha_composite(background, rgba).convert("RGB")
        preview.save(png, format="PNG", dpi=(dpi, dpi))


def load_style(input_dir: Path, work_dir: Path, files: Iterable[Path], explicit: Path | None = None) -> Dict[str, Any]:
    candidates = [explicit, work_dir / "style_config.json"]
    candidates += [p for p in files if p.suffix.lower() == ".json" and "style" in p.stem.lower()]
    for path in candidates:
        if path and path.is_file():
            obj = json.loads(path.read_text(encoding="utf-8-sig"))
            if isinstance(obj, dict):
                return obj
    return {}


def unify_files(svg_files: List[Path], input_dir: Path, work_dir: Path, out_dir: Path, all_files: List[Path], explicit_style: Path | None = None) -> Dict[str, Any]:
    if not svg_files:
        raise ValueError("No editable SVG figures found. Use the available image/edit tool to create real SVG outputs, then rerun.")
    out_dir.mkdir(parents=True, exist_ok=True)
    parsed = [(p, ET.parse(p).getroot()) for p in svg_files]
    style = load_style(input_dir, work_dir, all_files, explicit_style)
    if not style:
        style = derive_style(svg_files[0], parsed[0][1])
    style.setdefault("schema_version", "1.0")
    style.setdefault("color_map", {})
    style.setdefault("policy", "Only explicit color substitutions are applied; scientific text and geometry are immutable.")
    records = []
    used_names: set[str] = set()
    for index, (source, original) in enumerate(parsed, 1):
        before = semantic_signature(original)
        root = copy.deepcopy(original)
        changes = apply_style(root, style)
        after = semantic_signature(root)
        remaining_colors = remaining_mapped_colors(root, style)
        audit = {
            "source": source.name,
            "text_preserved": before["texts"] == after["texts"],
            "geometry_preserved": before["geometry"] == after["geometry"],
            "node_count_before": before["node_count"], "node_count_after": after["node_count"],
            "canvas_orientation_preserved": before["canvas"] == after["canvas"],
            "before_sha256": digest(before), "after_sha256": digest(after),
            "remaining_mapped_old_colors": remaining_colors,
            "all_declared_color_mappings_applied": not remaining_colors,
            "changes": changes,
        }
        audit["passed"] = all(audit[k] for k in ("text_preserved", "geometry_preserved", "canvas_orientation_preserved", "all_declared_color_mappings_applied")) and before["node_count"] == after["node_count"]
        name = source.name
        if name in used_names:
            name = f"{source.stem}_{index}.svg"
        used_names.add(name)
        target = out_dir / name
        ET.register_namespace("", SVG_NS)
        ET.ElementTree(root).write(target, encoding="utf-8", xml_declaration=True)
        render = render_svg(target, out_dir / f"{Path(name).stem}.png")
        if render["rendered"]:
            finalize_preview(out_dir / f"{Path(name).stem}.png", dpi=int(render.get("dpi") or 160))
            render["preview_background"] = "white inspection surface; SVG background remains unchanged"
            from PIL import Image
            with Image.open(out_dir / f"{Path(name).stem}.png") as preview:
                render["width_px"], render["height_px"] = preview.size
                dpi_values = preview.info.get("dpi")
                render["png_dpi"] = [float(v) for v in dpi_values] if dpi_values else None
            expected_aspect = canvas_aspect(root)
            actual_aspect = render["width_px"] / render["height_px"] if render["height_px"] else None
            render["expected_aspect"] = expected_aspect
            render["actual_aspect"] = actual_aspect
            render["aspect_preserved"] = bool(expected_aspect and actual_aspect and abs(expected_aspect - actual_aspect) / expected_aspect < 0.002)
        records.append({"figure": name, "preview": f"{Path(name).stem}.png" if render["rendered"] else None, "source": str(source), "audit": audit, "render": render})
    assets = []
    for path in all_files:
        if path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg"}:
            assets.append({"source": str(path), "file_name": path.name, "role": "provided_asset_or_figure", "reuse": "Retain the case-specified object-to-stage association; do not substitute an unlisted asset."})
    mapping = {
        "schema_version": "1.0", "figures": [{"output": r["figure"], "source": r["source"], "preview": r["preview"]} for r in records],
        "assets": assets, "style_config": "style_config.json",
        "rules": ["Preserve scientific text, geometry, orientation and node counts.", "Reuse the same asset identifier for the same scientific object across stages.", "Apply only color_map substitutions confirmed by the case or reviewer."],
    }
    return {"style": style, "asset_mapping": mapping, "figures": records, "all_structure_checks_pass": all(r["audit"]["passed"] for r in records), "all_previews_rendered": all(r["render"]["rendered"] and r["render"].get("aspect_preserved") for r in records)}
