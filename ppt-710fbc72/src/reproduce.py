"""Verify whole-deck migration into a real target template."""
from __future__ import annotations

import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pymupdf
from PIL import Image
from pptx import Presentation
from pptx.util import Inches

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from common_case import read_json, write_json, write_text  # noqa: E402
from workflow import main as workflow  # noqa: E402
from deck_core import audit_rendered_presentation, requested_slide_count, resolve_asset, slide_texts  # noqa: E402


def make_source(path: Path) -> None:
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[0])
    slide.shapes.title.text = "Synthetic Nanozyme Study"
    slide.placeholders[1].text = "Demonstration only; no physical experiment was performed."
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    slide.shapes.title.text = "Results"
    slide.placeholders[1].text = "Control: 42 +/- 4 arbitrary units; nanozyme: 25 +/- 3 arbitrary units; n=6 simulated samples per group."
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    slide.shapes.title.text = "Limitations"
    slide.placeholders[1].text = "No physical experiment was performed; do not infer biological efficacy."
    prs.save(path)


def main() -> int:
    examples = ROOT / "examples"
    results = ROOT / "execution" / "results"
    results.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="ppt_template_repro_") as tmp:
        base = Path(tmp)
        inp, work, out = base / "input", base / "work", base / "output"
        inp.mkdir()
        make_source(inp / "starting_deck.pptx")
        template = Presentation()
        template.slide_width = Inches(13.333333)
        template.slide_height = Inches(7.5)
        template.core_properties.title = "Synthetic Target Template With Wide Master"
        template.save(inp / "target_template.pptx")
        shutil.copyfile(examples / "case.json", inp / "case.json")
        fig, ax = plt.subplots(figsize=(6.4, 4.0), dpi=140)
        ax.bar([0, 1], [42, 25], yerr=[4, 3], capsize=4, color=["#0072B2", "#E69F00"])
        ax.set_xticks([0, 1], ["Control", "Nanozyme"])
        ax.set_ylabel("Arbitrary units")
        fig.tight_layout()
        fig.savefig(inp / "result_chart.png")
        plt.close(fig)
        if workflow(["prepare", "--input", str(inp), "--work", str(work), "--out", str(out)]) != 0:
            return 1
        write_json(work / "slide_plan.json", read_json(examples / "slide_plan.json"))
        if workflow(["build", "--input", str(inp), "--work", str(work), "--out", str(out)]) != 0:
            return 1
        valid_rc = workflow(["validate", "--input", str(inp), "--work", str(work), "--out", str(out)])
        first_presentation_hash = hashlib.sha256((out / "presentation.pptx").read_bytes()).hexdigest()
        if workflow(["build", "--input", str(inp), "--work", str(work), "--out", str(out)]) != 0:
            return 1
        second_valid_rc = workflow(["validate", "--input", str(inp), "--work", str(work), "--out", str(out)])
        version = read_json(out / "version_record.json")
        rollback_file = out / str(version.get("rollback_artifact") or "missing")
        rollback_ok = version.get("previous_presentation_sha256") == first_presentation_hash and version.get("presentation_sha256") == hashlib.sha256((out / "presentation.pptx").read_bytes()).hexdigest() and rollback_file.is_file()
        prs = Presentation(out / "presentation.pptx")
        layout = read_json(out / "layout_audit.json")
        evidence = read_json(out / "evidence_map.json")["evidence"]
        diff = read_json(out / "slide_diff.json")
        render = read_json(out / "render_report.json")
        result = read_json(out / "result.json")
        template_hash = hashlib.sha256((inp / "target_template.pptx").read_bytes()).hexdigest()

        # Paper + starting deck must use the paper for the narrative while
        # retaining the starting deck hash as an adaptation input.
        paper_doc = pymupdf.open()
        paper_page = paper_doc.new_page(width=612, height=792)
        paper_page.insert_text((48, 72), "Synthetic paper mainline. Methods use deterministic fixtures. Results retain 42 and 25 arbitrary units. Limitations exclude biological inference.", fontsize=11)
        paper_doc.set_metadata({"title": "Synthetic Paper Mainline"})
        paper_doc.save(inp / "paper.pdf")
        paper_doc.close()
        paper_case = read_json(inp / "case.json")
        paper_case["paper"] = "paper.pdf"
        write_json(inp / "case.json", paper_case)
        paper_work, paper_out = base / "paper_work", base / "paper_output"
        assert workflow(["prepare", "--input", str(inp), "--work", str(paper_work), "--out", str(paper_out)]) == 0
        paper_plan = read_json(paper_work / "slide_plan.json")
        paper_priority_ok = bool(paper_plan.get("starting_deck_sha256")) and any(e.get("source") == "paper.pdf" for slide in paper_plan["slides"] for e in slide.get("evidence", []))
        paper_case.pop("paper")
        write_json(inp / "case.json", paper_case)
        paper_index = read_json(paper_work / "source_index.json")
        clipped_pdf_asset = resolve_asset({"path": "paper.pdf", "page": 1, "bbox_normalized": [0, 0, 1, 0.5]}, inp, paper_work, paper_index)
        with Image.open(clipped_pdf_asset) as clipped_image:
            pdf_clip_ok = clipped_image.format == "PNG" and clipped_image.width > 100 and 1.50 < clipped_image.width / clipped_image.height < 1.60
        boolean_exact_ok = requested_slide_count({"exact_slide_count": True, "slide_count": 6}) == (6, True)

        # Synthetic unit controls for the PDF comparison function only. These
        # are not represented as real LibreOffice/PowerPoint rendering.
        synthetic_pdf = base / "synthetic_text_audit.pdf"
        doc = pymupdf.open()
        for slide in prs.slides:
            page = doc.new_page(width=prs.slide_width / 12700, height=prs.slide_height / 12700)
            y = 24
            for text in slide_texts(slide):
                page.insert_textbox(pymupdf.Rect(20, y, page.rect.width - 20, y + 55), text, fontsize=8)
                y += 58
        doc.save(synthetic_pdf)
        render_audit_ok = audit_rendered_presentation(out / "presentation.pptx", synthetic_pdf, base / "audit_previews")
        truncated_pdf = base / "synthetic_truncated_audit.pdf"
        truncated = pymupdf.open(synthetic_pdf)
        truncated.delete_pages([i for i in range(1, truncated.page_count)])
        truncated.save(truncated_pdf)
        truncated.close()
        doc.close()
        render_audit_bad = audit_rendered_presentation(out / "presentation.pptx", truncated_pdf, base / "bad_audit_previews")
        render_audit_controls = bool(render_audit_ok["all_rendered_text_present"] and not render_audit_bad["all_rendered_text_present"] and not render_audit_bad["page_count_matches_pptx"])
        if not render_audit_controls:
            print(json.dumps({"render_audit_positive": render_audit_ok["page_audits"], "render_audit_negative_pages": render_audit_bad["pages"]}, ensure_ascii=False))

        count_work, count_out = base / "count_work", base / "count_output"
        workflow(["prepare", "--input", str(inp), "--work", str(count_work), "--out", str(count_out)])
        count_plan = read_json(examples / "slide_plan.json")
        count_plan["slide_count"] = 2
        write_json(count_work / "slide_plan.json", count_plan)
        count_build = workflow(["build", "--input", str(inp), "--work", str(count_work), "--out", str(count_out)])
        count_validate = workflow(["validate", "--input", str(inp), "--work", str(count_work), "--out", str(count_out)])
        count_layout = read_json(count_out / "layout_audit.json")
        count_negative_ok = count_build == 0 and count_validate == 2 and count_layout.get("slide_count_contract_met") is False

        evidence_work, evidence_out = base / "missing_evidence_work", base / "missing_evidence_output"
        workflow(["prepare", "--input", str(inp), "--work", str(evidence_work), "--out", str(evidence_out)])
        missing_evidence_plan = read_json(examples / "slide_plan.json")
        missing_evidence_plan["slides"][1]["evidence"] = []
        write_json(evidence_work / "slide_plan.json", missing_evidence_plan)
        missing_evidence_build = workflow(["build", "--input", str(inp), "--work", str(evidence_work), "--out", str(evidence_out)])
        missing_evidence_validate = workflow(["validate", "--input", str(inp), "--work", str(evidence_work), "--out", str(evidence_out)])
        missing_evidence_layout = read_json(evidence_out / "layout_audit.json")
        missing_evidence_ok = missing_evidence_build == 0 and missing_evidence_validate == 2 and missing_evidence_layout.get("all_slides_have_verified_evidence") is False

        # An explicitly named but absent template must fail, never fall back.
        bad_work, bad_out = base / "bad_work", base / "bad_output"
        workflow(["prepare", "--input", str(inp), "--work", str(bad_work), "--out", str(bad_out)])
        bad_plan = read_json(examples / "slide_plan.json")
        bad_plan["template"] = "missing_template.pptx"
        write_json(bad_work / "slide_plan.json", bad_plan)
        bad_build = workflow(["build", "--input", str(inp), "--work", str(bad_work), "--out", str(bad_out)])
        bad_result = read_json(bad_out / "result.json")
        negative_ok = bad_build == 2 and bad_result["status"] == "failed"
        figure_checks = [s["figure"] for s in layout["slides"] if s.get("figure")]
        metrics = {
            "synthetic_demo": True, "three_adapted_slides": len(prs.slides) == 3,
            "exact_target_template_hash": layout.get("template_sha256") == template_hash,
            "every_slide_target_master": layout["all_target_masters_matched"] and len(layout["slides"]) == 3,
            "wide_template_dimensions": prs.slide_width == template.slide_width and prs.slide_height == template.slide_height,
            "all_text_fit": layout["all_text_estimates_fit"], "figure_aspect_preserved": len(figure_checks) == 1 and figure_checks[0]["aspect_ratio_preserved"],
            "layout_regions_disjoint": layout.get("all_layout_regions_disjoint") is True,
            "slide_numbers_present": layout.get("all_slide_numbers_present") is True,
            "placeholder_relationships_recorded": all("title_placeholder_inherited" in s and "body_placeholder_inherited" in s and "layout_matches_request" in s for s in layout["slides"]),
            "paper_mainline_prioritized": paper_priority_ok,
            "pdf_path_page_clip_rendered": pdf_clip_ok,
            "boolean_exact_flag_not_a_count": boolean_exact_ok,
            "rollback_version_verified": rollback_ok,
            "wrong_slide_count_rejected": count_negative_ok,
            "missing_slide_evidence_rejected": missing_evidence_ok,
            "render_audit_synthetic_controls": render_audit_controls,
            "render_audit_positive_min_coverage": render_audit_ok["minimum_rendered_text_coverage"],
            "render_audit_positive_all_text": render_audit_ok["all_rendered_text_present"],
            "render_audit_truncated_rejected": not render_audit_bad["all_rendered_text_present"],
            "all_page_evidence_verified": len(evidence) == 3 and all(e["quote_verified"] for e in evidence),
            "whole_deck_diff": len(diff["slides"]) == 3,
            "honest_rendering_status": result["status"] == "success" if render.get("rendered") else result["status"] == "partial",
            "missing_template_rejected": negative_ok, "validation_exit": valid_rc,
        }
        metrics["passed"] = all(metrics[k] for k in ("three_adapted_slides", "exact_target_template_hash", "every_slide_target_master", "wide_template_dimensions", "all_text_fit", "figure_aspect_preserved", "layout_regions_disjoint", "slide_numbers_present", "placeholder_relationships_recorded", "paper_mainline_prioritized", "pdf_path_page_clip_rendered", "boolean_exact_flag_not_a_count", "rollback_version_verified", "wrong_slide_count_rejected", "missing_slide_evidence_rejected", "render_audit_synthetic_controls", "all_page_evidence_verified", "whole_deck_diff", "honest_rendering_status", "missing_template_rejected")) and valid_rc == 0 and second_valid_rc == 0
        for name in ("result.json", "slide_diff.json", "evidence_map.json", "layout_audit.json", "render_report.json", "validation.json", "version_record.json"):
            shutil.copyfile(out / name, results / name)
        write_json(results / "metrics.json", metrics)
        write_json(results / "negative_controls.json", {"passed": negative_ok and count_negative_ok and missing_evidence_ok, "missing_template_build_exit": bad_build, "wrong_slide_count_validate_exit": count_validate, "missing_slide_evidence_validate_exit": missing_evidence_validate})
    write_text(ROOT / "execution" / "run.txt", "Three source slides rebuilt on the target master; template hash, placeholders, page numbers, disjoint figure regions, evidence and whole-deck diff checked. Paper-priority and synthetic render-audit positive/negative controls included; no real Office renderer available locally.\n")
    print(json.dumps(metrics, ensure_ascii=False))
    return 0 if metrics["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
