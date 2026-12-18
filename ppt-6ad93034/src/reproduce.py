"""Verify shape-targeted edits on a real synthetic starting deck."""
from __future__ import annotations

import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path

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
        if workflow(["prepare", "--input", str(inp), "--work", str(work), "--out", str(out)]) != 0:
            return 1
        write_json(work / "slide_plan.json", read_json(examples / "slide_plan.json"))
        if workflow(["build", "--input", str(inp), "--work", str(work), "--out", str(out)]) != 0:
            return 1
        valid_rc = workflow(["validate", "--input", str(inp), "--work", str(work), "--out", str(out)])
        after = texts(out / "presentation.pptx")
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
        metrics = {
            "synthetic_demo": True, "source_unchanged": hashlib.sha256((inp / "starting_deck.pptx").read_bytes()).hexdigest() == source_hash,
            "slide_count_preserved": len(prs.slides) == 3, "only_slide_two_text_changed": after[0] == before[0] and after[2] == before[2] and after[1] != before[1],
            "new_values_preserved": "42 +/- 4" in after[1][1] and "25 +/- 3" in after[1][1] and "n=6" in after[1][1],
            "all_notes_present": all(s.notes_slide.notes_text_frame.text.strip() for s in prs.slides),
            "all_edit_evidence_verified": len(evidence) == 3 and all(e["quote_verified"] for e in evidence),
            "diff_records_three_slides": len(diff["slide_diff"]) == 3 and [d["text_changed"] for d in diff["slide_diff"]] == [False, True, False],
            "honest_rendering_status": result["status"] == "success" if render.get("rendered") else result["status"] == "partial",
            "missing_edit_evidence_rejected": negative_ok, "validation_exit": valid_rc,
        }
        metrics["passed"] = all(metrics[k] for k in ("source_unchanged", "slide_count_preserved", "only_slide_two_text_changed", "new_values_preserved", "all_notes_present", "all_edit_evidence_verified", "diff_records_three_slides", "honest_rendering_status", "missing_edit_evidence_rejected")) and valid_rc == 0
        for name in ("result.json", "slide_diff.json", "evidence_map.json", "layout_audit.json", "render_report.json", "validation.json"):
            shutil.copyfile(out / name, results / name)
        write_json(results / "metrics.json", metrics)
        write_json(results / "negative_controls.json", {"passed": negative_ok, "build_exit": bad_build, "validate_exit": bad_validate})
    write_text(ROOT / "execution" / "run.txt", "A real three-slide PPTX was edited only on slide 2; source hash, non-target text, notes, evidence and rollback diff were checked.\n")
    print(json.dumps(metrics, ensure_ascii=False))
    return 0 if metrics["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
