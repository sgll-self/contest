"""Exact SVG scientific-label replacement, bilingual layout, and preservation audit."""
from __future__ import annotations

import copy
import hashlib
import json
import math
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Tuple
from xml.etree import ElementTree as ET

SVG_NS = "http://www.w3.org/2000/svg"
GEOMETRY_ATTRS = {"d", "x", "y", "x1", "x2", "y1", "y2", "cx", "cy", "r", "rx", "ry", "points", "width", "height", "transform", "href", "viewBox"}
DRAWING_TAGS = {"path", "rect", "circle", "ellipse", "line", "polyline", "polygon", "use"}


def local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def norm_text(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def text_content(el: ET.Element) -> str:
    return "".join(el.itertext())


def text_lines(el: ET.Element) -> List[str]:
    children = [c for c in el if local(c.tag) == "tspan"]
    if children:
        return [norm_text("".join(c.itertext())) for c in children]
    return [norm_text(text_content(el))]


def font_size(el: ET.Element) -> float:
    raw = el.attrib.get("font-size", "16")
    match = re.search(r"[\d.]+", raw)
    return float(match.group()) if match else 16.0


def estimated_width(text: str, size: float) -> float:
    units = 0.0
    for char in text:
        code = ord(char)
        if char.isspace():
            units += 0.33
        elif 0x2E80 <= code <= 0x9FFF or 0xAC00 <= code <= 0xD7AF:
            units += 1.0
        elif char in "ilj.,'`|!:;":
            units += 0.3
        elif char.isupper() or char.isdigit():
            units += 0.65
        else:
            units += 0.56
    return units * size


def tokenize(text: str) -> List[str]:
    return re.findall(r"[\u3400-\u9fff]|[A-Za-z0-9µμ°±⁻⁺₀-₉]+(?:[ ./_+\-][A-Za-z0-9µμ°±⁻⁺₀-₉]+)*|\s+|.", text)


def wrap_text(text: str, max_width: float | None, size: float) -> List[str]:
    if not max_width or estimated_width(text, size) <= max_width:
        return [text]
    # Prefer word boundaries for Latin text and character boundaries for CJK.
    if re.search(r"[\u3400-\u9fff]", text) and " " not in text:
        tokens = list(text)
    else:
        tokens = re.findall(r"\S+\s*", text)
    lines: List[str] = []
    current = ""
    for token in tokens:
        candidate = current + token
        if current and estimated_width(candidate.strip(), size) > max_width:
            lines.append(current.strip())
            current = token.lstrip()
        else:
            current = candidate
    if current.strip():
        lines.append(current.strip())
    # A single unbreakable token remains intact; reducing font size is handled
    # by the caller and no scientific qualifier is deleted.
    return lines or [text]


def set_lines(el: ET.Element, lines: List[str], size: float) -> None:
    for child in list(el):
        el.remove(child)
    el.text = None
    if len(lines) == 1:
        el.text = lines[0]
        return
    x = el.attrib.get("x")
    for index, line in enumerate(lines):
        tspan = ET.SubElement(el, f"{{{SVG_NS}}}tspan")
        if x is not None:
            tspan.attrib["x"] = x
        tspan.attrib["dy"] = "0" if index == 0 else f"{size * 1.2:.3f}"
        tspan.text = line


def geometry_signature(root: ET.Element) -> List[Dict[str, Any]]:
    return [
        {"tag": local(el.tag), "attrs": {local(k): v for k, v in el.attrib.items() if local(k) in GEOMETRY_ATTRS}}
        for el in root.iter() if local(el.tag) in DRAWING_TAGS
    ]


def non_target_texts(root: ET.Element, targets: set[int]) -> List[str]:
    return [norm_text(text_content(el)) for el in root.iter() if local(el.tag) == "text" and id(el) not in targets]


def parse_number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def target_label(entry: Dict[str, Any], language: str) -> str:
    lang = str(entry.get("language") or language).lower().replace("_", "-")
    en = entry.get("en") or entry.get("english") or entry.get("target_en")
    zh = entry.get("zh") or entry.get("chinese") or entry.get("zh_cn") or entry.get("target_zh")
    generic = entry.get("after") if entry.get("after") is not None else entry.get("target") if entry.get("target") is not None else entry.get("corrected") if entry.get("corrected") is not None else entry.get("text")
    if lang in {"bilingual", "zh-en", "en-zh", "双语", "中英双语"}:
        if en is None or zh is None:
            if generic is not None and ("\n" in str(generic) or " / " in str(generic)):
                return str(generic)
            raise ValueError("Bilingual labels require both en and zh (or an explicit multiline target)")
        order = str(entry.get("order", "en-zh")).lower()
        return f"{zh}\n{en}" if order.startswith("zh") else f"{en}\n{zh}"
    if lang.startswith("zh") or lang in {"chinese", "中文"}:
        return str(zh if zh is not None else generic if generic is not None else en)
    if lang.startswith("en") or lang in {"english", "英文"}:
        return str(en if en is not None else generic if generic is not None else zh)
    return str(generic if generic is not None else en if en is not None else zh)


def normalize_mapping(obj: Dict[str, Any]) -> Dict[str, Any]:
    language = str(obj.get("language") or obj.get("target_language") or obj.get("language_version") or "original")
    replacements = obj.get("replacements") or obj.get("labels") or obj.get("label_map") or obj.get("translations")
    if isinstance(replacements, dict):
        replacements = [{"before": key, "after": value} if not isinstance(value, dict) else {"before": key, **value} for key, value in replacements.items()]
    if not isinstance(replacements, list):
        replacements = []
    return {"language": language, "replacements": replacements, "font_family": obj.get("font_family"), "min_font_size": obj.get("min_font_size", 9)}


def find_mapping(input_dir: Path, work_dir: Path, case: Dict[str, Any], files: List[Path], explicit: Path | None = None) -> Dict[str, Any]:
    if explicit and explicit.is_file():
        return normalize_mapping(json.loads(explicit.read_text(encoding="utf-8-sig")))
    work_map = work_dir / "label_map.json"
    if work_map.is_file():
        return normalize_mapping(json.loads(work_map.read_text(encoding="utf-8-sig")))
    for key in ("label_map", "labels", "replacements", "translations"):
        if key in case:
            return normalize_mapping({key: case[key], "language": case.get("language") or case.get("target_language") or case.get("language_version")})
    for path in files:
        if path.suffix.lower() == ".json" and any(k in path.stem.lower() for k in ("label", "translation", "bilingual", "text_map")):
            obj = json.loads(path.read_text(encoding="utf-8-sig"))
            if isinstance(obj, dict):
                return normalize_mapping(obj)
    raise ValueError("No exact label mapping found. Create /app/work/label_map.json from the case-provided corrections; never invent a translation.")


def approximate_box(el: ET.Element) -> Dict[str, float] | None:
    x, y = parse_number(el.attrib.get("x")), parse_number(el.attrib.get("y"))
    if x is None or y is None:
        return None
    size = font_size(el)
    lines = text_lines(el)
    widths = [estimated_width(line, size) for line in lines]
    width = max(widths, default=0)
    anchor = el.attrib.get("text-anchor", "start")
    left = x - width / 2 if anchor == "middle" else x - width if anchor == "end" else x
    top = y - size
    return {"x0": left, "y0": top, "x1": left + width, "y1": top + max(1, len(lines)) * size * 1.2}


def overlap(a: Dict[str, float], b: Dict[str, float]) -> bool:
    return min(a["x1"], b["x1"]) > max(a["x0"], b["x0"]) and min(a["y1"], b["y1"]) > max(a["y0"], b["y0"])


def render_svg(svg: Path, png: Path, dpi: int = 160) -> Dict[str, Any]:
    errors = []
    try:
        import pymupdf
        doc = pymupdf.open("svg", svg.read_bytes())
        pix = doc[0].get_pixmap(matrix=pymupdf.Matrix(dpi / 72, dpi / 72), alpha=True)
        pix.save(png)
        doc.close()
        return {"rendered": True, "renderer": "pymupdf-svg", "dpi": dpi}
    except Exception as exc:
        errors.append(f"pymupdf: {type(exc).__name__}: {exc}")
    try:
        import cairosvg
        cairosvg.svg2png(url=str(svg), write_to=str(png), dpi=dpi)
        return {"rendered": True, "renderer": "cairosvg", "dpi": dpi}
    except Exception as exc:
        errors.append(f"cairosvg: {type(exc).__name__}: {exc}")
    exe = shutil.which("rsvg-convert")
    if exe:
        proc = subprocess.run([exe, "-d", str(dpi), "-p", str(dpi), "-o", str(png), str(svg)], capture_output=True, text=True, timeout=90, check=False)
        if proc.returncode == 0 and png.is_file():
            return {"rendered": True, "renderer": "rsvg-convert", "dpi": dpi}
        errors.append(proc.stderr[-300:])
    return {"rendered": False, "renderer": None, "limitations": errors}


def correct_svg(source: Path, target: Path, mapping: Dict[str, Any]) -> Dict[str, Any]:
    root = ET.parse(source).getroot()
    original = copy.deepcopy(root)
    entries = mapping["replacements"]
    language = mapping["language"]
    audits = []
    targeted_original_ids: set[int] = set()
    targeted_current_ids: set[int] = set()
    boxes: List[Tuple[str, Dict[str, float]]] = []
    for entry in entries:
        before = str(entry.get("before") if entry.get("before") is not None else entry.get("source") if entry.get("source") is not None else "")
        wanted_id = entry.get("id") or entry.get("element_id")
        match = None
        for el in root.iter():
            if local(el.tag) != "text":
                continue
            if wanted_id and el.attrib.get("id") == str(wanted_id):
                match = el
                break
            if not wanted_id and before and norm_text(text_content(el)) == norm_text(before):
                match = el
                break
        # Locate the corresponding original node for non-target comparison.
        original_match = None
        if match is not None:
            wanted_actual_id = match.attrib.get("id")
            for el in original.iter():
                if local(el.tag) == "text" and ((wanted_actual_id and el.attrib.get("id") == wanted_actual_id) or (not wanted_actual_id and norm_text(text_content(el)) == before)):
                    original_match = el
                    break
        if match is None:
            audits.append({"id": wanted_id, "before": before, "found": False, "pass": False, "error": "target text element not found"})
            continue
        if original_match is not None:
            targeted_original_ids.add(id(original_match))
        targeted_current_ids.add(id(match))
        expected = target_label(entry, language)
        size = parse_number(entry.get("font_size")) or font_size(match)
        max_width = parse_number(entry.get("max_width")) or parse_number(match.attrib.get("data-max-width"))
        min_size = parse_number(entry.get("min_font_size")) or parse_number(mapping.get("min_font_size")) or 9.0
        source_lines = expected.split("\n")
        lines: List[str] = []
        for source_line in source_lines:
            lines.extend(wrap_text(source_line, max_width, size))
        while size > min_size and max_width and any(estimated_width(line, size) > max_width for line in lines):
            size = max(min_size, size - 0.5)
            lines = []
            for source_line in source_lines:
                lines.extend(wrap_text(source_line, max_width, size))
        if mapping.get("font_family"):
            match.attrib["font-family"] = str(mapping["font_family"])
        match.attrib["font-size"] = f"{size:g}"
        if entry.get("x") is not None:
            match.attrib["x"] = str(entry["x"])
        if entry.get("y") is not None:
            match.attrib["y"] = str(entry["y"])
        set_lines(match, lines, size)
        actual = "\n".join(text_lines(match))
        pass_text = norm_text(actual) == norm_text(expected)
        audits.append({
            "id": match.attrib.get("id"), "before": before, "expected": expected, "actual_lines": text_lines(match),
            "found": True, "exact_text_after_whitespace_normalization": pass_text,
            "scientific_qualifiers_retained": pass_text, "font_size": size, "estimated_max_width": max(estimated_width(line, size) for line in lines),
            "max_width": max_width, "pass": pass_text and (not max_width or all(estimated_width(line, size) <= max_width + 0.01 for line in lines)),
        })
    # Collect boxes only after all replacements; transform-heavy SVGs are
    # flagged as approximate rather than assigned false geometric precision.
    for el in root.iter():
        if local(el.tag) == "text":
            box = approximate_box(el)
            if box:
                boxes.append((el.attrib.get("id", norm_text(text_content(el))[:40]), box))
    collisions = []
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            if overlap(boxes[i][1], boxes[j][1]):
                collisions.append([boxes[i][0], boxes[j][0]])
    geometry_same = geometry_signature(root) == geometry_signature(original)
    untouched_same = non_target_texts(root, targeted_current_ids) == non_target_texts(original, targeted_original_ids)
    ET.register_namespace("", SVG_NS)
    ET.ElementTree(root).write(target, encoding="utf-8", xml_declaration=True)
    return {
        "source": source.name, "output": target.name, "language_version": language,
        "labels": audits, "all_targets_found": all(a["found"] for a in audits) and len(audits) == len(entries),
        "all_target_text_exact": all(a["pass"] for a in audits) and len(audits) == len(entries),
        "non_target_geometry_preserved": geometry_same, "non_target_text_preserved": untouched_same,
        "estimated_text_overlaps": collisions, "overlap_check": "approximate untransformed text boxes; visual preview inspection remains required",
        "passed": bool(entries) and all(a["pass"] for a in audits) and len(audits) == len(entries) and geometry_same and untouched_same and not collisions,
    }
