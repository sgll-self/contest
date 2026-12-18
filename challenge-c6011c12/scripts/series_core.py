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
DRAWING_TAGS = {"path", "rect", "circle", "ellipse", "line", "polyline", "polygon", "text", "use"}
GEOMETRY_ATTRS = {"d", "x", "y", "x1", "x2", "y1", "y2", "cx", "cy", "r", "rx", "ry", "points", "width", "height", "transform", "href", "viewBox"}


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
            result[key.strip()] = value.strip()
    return result


def serialize_style(values: Dict[str, str]) -> str:
    return ";".join(f"{k}:{v}" for k, v in values.items())


def apply_style(root: ET.Element, config: Dict[str, Any]) -> Dict[str, int]:
    changes = Counter()
    font = config.get("font_family")
    stroke_width = config.get("stroke_width")
    color_map = {str(k).lower(): str(v) for k, v in (config.get("color_map") or {}).items()}
    for el in root.iter():
        tag = local(el.tag)
        if tag == "style":
            # Do not rewrite arbitrary CSS: class semantics can encode scientific
            # categories. Inline presentation rules below take precedence.
            continue
        declarations = parse_style(el.attrib.get("style", ""))
        if font and tag in {"text", "tspan", "textPath"}:
            if el.attrib.get("font-family") != font:
                changes["font_attributes"] += 1
            el.attrib["font-family"] = str(font)
            declarations["font-family"] = str(font)
        if stroke_width not in {None, ""} and tag in {"path", "rect", "circle", "ellipse", "line", "polyline", "polygon"}:
            if el.attrib.get("stroke") not in {None, "none"} or declarations.get("stroke") not in {None, "none"}:
                el.attrib["stroke-width"] = str(stroke_width)
                declarations["stroke-width"] = str(stroke_width)
                changes["stroke_width"] += 1
        for attr in ("fill", "stroke"):
            old = el.attrib.get(attr)
            if old and old.lower() in color_map:
                new = color_map[old.lower()]
                el.attrib[attr] = new
                changes["color_attributes"] += 1
            old = declarations.get(attr)
            if old and old.lower() in color_map:
                declarations[attr] = color_map[old.lower()]
                changes["color_declarations"] += 1
        if declarations:
            el.attrib["style"] = serialize_style(declarations)
    return dict(changes)


def render_svg(svg: Path, png: Path, dpi: int = 160) -> Dict[str, Any]:
    errors = []
    try:
        import cairosvg
        cairosvg.svg2png(url=str(svg), write_to=str(png), dpi=dpi)
        if png.is_file() and png.stat().st_size:
            return {"rendered": True, "renderer": "cairosvg", "dpi": dpi}
    except Exception as exc:
        errors.append(f"cairosvg: {type(exc).__name__}: {exc}")
    try:
        import pymupdf
        doc = pymupdf.open("svg", svg.read_bytes())
        pix = doc[0].get_pixmap(matrix=pymupdf.Matrix(dpi / 72, dpi / 72), alpha=True)
        pix.save(png)
        doc.close()
        return {"rendered": True, "renderer": "pymupdf-svg", "dpi": dpi}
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
        audit = {
            "source": source.name,
            "text_preserved": before["texts"] == after["texts"],
            "geometry_preserved": before["geometry"] == after["geometry"],
            "node_count_before": before["node_count"], "node_count_after": after["node_count"],
            "canvas_orientation_preserved": before["canvas"] == after["canvas"],
            "before_sha256": digest(before), "after_sha256": digest(after),
            "changes": changes,
        }
        audit["passed"] = all(audit[k] for k in ("text_preserved", "geometry_preserved", "canvas_orientation_preserved")) and before["node_count"] == after["node_count"]
        name = source.name
        if name in used_names:
            name = f"{source.stem}_{index}.svg"
        used_names.add(name)
        target = out_dir / name
        ET.register_namespace("", SVG_NS)
        ET.ElementTree(root).write(target, encoding="utf-8", xml_declaration=True)
        render = render_svg(target, out_dir / f"{Path(name).stem}.png")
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
    return {"style": style, "asset_mapping": mapping, "figures": records, "all_structure_checks_pass": all(r["audit"]["passed"] for r in records), "all_previews_rendered": all(r["render"]["rendered"] for r in records)}
