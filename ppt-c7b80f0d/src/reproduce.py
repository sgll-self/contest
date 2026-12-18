"""Build a real editable PPTX from a wholly synthetic three-page paper."""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pymupdf
from pptx import Presentation

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from common_case import read_json, write_json, write_text  # noqa: E402
from workflow import main as workflow  # noqa: E402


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
        prs = Presentation(out / "presentation.pptx")
        evidence = read_json(out / "evidence_map.json")["evidence"]
        layout = read_json(out / "layout_audit.json")
        render = read_json(out / "render_report.json")
        result = read_json(out / "result.json")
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
        metrics = {
            "synthetic_demo": True, "editable_pptx_opened": True, "slides": len(prs.slides), "six_slide_story": len(prs.slides) == 6,
            "all_evidence_quotes_verified": len(evidence) == 6 and all(e["quote_verified"] for e in evidence),
            "all_notes_present": all(s.notes_slide.notes_text_frame.text.strip() for s in prs.slides),
            "masters_and_fit_pass": layout["all_target_masters_matched"] and layout["all_text_estimates_fit"],
            "source_figure_aspect_preserved": all(s.get("figure") is None or s["figure"]["aspect_ratio_preserved"] for s in layout["slides"]),
            "real_rendering_completed": render.get("rendered"), "honest_rendering_status": (result["status"] == "success") if render.get("rendered") else (result["status"] == "partial" and bool(result["uncertainty"])),
            "invalid_quote_rejected": negative_ok, "validation_exit": valid_rc,
        }
        metrics["passed"] = all(metrics[k] for k in ("six_slide_story", "all_evidence_quotes_verified", "all_notes_present", "masters_and_fit_pass", "source_figure_aspect_preserved", "honest_rendering_status", "invalid_quote_rejected")) and valid_rc == 0
        for name in ("result.json", "slide_plan.json", "evidence_map.json", "layout_audit.json", "render_report.json", "validation.json"):
            shutil.copyfile(out / name, results / name)
        write_json(results / "metrics.json", metrics)
        write_json(results / "negative_controls.json", {"passed": negative_ok, "build_exit": bad_build, "validate_exit": bad_validate})
    write_text(ROOT / "execution" / "run.txt", "Synthetic PDF -> authored six-slide plan -> real editable PPTX; evidence, notes, template, fit and rendering state checked. Binary PPTX/PDF are not packaged.\n")
    print(json.dumps(metrics, ensure_ascii=False))
    return 0 if metrics["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
