"""Acceptance checks for real academic template adaptation."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main() -> int:
    r = ROOT / "execution" / "results"
    m = json.loads((r / "metrics.json").read_text(encoding="utf-8"))
    layout = json.loads((r / "layout_audit.json").read_text(encoding="utf-8"))
    diff = json.loads((r / "slide_diff.json").read_text(encoding="utf-8"))
    checks = {
        "all_slides_adapted": m["three_adapted_slides"] and m["every_slide_target_master"],
        "exact_target_template": m["exact_target_template_hash"] and bool(layout["template_sha256"]),
        "target_dimensions": m["wide_template_dimensions"],
        "readable_fit": m["all_text_fit"],
        "figure_aspect_ratio": m["figure_aspect_preserved"],
        "layout_regions_disjoint": m["layout_regions_disjoint"] and layout["all_layout_regions_disjoint"],
        "slide_numbers_and_placeholders": m["slide_numbers_present"] and m["placeholder_relationships_recorded"],
        "paper_mainline_prioritized": m["paper_mainline_prioritized"],
        "pdf_page_clip_and_slide_count": m["pdf_path_page_clip_rendered"] and m["boolean_exact_flag_not_a_count"] and m["wrong_slide_count_rejected"],
        "rollback_version_verified": m["rollback_version_verified"],
        "every_slide_requires_evidence": m["missing_slide_evidence_rejected"],
        "render_audit_controls": m["render_audit_synthetic_controls"],
        "page_evidence": m["all_page_evidence_verified"],
        "whole_deck_diff": len(diff["slides"]) == 3,
        "honest_rendering": m["honest_rendering_status"],
        "missing_template_negative_control": m["missing_template_rejected"],
    }
    passed = all(checks.values())
    print(json.dumps({"passed": passed, "checks": checks}, ensure_ascii=False))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
