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
from pptx import Presentation
from pptx.util import Inches

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from common_case import read_json, write_json, write_text  # noqa: E402
from workflow import main as workflow  # noqa: E402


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
        prs = Presentation(out / "presentation.pptx")
        layout = read_json(out / "layout_audit.json")
        evidence = read_json(out / "evidence_map.json")["evidence"]
        diff = read_json(out / "slide_diff.json")
        render = read_json(out / "render_report.json")
        result = read_json(out / "result.json")
        template_hash = hashlib.sha256((inp / "target_template.pptx").read_bytes()).hexdigest()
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
            "all_page_evidence_verified": len(evidence) == 3 and all(e["quote_verified"] for e in evidence),
            "whole_deck_diff": len(diff["slides"]) == 3,
            "honest_rendering_status": result["status"] == "success" if render.get("rendered") else result["status"] == "partial",
            "missing_template_rejected": negative_ok, "validation_exit": valid_rc,
        }
        metrics["passed"] = all(metrics[k] for k in ("three_adapted_slides", "exact_target_template_hash", "every_slide_target_master", "wide_template_dimensions", "all_text_fit", "figure_aspect_preserved", "all_page_evidence_verified", "whole_deck_diff", "honest_rendering_status", "missing_template_rejected")) and valid_rc == 0
        for name in ("result.json", "slide_diff.json", "evidence_map.json", "layout_audit.json", "render_report.json", "validation.json"):
            shutil.copyfile(out / name, results / name)
        write_json(results / "metrics.json", metrics)
        write_json(results / "negative_controls.json", {"passed": negative_ok, "missing_template_build_exit": bad_build})
    write_text(ROOT / "execution" / "run.txt", "Three source slides were rebuilt on every target-template layout; template hash, masters, fit, aspect ratio, evidence and whole-deck diff were checked.\n")
    print(json.dumps(metrics, ensure_ascii=False))
    return 0 if metrics["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
