"""Editable academic presentation workflows with evidence and rendering audits.

Modes: paper (paper-to-talk), edit (non-destructive deck edits), template
(content migration into a real target master/layout). Agent-authored slide plans
provide scientific judgment; this module performs deterministic file operations.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Dict, Iterable, List, Tuple
from xml.etree import ElementTree as ET

import pymupdf
from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE_TYPE, PP_PLACEHOLDER
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

from common_case import discover_files, init_result, mirror_contract_outputs, read_json, source_records, walk_case, write_json, write_text

EXTS = (".pdf", ".pptx", ".json", ".md", ".txt", ".png", ".jpg", ".jpeg")


def norm(text: Any) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def atomic_plan(path: Path, data: Dict[str, Any]) -> None:
    write_json(path, data)


def referenced_path(case: Dict[str, Any], input_dir: Path, key_words: Tuple[str, ...], suffix: str) -> Path | None:
    for key, _, value in walk_case(case):
        if any(word in key.lower() for word in key_words) and isinstance(value, str) and value.lower().endswith(suffix):
            path = Path(value)
            if not path.is_absolute():
                path = input_dir / path
            if path.is_file():
                return path.resolve()
    return None


def roles_for_files(case: Dict[str, Any], input_dir: Path, files: List[Path]) -> Dict[str, Any]:
    pdfs = [p for p in files if p.suffix.lower() == ".pdf"]
    decks = [p for p in files if p.suffix.lower() == ".pptx"]
    template = referenced_path(case, input_dir, ("template", "master", "theme"), ".pptx")
    if template is None:
        template = next((p for p in decks if any(k in p.stem.lower() for k in ("template", "master", "theme"))), None)
    source_deck = referenced_path(case, input_dir, ("source_deck", "starting_deck", "input_deck", "presentation", "deck_to_edit"), ".pptx")
    if source_deck is None:
        source_deck = next((p for p in decks if p != template), None)
    paper = referenced_path(case, input_dir, ("paper", "article", "manuscript", "source_pdf"), ".pdf")
    if paper is None and pdfs:
        paper = pdfs[0]
    return {"paper": paper, "template": template, "source_deck": source_deck}


def slide_texts(slide: Any) -> List[str]:
    return [shape.text for shape in slide.shapes if getattr(shape, "has_text_frame", False) and norm(shape.text)]


def inspect_presentation(path: Path) -> Dict[str, Any]:
    prs = Presentation(path)
    return {
        "file": str(path), "sha256": sha(path), "slide_width": prs.slide_width, "slide_height": prs.slide_height,
        "masters": [{"partname": str(m.part.partname), "layouts": [layout.name for layout in m.slide_layouts]} for m in prs.slide_masters],
        "layouts": [{"index": i, "name": layout.name, "partname": str(layout.part.partname), "placeholders": [{"name": p.name, "type": str(p.placeholder_format.type), "index": p.placeholder_format.idx} for p in layout.placeholders]} for i, layout in enumerate(prs.slide_layouts)],
        "slides": [{"number": i, "layout": slide.slide_layout.name, "layout_partname": str(slide.slide_layout.part.partname), "text": slide_texts(slide), "notes": norm(slide.notes_slide.notes_text_frame.text), "shape_count": len(slide.shapes)} for i, slide in enumerate(prs.slides, 1)],
    }


def extract_pdf(path: Path, work_dir: Path) -> Dict[str, Any]:
    doc = pymupdf.open(path)
    asset_dir = work_dir / "assets"
    text_dir = work_dir / "source_text"
    asset_dir.mkdir(parents=True, exist_ok=True)
    text_dir.mkdir(parents=True, exist_ok=True)
    pages = []
    markdown = [f"# Extracted source: {path.name}", "", "Text extraction preserves page boundaries; layout reading still requires the original PDF."]
    for index, page in enumerate(doc, 1):
        text = page.get_text("text", sort=True)
        pages.append({"page": index, "text": text, "width": page.rect.width, "height": page.rect.height, "images": []})
        markdown += ["", f"## Page {index}", "", text]
        for image_index, image in enumerate(page.get_images(full=True), 1):
            xref = image[0]
            try:
                extracted = doc.extract_image(xref)
                ext = extracted.get("ext", "png")
                asset = asset_dir / f"{path.stem}_p{index:03d}_img{image_index:02d}.{ext}"
                asset.write_bytes(extracted["image"])
                rects = page.get_image_rects(xref)
                bbox = None
                if rects:
                    bbox = [rects[0].x0, rects[0].y0, rects[0].x1, rects[0].y1]
                pages[-1]["images"].append({"path": str(asset), "xref": xref, "bbox_points": bbox, "width": extracted.get("width"), "height": extracted.get("height")})
            except Exception as exc:
                pages[-1]["images"].append({"xref": xref, "error": f"{type(exc).__name__}: {exc}"})
    write_text(text_dir / f"{path.stem}.md", "\n".join(markdown))
    title = norm(doc.metadata.get("title")) if doc.metadata else ""
    doc.close()
    return {"file": str(path), "sha256": sha(path), "title": title, "pages": pages}


def source_sentence_pages(source: Dict[str, Any]) -> Iterable[Tuple[int, str]]:
    for page in source.get("pages", []):
        text = norm(page.get("text"))
        # Keep full sentences; do not synthesize or round scientific values.
        sentences = [norm(s) for s in re.split(r"(?<=[.!?。！？])\s+", text) if len(norm(s)) > 25]
        for sentence in sentences:
            yield page["page"], sentence


def requested_slide_count(case: Dict[str, Any], default: int = 8) -> Tuple[int, bool]:
    for key, _, value in walk_case(case):
        normalized = key.lower().replace("-", "_")
        if normalized in {"slide_count", "num_slides", "n_slides", "exact_slide_count", "required_slide_count", "number_of_slides", "max_slides", "slide_limit"}:
            if isinstance(value, bool):
                continue
            try:
                count = int(value)
                if 1 <= count <= 50:
                    return count, normalized in {"slide_count", "num_slides", "n_slides", "exact_slide_count", "required_slide_count", "number_of_slides"}
            except (TypeError, ValueError):
                pass
    return default, False


def audit_slide_count(case: Dict[str, Any], plan: Dict[str, Any], actual: int) -> Dict[str, Any]:
    requirements: Dict[str, Any] = {}
    errors: List[str] = []
    planned = plan.get("slide_count")
    if planned is not None:
        requirements["plan_slide_count"] = planned
        try:
            if int(planned) != actual:
                errors.append(f"plan declares {planned} slides but PPTX contains {actual}")
        except (TypeError, ValueError):
            errors.append("plan slide_count is not an integer")
    for key, _, value in walk_case(case):
        normalized = key.lower().replace("-", "_")
        if normalized not in {"slide_count", "num_slides", "n_slides", "exact_slide_count", "required_slide_count", "number_of_slides", "max_slides", "slide_limit"} or isinstance(value, bool):
            continue
        try:
            required = int(value)
        except (TypeError, ValueError):
            continue
        requirements[normalized] = required
        if normalized in {"max_slides", "slide_limit"}:
            if actual > required:
                errors.append(f"PPTX contains {actual} slides, exceeding {normalized}={required}")
        elif actual != required:
            errors.append(f"PPTX contains {actual} slides, required exactly {required}")
        break
    return {"required": requirements, "measured": actual, "pass": not errors, "errors": errors}


def fallback_paper_plan(case: Dict[str, Any], source: Dict[str, Any] | None, source_path: Path | None, mode: str) -> Dict[str, Any]:
    count, exact = requested_slide_count(case)
    source_name = source_path.name if source_path else "input_material"
    pairs = list(source_sentence_pages(source or {}))
    title = (source or {}).get("title") or str(case.get("title") or case.get("paper_title") or "Evidence-based academic presentation")
    slides: List[Dict[str, Any]] = []
    roles = ["title", "problem", "method"] + ["result"] * max(0, count - 5) + ["limitation", "conclusion"]
    for index in range(count):
        role = roles[index] if index < len(roles) else "result"
        if pairs:
            evidence_page, quote = pairs[min(len(pairs) - 1, int(index * len(pairs) / count))]
        else:
            evidence_page, quote = 1, title
        if index == 0:
            slide_title = title
            bullets = [f"Source: {source_name}", "Slide plan requires Agent refinement against the actual paper."]
        else:
            slide_title = {"problem": "Research problem and evidence gap", "method": "Methods and study design", "result": f"Evidence and results {index - 1}", "limitation": "Limitations and uncertainty", "conclusion": "Conclusions bounded by the evidence"}.get(role, role.title())
            start = max(0, min(len(pairs) - 1, int(index * len(pairs) / count)))
            selected = pairs[start:start + 3] or [(evidence_page, quote)]
            bullets = [sentence for _, sentence in selected]
        image = None
        if source and role == "result":
            page_obj = next((p for p in source["pages"] if p["page"] == evidence_page), None)
            valid_images = [
                im for im in (page_obj or {}).get("images", [])
                if im.get("path") and im.get("bbox_points") and int(im.get("width") or 0) >= 128 and int(im.get("height") or 0) >= 128
                and (float(im["bbox_points"][2]) - float(im["bbox_points"][0])) * (float(im["bbox_points"][3]) - float(im["bbox_points"][1])) >= 0.05 * float((page_obj or {}).get("width", 1)) * float((page_obj or {}).get("height", 1))
            ]
            if valid_images:
                image = {"path": valid_images[0]["path"], "caption": f"Source image from {source_name}, page {evidence_page}; verify its figure number and caption."}
        slides.append({
            "number": index + 1, "role": role, "title": slide_title, "claim": slide_title,
            "bullets": bullets, "figure": image,
            "evidence": [{"source": source_name, "page": evidence_page, "locator": f"page {evidence_page}", "quote": quote}],
            "notes": "Explain the cited evidence, conditions and transition to the next claim; replace this fallback note with paper-specific speaker guidance.",
        })
    return {"schema_version": "1.0", "mode": mode, "deck_title": title, "slide_count": count, "exact_slide_count": exact, "slides": slides, "plan_status": "fallback_extractive_plan_requires_agent_review"}


def fallback_deck_plan(deck_info: Dict[str, Any], mode: str) -> Dict[str, Any]:
    slides = []
    for slide in deck_info.get("slides", []):
        texts = slide["text"]
        slides.append({
            "number": slide["number"], "role": "source_slide", "title": texts[0] if texts else f"Slide {slide['number']}",
            "claim": texts[0] if texts else "Source slide", "bullets": texts[1:] or texts[:1],
            "evidence": [{"source": Path(deck_info["file"]).name, "slide": slide["number"], "locator": f"slide {slide['number']}", "quote": " ".join(texts)}],
            "notes": slide.get("notes") or "Explain this source slide without adding unsupported claims.",
        })
    return {"schema_version": "1.0", "mode": mode, "deck_title": "Template-adapted academic presentation", "slide_count": len(slides), "exact_slide_count": True, "slides": slides, "plan_status": "source_deck_plan_requires_agent_review"}


def run_prepare(mode: str, input_dir: Path, work_dir: Path, out_dir: Path) -> int:
    case = read_json(input_dir / "case.json")
    result = init_result(case)
    write_json(out_dir / "result.json", result)
    files = discover_files(input_dir, case, EXTS)
    roles = roles_for_files(case, input_dir, files)
    index: Dict[str, Any] = {"case_id": result["case_id"], "mode": mode, "roles": {k: str(v) if v else None for k, v in roles.items()}, "sources": {}, "assets": []}
    if roles["paper"]:
        source = extract_pdf(roles["paper"], work_dir)
        index["sources"][str(roles["paper"])] = source
        index["assets"] = [im["path"] for p in source["pages"] for im in p["images"] if im.get("path")]
    if roles["source_deck"]:
        index["sources"][str(roles["source_deck"])] = inspect_presentation(roles["source_deck"])
    for text_path in [p for p in files if p.suffix.lower() in {".md", ".txt"}]:
        text = text_path.read_text(encoding="utf-8-sig", errors="replace")
        index["sources"][str(text_path)] = {"file": str(text_path), "sha256": sha(text_path), "pages": [{"page": 1, "text": text, "images": []}]}
    if roles["template"]:
        index["template_structure"] = inspect_presentation(roles["template"])
    write_json(work_dir / "source_index.json", index)
    plan_path = work_dir / "slide_plan.json"
    if not plan_path.exists():
        if mode == "edit" and roles["source_deck"]:
            deck_info = index["sources"][str(roles["source_deck"])]
            plan = {"schema_version": "1.0", "mode": "edit", "source_deck": str(roles["source_deck"]), "edits": case.get("edits") if isinstance(case.get("edits"), list) else [], "plan_status": "add_case_authorized_edits_only"}
        elif mode == "template" and roles["paper"]:
            # A starting deck is a layout/content input, not a substitute for
            # the paper's research question, methods, results and limitations.
            plan = fallback_paper_plan(case, index["sources"].get(str(roles["paper"])), roles["paper"], mode)
            plan["template"] = str(roles["template"]) if roles["template"] else None
            if roles["source_deck"]:
                plan["starting_deck"] = str(roles["source_deck"])
                plan["starting_deck_sha256"] = sha(roles["source_deck"])
        elif mode == "template" and roles["source_deck"]:
            plan = fallback_deck_plan(index["sources"][str(roles["source_deck"])], mode)
            plan["template"] = str(roles["template"]) if roles["template"] else None
        else:
            plan = fallback_paper_plan(case, index["sources"].get(str(roles["paper"])) if roles["paper"] else None, roles["paper"], mode)
            plan["template"] = str(roles["template"]) if roles["template"] else None
        atomic_plan(plan_path, plan)
    print(json.dumps({"status": "prepared", "case_id": result["case_id"], "mode": mode, "files": len(files), "plan": str(plan_path), "plan_review_required": True}, ensure_ascii=False))
    return 0


def remove_all_slides(prs: Presentation) -> None:
    slide_ids = list(prs.slides._sldIdLst)
    for slide_id in slide_ids:
        rel_id = slide_id.rId
        prs.part.drop_rel(rel_id)
        prs.slides._sldIdLst.remove(slide_id)


def choose_layout(prs: Presentation, slide_plan: Dict[str, Any], index: int) -> Any:
    requested = slide_plan.get("layout_index")
    if isinstance(requested, int) and 0 <= requested < len(prs.slide_layouts):
        return prs.slide_layouts[requested]
    role = str(slide_plan.get("role", "")).lower()
    if role in {"title", "section"}:
        for layout in prs.slide_layouts:
            if role in layout.name.lower() and layout.placeholders:
                return layout
    # Prefer a layout with a title and a true body/content placeholder rather
    # than assuming index 1 is suitable in every template.
    for layout in prs.slide_layouts:
        has_title = any(p.placeholder_format.type in {PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE} for p in layout.placeholders)
        has_body = any(p.placeholder_format.type in {PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT} for p in layout.placeholders)
        if has_title and has_body:
            return layout
    if prs.slide_layouts:
        return prs.slide_layouts[min(1, len(prs.slide_layouts) - 1)]
    raise ValueError("The presentation has no usable slide layouts")


def body_placeholder(slide: Any) -> Any | None:
    for shape in slide.placeholders:
        try:
            if shape.placeholder_format.type in {PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT, PP_PLACEHOLDER.SUBTITLE, PP_PLACEHOLDER.CONTENT}:
                return shape
        except Exception:
            continue
    return None


def set_paragraphs(shape: Any, bullets: List[str], font_size: int) -> None:
    frame = shape.text_frame
    frame.clear()
    frame.word_wrap = True
    frame.margin_left = Inches(0.06)
    frame.margin_right = Inches(0.06)
    frame.margin_top = Inches(0.04)
    frame.vertical_anchor = MSO_ANCHOR.TOP
    for index, bullet in enumerate(bullets):
        paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        paragraph.text = str(bullet)
        paragraph.level = 0
        paragraph.space_after = Pt(7)
        paragraph.font.size = Pt(font_size)


def weighted_length(text: str) -> float:
    return sum(1.0 if 0x2E80 <= ord(c) <= 0x9FFF else 0.56 for c in text)


def fit_font_size(bullets: List[str], width: int, height: int, minimum: int = 16) -> Tuple[int, bool, float]:
    width_in, height_in = width / 914400, height / 914400
    for size in (24, 22, 20, 18, minimum):
        chars_per_line = max(5.0, width_in * 72 / (size * 1.05))
        lines = sum(max(1, math.ceil(weighted_length(str(b)) / chars_per_line)) for b in bullets)
        needed = lines * size * 1.2 / 72 + max(0, len(bullets) - 1) * 0.10 + 0.12
        if needed <= height_in:
            return size, True, needed
    size = minimum
    chars_per_line = max(5.0, width_in * 72 / (size * 1.05))
    lines = sum(max(1, math.ceil(weighted_length(str(b)) / chars_per_line)) for b in bullets)
    needed = lines * size * 1.2 / 72 + max(0, len(bullets) - 1) * 0.10 + 0.12
    return size, needed <= height_in + 1e-6, needed


def resolve_asset(reference: Any, input_dir: Path, work_dir: Path, source_index: Dict[str, Any]) -> Path | None:
    if not reference:
        return None
    if isinstance(reference, str):
        reference = {"path": reference}
    if not isinstance(reference, dict):
        return None
    raw = reference.get("path") or reference.get("asset") or reference.get("file")
    page_number = reference.get("source_page") or reference.get("page")
    source_name = reference.get("source") or reference.get("pdf")
    if raw:
        path = Path(str(raw))
        if path.suffix.lower() == ".pdf":
            if not page_number:
                raise ValueError("A PDF figure reference requires source_page/page; the PDF itself is not an image")
            source_name = source_name or str(path)
        else:
            candidates = [path] if path.is_absolute() else [input_dir / path, work_dir / path, work_dir / "assets" / path]
            for candidate in candidates:
                if candidate.is_file():
                    return candidate
    source_entry = None
    source_path = None
    for path_text, entry in source_index.get("sources", {}).items():
        if "pages" in entry and (not source_name or Path(path_text).name == Path(str(source_name)).name):
            source_entry, source_path = entry, Path(path_text)
            break
    if source_entry and page_number:
        page_index = int(page_number) - 1
        if 0 <= page_index < len(source_entry["pages"]):
            doc = pymupdf.open(source_path)
            page = doc[page_index]
            rect = page.rect
            clip = reference.get("clip") or reference.get("bbox_normalized")
            if clip and len(clip) == 4:
                x0, y0, x1, y1 = [float(v) for v in clip]
                if not (0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1):
                    raise ValueError("bbox_normalized/clip must satisfy 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1")
                rect = pymupdf.Rect(page.rect.x0 + x0 * page.rect.width, page.rect.y0 + y0 * page.rect.height, page.rect.x0 + x1 * page.rect.width, page.rect.y0 + y1 * page.rect.height)
            elif reference.get("bbox_points") and len(reference["bbox_points"]) == 4:
                rect = pymupdf.Rect(*[float(v) for v in reference["bbox_points"]])
            target = work_dir / "rendered_assets" / f"{source_path.stem}_p{int(page_number):03d}_{sha(source_path)[:8]}_{len(list((work_dir / 'rendered_assets').glob('*'))) if (work_dir / 'rendered_assets').is_dir() else 0}.png"
            target.parent.mkdir(parents=True, exist_ok=True)
            pix = page.get_pixmap(matrix=pymupdf.Matrix(2, 2), clip=rect, alpha=False)
            pix.save(target)
            doc.close()
            return target
    return None


def add_picture_contain(slide: Any, path: Path, left: int, top: int, width: int, height: int) -> Dict[str, Any]:
    with Image.open(path) as im:
        source_width, source_height = im.size
    if source_width <= 0 or source_height <= 0:
        raise ValueError(f"Invalid image dimensions: {path}")
    scale = min(width / source_width, height / source_height)
    draw_width, draw_height = int(source_width * scale), int(source_height * scale)
    x = int(left + (width - draw_width) / 2)
    y = int(top + (height - draw_height) / 2)
    picture = slide.shapes.add_picture(str(path), x, y, width=draw_width, height=draw_height)
    return {"source": str(path), "source_pixels": [source_width, source_height], "container_emu": [left, top, width, height], "placed_emu": [x, y, draw_width, draw_height], "aspect_ratio_source": source_width / source_height, "aspect_ratio_placed": draw_width / draw_height, "aspect_ratio_preserved": math.isclose(source_width / source_height, draw_width / draw_height, rel_tol=1e-5)}


def evidence_footer(slide: Any, evidence: List[Dict[str, Any]], prs: Presentation) -> None:
    citations = []
    for item in evidence:
        source = Path(str(item.get("source", "source"))).name
        locator = item.get("locator") or (f"p. {item['page']}" if item.get("page") else f"slide {item['slide']}" if item.get("slide") else "source")
        citations.append(f"{source} - {locator}")
    if not citations:
        citations = ["Evidence locator required"]
    box = slide.shapes.add_textbox(Inches(0.55), prs.slide_height - Inches(0.43), prs.slide_width - Inches(1.05), Inches(0.25))
    frame = box.text_frame
    frame.clear()
    p = frame.paragraphs[0]
    p.text = " | ".join(citations)
    p.font.size = Pt(9)
    p.font.color.rgb = RGBColor(85, 85, 85)


def add_slide_number(slide: Any, number: int, total: int, prs: Presentation) -> None:
    box = slide.shapes.add_textbox(prs.slide_width - Inches(0.62), prs.slide_height - Inches(0.43), Inches(0.38), Inches(0.25))
    frame = box.text_frame
    frame.clear()
    paragraph = frame.paragraphs[0]
    paragraph.text = f"{number} / {total}"
    paragraph.alignment = PP_ALIGN.RIGHT
    paragraph.font.size = Pt(9)
    paragraph.font.color.rgb = RGBColor(85, 85, 85)


def boxes_overlap(first: List[int], second: List[int]) -> bool:
    ax, ay, aw, ah = first
    bx, by, bw, bh = second
    width = min(ax + aw, bx + bw) - max(ax, bx)
    height = min(ay + ah, by + bh) - max(ay, by)
    return width > 1000 and height > 1000


def verify_evidence(evidence: Dict[str, Any], source_index: Dict[str, Any]) -> bool:
    quote = norm(evidence.get("quote"))
    if not quote:
        return False
    source_name = Path(str(evidence.get("source", ""))).name
    for path_text, entry in source_index.get("sources", {}).items():
        if source_name and Path(path_text).name != source_name:
            continue
        if "pages" in entry:
            page_number = evidence.get("page")
            pages = [p for p in entry["pages"] if not page_number or p["page"] == int(page_number)]
            if any(quote in norm(p.get("text")) for p in pages):
                return True
        if "slides" in entry:
            slide_number = evidence.get("slide")
            slides = [s for s in entry["slides"] if not slide_number or s["number"] == int(slide_number)]
            if any(quote in norm(" ".join(s.get("text", []))) for s in slides):
                return True
    return False


def build_from_plan(plan: Dict[str, Any], input_dir: Path, work_dir: Path, out_dir: Path, source_index: Dict[str, Any]) -> Tuple[Path, Dict[str, Any], List[Dict[str, Any]]]:
    template_raw = plan.get("template") or source_index.get("roles", {}).get("template")
    template = Path(str(template_raw)) if template_raw else None
    if template and not template.is_absolute():
        template = next((p for p in (input_dir / template, work_dir / template) if p.is_file()), input_dir / template)
    if template_raw and (template is None or not template.is_file()):
        raise FileNotFoundError(f"Explicit target template not found: {template_raw}")
    if template and template.is_file():
        prs = Presentation(template)
        remove_all_slides(prs)
        template_partnames = {str(m.part.partname) for m in prs.slide_masters}
    else:
        prs = Presentation()
        template_partnames = {str(m.part.partname) for m in prs.slide_masters}
    evidence_records = []
    slide_audits = []
    for index, slide_plan in enumerate(plan.get("slides", []), 1):
        layout = choose_layout(prs, slide_plan, index)
        slide = prs.slides.add_slide(layout)
        title = str(slide_plan.get("title") or slide_plan.get("claim") or f"Slide {index}")
        title_shape = slide.shapes.title
        title_inherited = title_shape is not None
        if title_shape is None:
            title_shape = slide.shapes.add_textbox(Inches(0.55), Inches(0.35), prs.slide_width - Inches(1.1), Inches(0.75))
        title_shape.text = title
        title_size = 30 if weighted_length(title) < 42 else 26 if weighted_length(title) < 65 else 22
        for paragraph in title_shape.text_frame.paragraphs:
            paragraph.font.size = Pt(title_size)
        bullets = [str(b) for b in (slide_plan.get("bullets") or [])]
        if slide_plan.get("claim") and norm(slide_plan["claim"]) != norm(title):
            bullets = [str(slide_plan["claim"])] + bullets
        figure = resolve_asset(slide_plan.get("figure"), input_dir, work_dir, source_index)
        body = body_placeholder(slide)
        body_inherited = body is not None
        layout_mode = "text_only"
        figure_box = None
        caption = (slide_plan.get("figure") or {}).get("caption") if isinstance(slide_plan.get("figure"), dict) else None
        if body is None:
            width = int(prs.slide_width * (0.56 if figure else 0.90))
            body = slide.shapes.add_textbox(Inches(0.60), Inches(1.35), width, prs.slide_height - Inches(2.05))
        if figure:
            left = Inches(0.60)
            top = Inches(1.35)
            right = prs.slide_width - Inches(0.55)
            bottom = prs.slide_height - Inches(1.20)
            available_width = int(right - left)
            available_height = int(bottom - top)
            body_width = int(available_width * 0.53)
            gap = Inches(0.22)
            candidate_figure_width = available_width - body_width - gap
            if candidate_figure_width < Inches(2.1) or body_width < Inches(2.6):
                layout_mode = "stacked"
                body.left, body.top, body.width = left, top, available_width
                body.height = int(available_height * 0.43)
                figure_top = top + body.height + gap
                figure_box = [left, figure_top, available_width, max(Inches(0.8), bottom - figure_top - (Inches(0.34) if caption else 0))]
            else:
                layout_mode = "side_by_side"
                body.left, body.top, body.width, body.height = left, top, body_width, available_height - (Inches(0.34) if caption else 0)
                figure_left = left + body_width + gap
                figure_box = [figure_left, top, candidate_figure_width, available_height - (Inches(0.34) if caption else 0)]
        font_size, fits, needed = fit_font_size(bullets, body.width, body.height, int(plan.get("min_body_font_pt", 16)))
        set_paragraphs(body, bullets or ["See cited evidence."], font_size)
        figure_audit = None
        if figure and figure_box:
            left, top, width, height = figure_box
            figure_audit = add_picture_contain(slide, figure, left, top, width, height)
            if caption:
                cap = slide.shapes.add_textbox(left, top + height + Inches(0.03), width, Inches(0.28))
                cap.text_frame.text = str(caption)
                cap.text_frame.paragraphs[0].font.size = Pt(9)
        evidence = slide_plan.get("evidence") or []
        evidence_footer(slide, evidence, prs)
        add_slide_number(slide, index, len(plan.get("slides", [])), prs)
        notes = str(slide_plan.get("notes") or "Discuss the evidence, conditions, limitations, and transition; do not introduce unsupported claims.")
        slide.notes_slide.notes_text_frame.text = notes
        for e in evidence:
            evidence_records.append({"slide": index, **e, "quote_verified": verify_evidence(e, source_index)})
        if not evidence:
            evidence_records.append({"slide": index, "source": None, "quote_verified": False, "error": "missing evidence locator"})
        body_box = [body.left, body.top, body.width, body.height]
        requested_layout = slide_plan.get("layout_index")
        layout_matches_request = not isinstance(requested_layout, int) or slide.slide_layout == prs.slide_layouts[requested_layout]
        regions_disjoint = not figure_box or not boxes_overlap(body_box, figure_box)
        slide_audits.append({
            "slide": index, "role": slide_plan.get("role"), "title": title, "layout": slide.slide_layout.name,
            "layout_partname": str(slide.slide_layout.part.partname), "master_partname": str(slide.slide_layout.slide_master.part.partname),
            "target_master_matched": str(slide.slide_layout.slide_master.part.partname) in template_partnames,
            "layout_matches_request": layout_matches_request, "title_placeholder_inherited": title_inherited,
            "body_placeholder_inherited": body_inherited, "placeholder_fallback_used": not title_inherited or not body_inherited,
            "layout_mode": layout_mode, "body_box_emu": body_box, "figure_container_emu": figure_box,
            "body_figure_regions_disjoint": regions_disjoint, "slide_number_present": True,
            "body_font_pt": font_size, "estimated_body_height_in": needed, "body_box_height_in": body.height / 914400,
            "estimated_text_fits": fits, "notes_present": bool(norm(notes)), "notes_repeat_page_text": norm(notes) == norm(" ".join(slide_texts(slide))),
            "figure": figure_audit, "shape_count": len(slide.shapes),
        })
    target = out_dir / "presentation.pptx"
    out_dir.mkdir(parents=True, exist_ok=True)
    prs.save(target)
    case = read_json(input_dir / "case.json") if (input_dir / "case.json").is_file() else {}
    count_audit = audit_slide_count(case, plan, len(slide_audits))
    all_slides_evidenced = all(any(int(e.get("slide", -1)) == index and e.get("quote_verified") for e in evidence_records) for index in range(1, len(slide_audits) + 1))
    return target, {"template_source": str(template) if template and template.is_file() else None, "template_sha256": sha(template) if template and template.is_file() else None, "slides": slide_audits, "all_target_masters_matched": all(s["target_master_matched"] for s in slide_audits), "all_requested_layouts_matched": all(s["layout_matches_request"] for s in slide_audits), "all_text_estimates_fit": all(s["estimated_text_fits"] for s in slide_audits), "all_layout_regions_disjoint": all(s["body_figure_regions_disjoint"] for s in slide_audits), "all_slide_numbers_present": all(s["slide_number_present"] for s in slide_audits), "all_slides_have_verified_evidence": all_slides_evidenced, "slide_count_contract_met": count_audit["pass"], "slide_count_contract": count_audit}, evidence_records


def shape_by_edit(slide: Any, edit: Dict[str, Any]) -> Any | None:
    shape_id = edit.get("shape_id")
    name = edit.get("shape_name")
    old_text = edit.get("before") if "before" in edit else edit.get("old_text")
    explicit_selector = shape_id is not None or bool(name) or old_text is not None
    if explicit_selector:
        matches = []
        for shape in slide.shapes:
            if shape_id is not None and shape.shape_id != int(shape_id):
                continue
            if name and shape.name != name:
                continue
            if old_text is not None and (not getattr(shape, "has_text_frame", False) or norm(shape.text) != norm(old_text)):
                continue
            matches.append(shape)
        if len(matches) > 1:
            raise ValueError(f"Ambiguous shape selector matches IDs {[shape.shape_id for shape in matches]}")
        return matches[0] if matches else None
    if edit.get("target") == "title" or edit.get("action") == "replace_title":
        return slide.shapes.title
    return body_placeholder(slide)


def shape_semantics(slide: Any) -> List[Dict[str, Any]]:
    records = []
    for shape in slide.shapes:
        records.append({"id": shape.shape_id, "name": shape.name, "type": str(shape.shape_type), "text": shape.text if getattr(shape, "has_text_frame", False) else None, "geometry": [shape.left, shape.top, shape.width, shape.height], "xml_sha256": hashlib.sha256(shape._element.xml.encode("utf-8")).hexdigest()})
    return records


def existing_notes(slide: Any) -> str:
    return norm(slide.notes_slide.notes_text_frame.text) if slide.has_notes_slide else ""


def apply_edit_plan(plan: Dict[str, Any], input_dir: Path, work_dir: Path, out_dir: Path, source_index: Dict[str, Any]) -> Tuple[Path, Dict[str, Any], List[Dict[str, Any]], List[Dict[str, Any]]]:
    source_raw = plan.get("source_deck") or source_index.get("roles", {}).get("source_deck")
    if not source_raw:
        raise ValueError("Edit mode requires the actual starting PPTX")
    source = Path(str(source_raw))
    if not source.is_absolute():
        source = next((p for p in (input_dir / source, work_dir / source) if p.is_file()), input_dir / source)
    if not source.is_file():
        raise ValueError("Edit mode requires the actual starting PPTX")
    prs = Presentation(source)
    before = inspect_presentation(source)
    before_shapes = [shape_semantics(slide) for slide in prs.slides]
    changes = []
    evidence_records = []
    targeted: Dict[int, set[int]] = {}
    edited_slides: set[int] = set()
    picture_edit_slides: set[int] = set()
    for edit in plan.get("edits", []):
        number = int(edit.get("slide") or edit.get("slide_number"))
        if not 1 <= number <= len(prs.slides):
            raise IndexError(f"Edit targets missing slide {number}")
        slide = prs.slides[number - 1]
        edited_slides.add(number)
        action = str(edit.get("action") or "replace_text")
        shape = shape_by_edit(slide, edit) if action in {"replace_title", "replace_text", "replace_bullets", "replace_picture"} else None
        if action in {"insert_picture", "replace_picture"}:
            picture_edit_slides.add(number)
        target_id = shape.shape_id if shape is not None else None
        targeted.setdefault(number, set()).add(target_id) if target_id is not None else None
        if action in {"replace_title", "replace_text", "replace_bullets"}:
            if shape is None or not getattr(shape, "has_text_frame", False):
                raise ValueError(f"No editable text shape for slide {number}")
            new_value = edit.get("after") if edit.get("after") is not None else edit.get("new_text") if edit.get("new_text") is not None else edit.get("text")
            if action == "replace_bullets":
                bullets = edit.get("bullets") or (new_value if isinstance(new_value, list) else [])
                size, fits, _ = fit_font_size([str(b) for b in bullets], shape.width, shape.height)
                set_paragraphs(shape, [str(b) for b in bullets], size)
            else:
                if new_value is None:
                    raise ValueError("Text edit requires after/new_text")
                shape.text = str(new_value)
        elif action in {"insert_picture", "replace_picture"}:
            path = resolve_asset(edit.get("figure") or edit.get("path"), input_dir, work_dir, source_index)
            if path is None:
                raise FileNotFoundError("Picture edit requires a real source image")
            if action == "replace_picture":
                if shape is None:
                    raise ValueError("replace_picture target not found")
                left, top, width, height = shape.left, shape.top, shape.width, shape.height
                shape._element.getparent().remove(shape._element)
            else:
                left = int(edit.get("left_emu", prs.slide_width * 0.58))
                top = int(edit.get("top_emu", prs.slide_height * 0.20))
                width = int(edit.get("width_emu", prs.slide_width * 0.35))
                height = int(edit.get("height_emu", prs.slide_height * 0.55))
            add_picture_contain(slide, path, left, top, width, height)
        elif action == "update_notes":
            slide.notes_slide.notes_text_frame.text = str(edit.get("notes") or edit.get("after") or "")
        else:
            raise ValueError(f"Unsupported non-destructive edit action: {action}")
        evidence = edit.get("evidence") or []
        if not evidence:
            evidence_records.append({"slide": number, "source": None, "quote_verified": False, "error": "edited content lacks evidence locator"})
        for item in evidence:
            evidence_records.append({"slide": number, **item, "quote_verified": verify_evidence(item, source_index)})
        changes.append({"slide": number, "shape_id": target_id, "action": action, "reason": edit.get("reason"), "evidence": evidence, "rollback": f"Restore source deck SHA256 {before['sha256']} or reverse this recorded edit."})
    # Non-target slides and notes are not modified implicitly. Speaker notes for
    # an edited slide must be supplied through an explicit update_notes action.
    target = out_dir / "presentation.pptx"
    out_dir.mkdir(parents=True, exist_ok=True)
    prs.save(target)
    after = inspect_presentation(target)
    after_prs = Presentation(target)
    after_shapes = [shape_semantics(slide) for slide in after_prs.slides]
    diffs = []
    for index, (old, new) in enumerate(zip(before["slides"], after["slides"]), 1):
        old_by_id = {shape["id"]: shape for shape in before_shapes[index - 1]}
        new_by_id = {shape["id"]: shape for shape in after_shapes[index - 1]}
        target_ids = targeted.get(index, set())
        modified_non_targets = [shape_id for shape_id in old_by_id.keys() & new_by_id.keys() if shape_id not in target_ids and old_by_id[shape_id]["xml_sha256"] != new_by_id[shape_id]["xml_sha256"]]
        removed_non_targets = sorted(set(old_by_id) - set(new_by_id) - target_ids)
        added_shapes = sorted(set(new_by_id) - set(old_by_id))
        unexpected_additions = [] if index in picture_edit_slides else added_shapes
        if index not in edited_slides:
            unexpected_additions = added_shapes
        non_target_notes_changed = index not in edited_slides and old.get("notes", "") != new.get("notes", "")
        preserved = not modified_non_targets and not removed_non_targets and not unexpected_additions and not non_target_notes_changed
        diffs.append({"slide": index, "text_changed": old["text"] != new["text"], "before_text": old["text"], "after_text": new["text"], "notes_changed": old.get("notes", "") != new.get("notes", ""), "before_notes": old.get("notes", ""), "after_notes": new.get("notes", ""), "shape_count_before": old["shape_count"], "shape_count_after": new["shape_count"], "targeted_shape_ids": sorted(x for x in target_ids if x is not None), "intended_change": index in edited_slides, "modified_non_target_shape_ids": sorted(modified_non_targets), "removed_non_target_shape_ids": removed_non_targets, "unexpected_added_shape_ids": unexpected_additions, "non_target_notes_changed": non_target_notes_changed, "non_target_content_preserved": preserved})
    source_masters = {str(m.part.partname) for m in prs.slide_masters}
    slide_layout_records = []
    for i, slide in enumerate(prs.slides, 1):
        fit_checks = []
        for shape in slide.shapes:
            if getattr(shape, "has_text_frame", False) and norm(shape.text):
                texts = [norm(p.text) for p in shape.text_frame.paragraphs if norm(p.text)]
                fit_checks.append(fit_font_size(texts, shape.width, shape.height)[1])
        slide_layout_records.append({
            "slide": i, "layout": slide.slide_layout.name, "layout_partname": str(slide.slide_layout.part.partname),
            "master_partname": str(slide.slide_layout.slide_master.part.partname),
            "target_master_matched": str(slide.slide_layout.slide_master.part.partname) in source_masters,
            "estimated_text_fits": all(fit_checks), "notes_present": bool(existing_notes(slide)),
        })
    layout_audit = {"slides": slide_layout_records, "all_target_masters_matched": all(s["target_master_matched"] for s in slide_layout_records), "all_text_estimates_fit": all(s["estimated_text_fits"] for s in slide_layout_records)}
    return target, layout_audit, evidence_records, [{"case_id": source_index.get("case_id"), "source_sha256": before["sha256"], "output_sha256": sha(target), "changes": changes, "slide_diff": diffs, "non_target_policy": "Explicit selectors must match exactly; non-target shape XML and notes are unchanged; no implicit notes are created.", "all_non_target_content_preserved": all(d["non_target_content_preserved"] for d in diffs)}]


def _text_coverage(expected: str, rendered: str) -> float:
    expected_norm, rendered_norm = norm(expected), norm(rendered)
    if not expected_norm:
        return 1.0
    if expected_norm in rendered_norm:
        return 1.0
    match = SequenceMatcher(None, expected_norm, rendered_norm, autojunk=False).find_longest_match()
    return match.size / len(expected_norm)


def audit_rendered_presentation(pptx: Path, pdf: Path, preview_dir: Path) -> Dict[str, Any]:
    """Compare every visible PPTX text shape with its actual rendered PDF page."""
    prs = Presentation(pptx)
    doc = pymupdf.open(pdf)
    preview_dir.mkdir(parents=True, exist_ok=True)
    page_audits = []
    for index, page in enumerate(doc, 1):
        pix = page.get_pixmap(matrix=pymupdf.Matrix(1.5, 1.5), alpha=False)
        pix.save(preview_dir / f"slide_{index:03d}.png")
        rendered_text = norm(page.get_text("text", sort=True))
        expected_shapes = slide_texts(prs.slides[index - 1]) if index <= len(prs.slides) else []
        shape_coverage = [{"text": text, "coverage": _text_coverage(text, rendered_text)} for text in expected_shapes]
        coverage = min((item["coverage"] for item in shape_coverage), default=1.0)
        outside_spans = []
        for block in page.get_text("dict").get("blocks", []):
            for line in block.get("lines", []):
                for span in line.get("spans", []):
                    x0, y0, x1, y1 = span.get("bbox", (0, 0, 0, 0))
                    if x0 < -1 or y0 < -1 or x1 > page.rect.width + 1 or y1 > page.rect.height + 1:
                        outside_spans.append({"text": span.get("text"), "bbox": [x0, y0, x1, y1]})
        page_audits.append({
            "slide": index, "text_coverage": coverage, "shape_coverage": shape_coverage, "rendered_text": rendered_text,
            "outside_page_text_spans": outside_spans, "image_count": len(page.get_images(full=True)),
            "fonts": sorted({item[3] for item in page.get_fonts(full=True)}),
        })
    pages = doc.page_count
    doc.close()
    page_count_ok = pages == len(prs.slides)
    minimum_coverage = min((p["text_coverage"] for p in page_audits), default=0.0)
    all_text_present = page_count_ok and minimum_coverage >= 0.98 and all(not p["outside_page_text_spans"] for p in page_audits)
    return {
        "rendered": True, "renderer": "LibreOffice PDF + PyMuPDF PNG", "pdf": pdf.name,
        "pages": pages, "preview_dir": preview_dir.name, "page_count_matches_pptx": page_count_ok,
        "minimum_rendered_text_coverage": minimum_coverage, "all_rendered_text_present": all_text_present,
        "page_audits": page_audits, "visual_review_required": True,
    }


def render_presentation(pptx: Path, out_dir: Path) -> Dict[str, Any]:
    pdf = out_dir / "presentation.pdf"
    exe = shutil.which("soffice") or shutil.which("libreoffice")
    commands = []
    if exe and not pdf.is_file():
        commands.append([exe, "--headless", "--convert-to", "pdf", "--outdir", str(out_dir), str(pptx)])
    for command in commands:
        proc = subprocess.run(command, capture_output=True, text=True, timeout=180, check=False)
        if proc.returncode != 0:
            return {"rendered": False, "renderer": "LibreOffice", "error": proc.stderr[-1000:] or proc.stdout[-1000:]}
    if not pdf.is_file():
        return {"rendered": False, "renderer": None, "error": "No LibreOffice executable or existing presentation.pdf; PPTX rendering was not performed."}
    try:
        return audit_rendered_presentation(pptx, pdf, out_dir / "previews")
    except Exception as exc:
        return {"rendered": False, "renderer": None, "error": f"PDF/PNG rendering or text audit failed: {type(exc).__name__}: {exc}"}


def finalize_result(mode: str, input_dir: Path, work_dir: Path, out_dir: Path, source_index: Dict[str, Any], artifacts: Dict[str, Path], evidence: List[Dict[str, Any]], layout_audit: Dict[str, Any], render: Dict[str, Any], extra: Dict[str, Any] | None = None) -> Dict[str, Any]:
    case = read_json(input_dir / "case.json")
    result = init_result(case)
    result["mode"] = mode
    mirror_contract_outputs(result, case, out_dir, artifacts)
    result["presentation"] = "presentation.pptx"
    result["evidence_map"] = "evidence_map.json"
    result["sources"] = source_records(discover_files(input_dir, case, EXTS), input_dir)
    result["artifacts"] = {name: str(path.relative_to(out_dir)) for name, path in artifacts.items() if path.is_file() and path != out_dir}
    evidence_ok = bool(evidence) and all(e.get("quote_verified") for e in evidence) and layout_audit.get("all_slides_have_verified_evidence", True)
    structure_ok = layout_audit.get("all_target_masters_matched") and layout_audit.get("all_text_estimates_fit") and layout_audit.get("all_requested_layouts_matched", True) and layout_audit.get("all_layout_regions_disjoint", True) and layout_audit.get("all_slide_numbers_present", True) and layout_audit.get("slide_count_contract_met", True)
    if mode == "edit":
        # Unedited source slides may lack explicit new evidence; every actual edit
        # must have a verified source, while untouched claims stay inherited.
        evidence_ok = all(e.get("quote_verified") for e in evidence)
    render_ok = bool(render.get("rendered")) and bool(render.get("all_rendered_text_present"))
    result["status"] = "success" if evidence_ok and structure_ok and render_ok else "partial"
    if not evidence_ok:
        result["uncertainty"].append("At least one authored/edited slide lacks an exact source quote at the declared locator; verify the evidence map.")
    if not structure_ok:
        result["uncertainty"].append("Template/master or estimated text-fit audit has a failed item.")
    if not render.get("rendered"):
        result["uncertainty"].append(render.get("error", "Real PPTX rendering unavailable"))
    elif not render.get("all_rendered_text_present"):
        result["uncertainty"].append("Rendered PDF page count or visible-text coverage differs from the PPTX; inspect the per-slide render audit.")
    result["change_log"].append(f"Built {mode} presentation from actual inputs; editable PPTX, evidence map, layout audit and rendering status were generated deterministically.")
    if extra:
        result.update(extra)
    write_json(out_dir / "result.json", result)
    return result


def run_build(mode: str, input_dir: Path, work_dir: Path, out_dir: Path, plan_path: Path | None) -> int:
    case = read_json(input_dir / "case.json")
    result = init_result(case)
    write_json(out_dir / "result.json", result)
    source_index_path = work_dir / "source_index.json"
    if not source_index_path.is_file():
        run_prepare(mode, input_dir, work_dir, out_dir)
    source_index = read_json(source_index_path)
    plan_file = plan_path or work_dir / "slide_plan.json"
    plan = read_json(plan_file)
    previous_presentation = out_dir / "presentation.pptx"
    previous_hash = None
    rollback_artifact = None
    if previous_presentation.is_file():
        previous_hash = sha(previous_presentation)
        backup = out_dir / "versions" / f"presentation_{previous_hash[:16]}.pptx"
        backup.parent.mkdir(parents=True, exist_ok=True)
        if not backup.is_file():
            shutil.copy2(previous_presentation, backup)
        rollback_artifact = str(backup.relative_to(out_dir))
    edit_data = None
    result_mode = mode
    if mode == "edit" and "edits" in plan:
        pptx, layout_audit, evidence, edit_data = apply_edit_plan(plan, input_dir, work_dir, out_dir, source_index)
    else:
        pptx, layout_audit, evidence = build_from_plan(plan, input_dir, work_dir, out_dir, source_index)
        if mode == "edit":
            result_mode = "paper"
    source_hashes = {path: entry.get("sha256") for path, entry in source_index.get("sources", {}).items() if entry.get("sha256")}
    if source_index.get("template_structure", {}).get("sha256"):
        source_hashes["target_template"] = source_index["template_structure"]["sha256"]
    version_record = {
        "plan_sha256": sha(plan_file), "presentation_sha256": sha(pptx),
        "previous_presentation_sha256": previous_hash, "rollback_artifact": rollback_artifact,
        "source_sha256": source_hashes,
    }
    write_json(out_dir / "version_record.json", version_record)
    write_json(out_dir / "slide_plan.json", plan)
    write_json(out_dir / "evidence_map.json", {"case_id": source_index.get("case_id"), "evidence": evidence, "verification": "Exact normalized source quote at declared page/slide; semantic adequacy still requires scientific review."})
    write_json(out_dir / "layout_audit.json", layout_audit)
    artifacts: Dict[str, Path] = {"presentation.pptx": pptx, "slide_plan.json": out_dir / "slide_plan.json", "evidence_map.json": out_dir / "evidence_map.json", "layout_audit.json": out_dir / "layout_audit.json", "version_record.json": out_dir / "version_record.json"}
    if edit_data is not None:
        write_json(out_dir / "slide_diff.json", edit_data[0])
        artifacts["slide_diff.json"] = out_dir / "slide_diff.json"
    elif mode == "template" and source_index.get("roles", {}).get("source_deck"):
        source_info = source_index["sources"].get(source_index["roles"]["source_deck"], {})
        output_info = inspect_presentation(pptx)
        diff_records = []
        for index, new_slide in enumerate(output_info.get("slides", []), 1):
            old_slide = source_info.get("slides", [])[index - 1] if index <= len(source_info.get("slides", [])) else {}
            diff_records.append({"slide": index, "before_text": old_slide.get("text", []), "after_text": new_slide.get("text", []), "before_layout": old_slide.get("layout"), "after_layout": new_slide.get("layout"), "text_changed": old_slide.get("text", []) != new_slide.get("text", [])})
        write_json(out_dir / "slide_diff.json", {"template_sha256": layout_audit.get("template_sha256"), "slides": diff_records})
        artifacts["slide_diff.json"] = out_dir / "slide_diff.json"
    render = render_presentation(pptx, out_dir)
    write_json(out_dir / "render_report.json", render)
    artifacts["render_report.json"] = out_dir / "render_report.json"
    if render.get("rendered"):
        artifacts["presentation.pdf"] = out_dir / "presentation.pdf"
    result = finalize_result(result_mode, input_dir, work_dir, out_dir, source_index, artifacts, evidence, layout_audit, render, {"version_record": "version_record.json", "rollback_artifact": rollback_artifact})
    print(json.dumps({"status": result["status"], "case_id": result["case_id"], "mode": result_mode, "slides": len(Presentation(pptx).slides), "rendered": render.get("rendered")}, ensure_ascii=False))
    return 0


def run_validate(mode: str, input_dir: Path, work_dir: Path, out_dir: Path) -> int:
    case = read_json(input_dir / "case.json")
    result = read_json(out_dir / "result.json")
    mode = str(result.get("mode") or mode)
    errors: List[str] = []
    warnings: List[str] = []
    if result.get("case_id") != case.get("case_id", case.get("id", "unknown_case")):
        errors.append("case_id mismatch")
    pptx = out_dir / "presentation.pptx"
    if not pptx.is_file():
        errors.append("editable presentation.pptx missing")
        prs = None
    else:
        prs = Presentation(pptx)
        if not prs.slides:
            errors.append("presentation has no slides")
    layout = read_json(out_dir / "layout_audit.json") if (out_dir / "layout_audit.json").is_file() else {}
    if not layout.get("all_target_masters_matched"):
        errors.append("target master/layout inheritance failed")
    if not layout.get("all_text_estimates_fit"):
        errors.append("estimated text overflow")
    if not layout.get("all_requested_layouts_matched", True):
        errors.append("explicit slide layout selection was not preserved")
    if not layout.get("all_layout_regions_disjoint", True):
        errors.append("body and figure layout regions overlap")
    if not layout.get("all_slide_numbers_present", True):
        errors.append("one or more slides lack page numbers")
    if not layout.get("slide_count_contract_met", True):
        errors.extend(layout.get("slide_count_contract", {}).get("errors") or ["slide-count contract failed"])
    evidence = read_json(out_dir / "evidence_map.json") if (out_dir / "evidence_map.json").is_file() else {}
    if mode != "edit" and not evidence.get("evidence"):
        errors.append("page-level evidence map is empty")
    if mode != "edit" and not layout.get("all_slides_have_verified_evidence", True):
        errors.append("one or more slides lack verified source evidence")
    if any(not e.get("quote_verified") for e in evidence.get("evidence", [])):
        errors.append("evidence quote/locator verification failed")
    edit_diff = read_json(out_dir / "slide_diff.json") if mode == "edit" and (out_dir / "slide_diff.json").is_file() else {}
    edited_slide_numbers = {int(change.get("slide")) for change in edit_diff.get("changes", []) if change.get("slide") is not None}
    if mode == "edit":
        if not edit_diff:
            errors.append("slide_diff.json missing for edit mode")
        elif not edit_diff.get("all_non_target_content_preserved"):
            errors.append("non-target shape XML, shape membership or notes changed")
    if prs is not None:
        for index, slide in enumerate(prs.slides, 1):
            if mode == "edit" and index not in edited_slide_numbers:
                continue
            notes = existing_notes(slide)
            if not notes:
                errors.append(f"slide {index} lacks speaker notes")
            if notes and notes == norm(" ".join(slide_texts(slide))):
                errors.append(f"slide {index} notes merely repeat page text")
    version_path = out_dir / "version_record.json"
    if prs is not None:
        if not version_path.is_file():
            errors.append("version_record.json is missing")
        else:
            version = read_json(version_path)
            if version.get("presentation_sha256") != sha(pptx):
                errors.append("presentation hash differs from version_record.json")
    render = read_json(out_dir / "render_report.json") if (out_dir / "render_report.json").is_file() else {}
    if not render.get("rendered"):
        warnings.append("Real PPTX→PDF/PNG rendering remains incomplete; structural validation does not certify visual rendering.")
    elif prs is not None and render.get("pages") != len(prs.slides):
        errors.append("rendered page count differs from PPTX slide count")
    elif not render.get("all_rendered_text_present"):
        errors.append("rendered visible-text coverage or page-boundary audit failed")
    validation = {"valid": not errors, "errors": errors, "warnings": warnings, "case_id": result.get("case_id"), "rendering_complete": bool(render.get("rendered")), "structural_checks_do_not_certify_science": True}
    write_json(out_dir / "validation.json", validation)
    print(json.dumps(validation, ensure_ascii=False))
    return 0 if not errors else 2


def run_render(mode: str, input_dir: Path, work_dir: Path, out_dir: Path) -> int:
    render = render_presentation(out_dir / "presentation.pptx", out_dir)
    write_json(out_dir / "render_report.json", render)
    result_path = out_dir / "result.json"
    result = read_json(result_path)
    result["uncertainty"] = [u for u in result.get("uncertainty", []) if "render" not in str(u).lower() and "LibreOffice" not in str(u)]
    if not render.get("rendered"):
        result["uncertainty"].append(render.get("error", "Rendering failed"))
        result["status"] = "partial"
    elif not render.get("all_rendered_text_present"):
        result["uncertainty"].append("Rendered PDF page count or visible-text coverage differs from the PPTX.")
        result["status"] = "partial"
    elif not result.get("uncertainty"):
        result["status"] = "success"
        result["artifacts"]["presentation.pdf"] = "presentation.pdf"
    write_json(result_path, result)
    return run_validate(mode, input_dir, work_dir, out_dir)


def dispatch(mode: str, args: Any) -> int:
    try:
        if args.command == "prepare":
            return run_prepare(mode, args.input, args.work, args.out)
        if args.command == "build":
            return run_build(mode, args.input, args.work, args.out, args.plan)
        if args.command == "render":
            return run_render(mode, args.input, args.work, args.out)
        return run_validate(mode, args.input, args.work, args.out)
    except Exception as exc:
        try:
            case = read_json(args.input / "case.json") if (args.input / "case.json").is_file() else {}
            result = init_result(case)
            result["status"] = "failed"
            result["uncertainty"].append(f"{type(exc).__name__}: {exc}")
            write_json(args.out / "result.json", result)
        except Exception:
            pass
        print(json.dumps({"status": "failed", "mode": mode, "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False), file=sys.stderr)
        return 2
