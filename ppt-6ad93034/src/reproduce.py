"""Verify shape-targeted edits on a real synthetic starting deck."""
from __future__ import annotations

import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path

import pymupdf
from pptx import Presentation

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from common_case import read_json, write_json, write_text  # noqa: E402
from workflow import main as workflow  # noqa: E402

BODY = "Control: 42 +/- 4 arbitrary units; nanozyme: 25 +/- 3 arbitrary units; n=6 simulated samples per group."


def make_deck(path: Path) -> None:
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[0])
    slide.shapes.title.text = "Synthetic Nanozyme Study"
    slide.placeholders[1].text = "Demonstration only; no physical experiment was performed."
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    slide.shapes.title.text = "Results"
    slide.placeholders[1].text = BODY
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    slide.shapes.title.text = "Limitations"
    slide.placeholders[1].text = "No physical experiment was performed; do not infer biological efficacy."
    prs.save(path)


def texts(path: Path) -> list[list[str]]:
    return [[shape.text for shape in slide.shapes if getattr(shape, "has_text_frame", False) and shape.text.strip()] for slide in Presentation(path).slides]


def notes(path: Path) -> list[str]:
    return [slide.notes_slide.notes_text_frame.text if slide.has_notes_slide else "" for slide in Presentation(path).slides]


def main() -> int:
    examples = ROOT / "examples"
    results = ROOT / "execution" / "results"
    results.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="ppt_edit_repro_") as tmp:
        base = Path(tmp)
        inp, work, out = base / "input", base / "work", base / "output"
        inp.mkdir()
        make_deck(inp / "starting_deck.pptx")
        shutil.copyfile(examples / "case.json", inp / "case.json")
        source_hash = hashlib.sha256((inp / "starting_deck.pptx").read_bytes()).hexdigest()
        before = texts(inp / "starting_deck.pptx")
        before_notes = notes(inp / "starting_deck.pptx")
        if workflow(["prepare", "--input", str(inp), "--work", str(work), "--out", str(out)]) != 0:
            return 1
        write_json(work / "slide_plan.json", read_json(examples / "slide_plan.json"))
        if workflow(["build", "--input", str(inp), "--work", str(work), "--out", str(out)]) != 0:
            return 1
        first_output_hash = hashlib.sha256((out / "presentation.pptx").read_bytes()).hexdigest()
        if workflow(["build", "--input", str(inp), "--work", str(work), "--out", str(out)]) != 0:
            return 1
        version = read_json(out / "version_record.json")
        rollback_file = out / str(version.get("rollback_artifact") or "missing")
        rollback_ok = version.get("previous_presentation_sha256") == first_output_hash and version.get("presentation_sha256") == hashlib.sha256((out / "presentation.pptx").read_bytes()).hexdigest() and rollback_file.is_file()
        valid_rc = workflow(["validate", "--input", str(inp), "--work", str(work), "--out", str(out)])
        after = texts(out / "presentation.pptx")
        after_notes = notes(out / "presentation.pptx")
        diff = read_json(out / "slide_diff.json")
        evidence = read_json(out / "evidence_map.json")["evidence"]
        render = read_json(out / "render_report.json")
        result = read_json(out / "result.json")
        prs = Presentation(out / "presentation.pptx")
        # Missing evidence must not be silently accepted for a content edit.
        bad_work, bad_out = base / "bad_work", base / "bad_output"
        workflow(["prepare", "--input", str(inp), "--work", str(bad_work), "--out", str(bad_out)])
        write_json(bad_work / "slide_plan.json", {"source_deck": "starting_deck.pptx", "edits": [{"slide": 2, "action": "replace_title", "after": "Unsupported new claim"}]})
        bad_build = workflow(["build", "--input", str(inp), "--work", str(bad_work), "--out", str(bad_out)])
        bad_validate = workflow(["validate", "--input", str(inp), "--work", str(bad_work), "--out", str(bad_out)])
        negative_ok = bad_build == 0 and bad_validate == 2
        missing_shape_work, missing_shape_out = base / "missing_shape_work", base / "missing_shape_output"
        workflow(["prepare", "--input", str(inp), "--work", str(missing_shape_work), "--out", str(missing_shape_out)])
        write_json(missing_shape_work / "slide_plan.json", {"source_deck": "starting_deck.pptx", "edits": [{"slide": 2, "action": "replace_text", "shape_id": 999999, "after": "Must not edit fallback body", "notes": "Unused", "evidence": [{"source": "starting_deck.pptx", "slide": 2, "quote": BODY}]}]})
        missing_shape_rc = workflow(["build", "--input", str(inp), "--work", str(missing_shape_work), "--out", str(missing_shape_out)])
        invalid_selector_ok = missing_shape_rc == 2 and not (missing_shape_out / "presentation.pptx").exists() and read_json(missing_shape_out / "result.json")["status"] == "failed"

        # Generation mode with a real PDF page/vector-figure crop and an exact
        # slide-count contract. All content is synthetic and evidence is quoted.
        gen_inp, gen_work, gen_out = base / "gen_input", base / "gen_work", base / "gen_output"
        gen_inp.mkdir()
        paper = pymupdf.open()
        page_one = paper.new_page(width=612, height=792)
        problem_sentence = "Synthetic study evaluates deterministic presentation generation without physical experiments."
        page_one.insert_text((48, 72), problem_sentence, fontsize=11)
        page_two = paper.new_page(width=612, height=792)
        result_sentence = "Results retain 42 and 25 arbitrary units with n=6 simulated samples."
        page_two.insert_text((48, 72), result_sentence, fontsize=11)
        page_two.draw_rect(pymupdf.Rect(70, 220, 540, 560), color=(0.1, 0.3, 0.6), width=1)
        for index, height in enumerate((160, 95)):
            x0 = 150 + index * 180
            page_two.draw_rect(pymupdf.Rect(x0, 520 - height, x0 + 80, 520), color=(0.1, 0.3, 0.6), fill=(0.3, 0.6, 0.8), width=1)
        paper.set_metadata({"title": "Synthetic Presentation Generation"})
        paper.save(gen_inp / "paper.pdf")
        paper.close()
        template = Presentation()
        template.save(gen_inp / "target_template.pptx")
        write_json(gen_inp / "case.json", {"case_id": "synthetic-ppt-generate-demo", "paper": "paper.pdf", "template_file": "target_template.pptx", "exact_slide_count": True, "slide_count": 2})
        if workflow(["prepare", "--input", str(gen_inp), "--work", str(gen_work), "--out", str(gen_out)]) != 0:
            return 1
        generation_plan = {
            "schema_version": "1.0", "mode": "paper", "template": "target_template.pptx", "slide_count": 2, "exact_slide_count": True,
            "slides": [
                {"role": "title", "title": "Synthetic Presentation Generation", "bullets": [problem_sentence], "evidence": [{"source": "paper.pdf", "page": 1, "locator": "page 1", "quote": problem_sentence}], "notes": "Define the software-only scope and do not imply a physical experiment."},
                {"role": "result", "title": "Results retain 42 and 25 arbitrary units", "bullets": [result_sentence], "figure": {"path": "paper.pdf", "page": 2, "bbox_normalized": [0.05, 0.24, 0.95, 0.75], "caption": "Synthetic vector source figure, page 2."}, "evidence": [{"source": "paper.pdf", "page": 2, "locator": "page 2", "quote": result_sentence}], "notes": "Explain the two arbitrary-unit values and their simulated provenance."},
            ],
        }
        write_json(gen_work / "slide_plan.json", generation_plan)
        generation_build = workflow(["build", "--input", str(gen_inp), "--work", str(gen_work), "--out", str(gen_out)])
        generation_validate = workflow(["validate", "--input", str(gen_inp), "--work", str(gen_work), "--out", str(gen_out)])
        generation_layout = read_json(gen_out / "layout_audit.json")
        generation_version = read_json(gen_out / "version_record.json")
        generation_prs = Presentation(gen_out / "presentation.pptx")
        generation_ok = generation_build == 0 and generation_validate == 0 and len(generation_prs.slides) == 2 and generation_layout.get("slide_count_contract_met") is True and generation_layout.get("all_slides_have_verified_evidence") is True and (generation_layout["slides"][1].get("figure") or {}).get("aspect_ratio_preserved") is True and generation_version.get("presentation_sha256") == hashlib.sha256((gen_out / "presentation.pptx").read_bytes()).hexdigest()
        metrics = {
            "synthetic_demo": True, "source_unchanged": hashlib.sha256((inp / "starting_deck.pptx").read_bytes()).hexdigest() == source_hash,
            "slide_count_preserved": len(prs.slides) == 3, "only_slide_two_text_changed": after[0] == before[0] and after[2] == before[2] and after[1] != before[1],
            "new_values_preserved": "42 +/- 4" in after[1][1] and "25 +/- 3" in after[1][1] and "n=6" in after[1][1],
            "target_notes_updated_non_target_notes_untouched": bool(after_notes[1]) and after_notes[1] != before_notes[1] and after_notes[0] == before_notes[0] and after_notes[2] == before_notes[2],
            "all_edit_evidence_verified": len(evidence) == 3 and all(e["quote_verified"] for e in evidence),
            "diff_records_three_slides": len(diff["slide_diff"]) == 3 and [d["text_changed"] for d in diff["slide_diff"]] == [False, True, False] and [d["notes_changed"] for d in diff["slide_diff"]] == [False, True, False] and diff["all_non_target_content_preserved"],
            "invalid_shape_selector_rejected": invalid_selector_ok,
            "honest_rendering_status": result["status"] == "success" if render.get("rendered") else result["status"] == "partial",
            "rollback_version_verified": rollback_ok,
            "paper_generation_with_pdf_clip": generation_ok,
            "missing_edit_evidence_rejected": negative_ok, "validation_exit": valid_rc,
        }
        metrics["passed"] = all(metrics[k] for k in ("source_unchanged", "slide_count_preserved", "only_slide_two_text_changed", "new_values_preserved", "target_notes_updated_non_target_notes_untouched", "all_edit_evidence_verified", "diff_records_three_slides", "honest_rendering_status", "rollback_version_verified", "paper_generation_with_pdf_clip", "missing_edit_evidence_rejected", "invalid_shape_selector_rejected")) and valid_rc == 0
        for name in ("result.json", "slide_diff.json", "evidence_map.json", "layout_audit.json", "render_report.json", "validation.json", "version_record.json"):
            shutil.copyfile(out / name, results / name)
        shutil.copyfile(gen_out / "layout_audit.json", results / "generation_layout_audit.json")
        shutil.copyfile(gen_out / "version_record.json", results / "generation_version_record.json")
        write_json(results / "metrics.json", metrics)
        write_json(results / "negative_controls.json", {"passed": negative_ok and invalid_selector_ok, "build_exit": bad_build, "validate_exit": bad_validate, "invalid_shape_selector_exit": missing_shape_rc})
    write_text(ROOT / "execution" / "run.txt", "A real three-slide PPTX was edited only on slide 2 with source hash, rollback and whole-deck diff. A separate two-slide synthetic paper workflow rendered a real PDF vector-figure clip and verified exact page count, per-page evidence, template and version hashes.\n")
    print(json.dumps(metrics, ensure_ascii=False))
    return 0 if metrics["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
