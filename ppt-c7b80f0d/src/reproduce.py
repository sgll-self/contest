"""Build a real editable PPTX from a wholly synthetic three-page paper."""
from __future__ import annotations

import json
import hashlib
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

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from common_case import read_json, write_json, write_text  # noqa: E402
from workflow import main as workflow  # noqa: E402
from deck_core import requested_slide_count, resolve_asset, verify_evidence  # noqa: E402


def make_inputs(examples: Path, inp: Path) -> None:
    inp.mkdir()
    shutil.copyfile(examples / "case.json", inp / "case.json")
    pages = read_json(examples / "paper_pages.json")["pages"]
    doc = pymupdf.open()
    for item in pages:
        page = doc.new_page(width=595, height=842)
        text = item["title"] + "\n\n" + "\n\n".join(item["lines"])
        remaining = page.insert_textbox(pymupdf.Rect(45, 45, 550, 795), text, fontsize=12, fontname="helv", lineheight=1.35)
        if remaining < 0:
            raise RuntimeError("Synthetic PDF text did not fit")
    doc.save(inp / "paper.pdf")
    doc.close()
    prs = Presentation()
    prs.core_properties.title = "Synthetic academic template"
    prs.save(inp / "template.pptx")
    fig, ax = plt.subplots(figsize=(5.2, 3.2), dpi=150)
    ax.bar([0, 1], [42, 25], yerr=[4, 3], capsize=4, color=["#0072B2", "#E69F00"])
    ax.set_xticks([0, 1], ["Control", "Nanozyme"])
    ax.set_ylabel("Oxidative stress (arbitrary units)")
    ax.set_title("Synthetic observations; mean +/- SD")
    fig.tight_layout()
    fig.savefig(inp / "result_chart.png")
    plt.close(fig)


def main() -> int:
    examples = ROOT / "examples"
    results = ROOT / "execution" / "results"
    results.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="paper_ppt_repro_") as tmp:
        base = Path(tmp)
        inp, work, out = base / "input", base / "work", base / "output"
        make_inputs(examples, inp)
        if workflow(["prepare", "--input", str(inp), "--work", str(work), "--out", str(out)]) != 0:
            return 1
        plan = read_json(examples / "slide_plan.json")
        write_json(work / "slide_plan.json", plan)
        if workflow(["build", "--input", str(inp), "--work", str(work), "--out", str(out)]) != 0:
            return 1
        valid_rc = workflow(["validate", "--input", str(inp), "--work", str(work), "--out", str(out)])
        first_hash = hashlib.sha256((out / "presentation.pptx").read_bytes()).hexdigest()
        second_build = workflow(["build", "--input", str(inp), "--work", str(work), "--out", str(out)])
        second_valid = workflow(["validate", "--input", str(inp), "--work", str(work), "--out", str(out)])
        version = read_json(out / "version_record.json")
        rollback_ok = second_build == 0 and second_valid == 0 and version["previous_presentation_sha256"] == first_hash and version["rollback_artifact"] and (out / version["rollback_artifact"]).is_file() and hashlib.sha256((out / version["rollback_artifact"]).read_bytes()).hexdigest() == first_hash and version["presentation_sha256"] == hashlib.sha256((out / "presentation.pptx").read_bytes()).hexdigest()
        prs = Presentation(out / "presentation.pptx")
        evidence = read_json(out / "evidence_map.json")["evidence"]
        layout = read_json(out / "layout_audit.json")
        render = read_json(out / "render_report.json")
        result = read_json(out / "result.json")
        pdf_clip_path = resolve_asset({"path": "paper.pdf", "page": 2, "bbox_normalized": [0.0, 0.0, 1.0, 0.5]}, inp, work, read_json(work / "source_index.json"))
        with Image.open(pdf_clip_path) as clip:
            pdf_clip_ok = clip.format == "PNG" and clip.width >= 2 * 595 and 1.35 <= clip.width / clip.height <= 1.48
        boolean_count_ok = requested_slide_count({"exact_slide_count": True}, 6)[0] == 6
        bad_work, bad_out = base / "bad_work", base / "bad_output"
        workflow(["prepare", "--input", str(inp), "--work", str(bad_work), "--out", str(bad_out)])
        bad_plan = dict(plan)
        bad_plan["slides"] = [dict(s) for s in plan["slides"]]
        bad_plan["slides"][0] = dict(bad_plan["slides"][0])
        bad_plan["slides"][0]["evidence"] = [{"source": "paper.pdf", "page": 1, "quote": "This sentence is not in the source paper."}]
        write_json(bad_work / "slide_plan.json", bad_plan)
        bad_build = workflow(["build", "--input", str(inp), "--work", str(bad_work), "--out", str(bad_out)])
        bad_validate = workflow(["validate", "--input", str(inp), "--work", str(bad_work), "--out", str(bad_out)])
        negative_ok = bad_build == 0 and bad_validate == 2
        wrong_work, wrong_out = base / "wrong_work", base / "wrong_output"
        workflow(["prepare", "--input", str(inp), "--work", str(wrong_work), "--out", str(wrong_out)])
        wrong_plan = dict(plan)
        wrong_plan["slide_count"] = 5
        write_json(wrong_work / "slide_plan.json", wrong_plan)
        wrong_build = workflow(["build", "--input", str(inp), "--work", str(wrong_work), "--out", str(wrong_out)])
        wrong_validate = workflow(["validate", "--input", str(inp), "--work", str(wrong_work), "--out", str(wrong_out)])
        wrong_count_ok = wrong_build == 0 and wrong_validate == 2 and any("declares 5 slides" in error or "slide count mismatch" in error for error in read_json(wrong_out / "validation.json")["errors"])
        missing_page_work, missing_page_out = base / "missing_page_work", base / "missing_page_output"
        workflow(["prepare", "--input", str(inp), "--work", str(missing_page_work), "--out", str(missing_page_out)])
        missing_page_plan = dict(plan)
        missing_page_plan["slides"] = [dict(s) for s in plan["slides"]]
        missing_page_plan["slides"][0] = dict(missing_page_plan["slides"][0])
        missing_page_plan["slides"][0]["evidence"] = [dict(plan["slides"][0]["evidence"][0])]
        missing_page_plan["slides"][0]["evidence"][0].pop("page", None)
        write_json(missing_page_work / "slide_plan.json", missing_page_plan)
        missing_page_build = workflow(["build", "--input", str(inp), "--work", str(missing_page_work), "--out", str(missing_page_out)])
        missing_page_validate = workflow(["validate", "--input", str(inp), "--work", str(missing_page_work), "--out", str(missing_page_out)])
        missing_page_ok = missing_page_build == 0 and missing_page_validate == 2 and not read_json(missing_page_out / "evidence_map.json")["evidence"][0]["quote_verified"]
        ambiguous_source_ok = not verify_evidence({"source": "paper.pdf", "page": 1, "quote": "same quote"}, {"sources": {"a/paper.pdf": {"pages": [{"page": 1, "text": "same quote"}]}, "b/paper.pdf": {"pages": [{"page": 1, "text": "same quote"}]}}})
        metrics = {
            "synthetic_demo": True, "editable_pptx_opened": True, "slides": len(prs.slides), "six_slide_story": len(prs.slides) == 6,
            "all_evidence_quotes_verified": len(evidence) == 6 and all(e["quote_verified"] for e in evidence),
            "all_notes_present": all(s.notes_slide.notes_text_frame.text.strip() for s in prs.slides),
            "masters_and_fit_pass": layout["all_target_masters_matched"] and layout["all_text_estimates_fit"],
            "all_template_body_placeholders_inherited": all(s["body_placeholder_inherited"] and not s["placeholder_fallback_used"] for s in layout["slides"]),
            "source_figure_aspect_preserved": all(s.get("figure") is None or s["figure"]["aspect_ratio_preserved"] for s in layout["slides"]),
            "real_rendering_completed": render.get("rendered"), "honest_rendering_status": (result["status"] == "success") if render.get("rendered") else (result["status"] == "partial" and bool(result["uncertainty"])),
            "invalid_quote_rejected": negative_ok, "validation_exit": valid_rc,
            "rollback_artifact_verified": rollback_ok, "pdf_page_clip_verified": pdf_clip_ok, "boolean_count_not_one": boolean_count_ok, "wrong_count_rejected": wrong_count_ok,
            "missing_page_rejected": missing_page_ok, "ambiguous_source_rejected": ambiguous_source_ok,
        }
        metrics["passed"] = all(metrics[k] for k in ("six_slide_story", "all_evidence_quotes_verified", "all_notes_present", "masters_and_fit_pass", "all_template_body_placeholders_inherited", "source_figure_aspect_preserved", "honest_rendering_status", "invalid_quote_rejected", "rollback_artifact_verified", "pdf_page_clip_verified", "boolean_count_not_one", "wrong_count_rejected", "missing_page_rejected", "ambiguous_source_rejected")) and valid_rc == 0
        for name in ("result.json", "slide_plan.json", "evidence_map.json", "layout_audit.json", "render_report.json", "validation.json", "version_record.json"):
            shutil.copyfile(out / name, results / name)
        write_json(results / "metrics.json", metrics)
        write_json(results / "negative_controls.json", {"passed": negative_ok and wrong_count_ok and missing_page_ok and ambiguous_source_ok, "build_exit": bad_build, "validate_exit": bad_validate, "wrong_count_build_exit": wrong_build, "wrong_count_validate_exit": wrong_validate, "missing_page_build_exit": missing_page_build, "missing_page_validate_exit": missing_page_validate, "ambiguous_source_rejected": ambiguous_source_ok})
    write_text(ROOT / "execution" / "run.txt", "Synthetic PDF -> authored six-slide plan -> real editable PPTX; evidence, notes, template, fit and rendering state checked. Binary PPTX/PDF are not packaged.\n")
    print(json.dumps(metrics, ensure_ascii=False))
    return 0 if metrics["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
