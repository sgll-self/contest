"""Acceptance checks for synthetic paper-to-PPT execution."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main() -> int:
    results = ROOT / "execution" / "results"
    m = json.loads((results / "metrics.json").read_text(encoding="utf-8"))
    evidence = json.loads((results / "evidence_map.json").read_text(encoding="utf-8"))
    layout = json.loads((results / "layout_audit.json").read_text(encoding="utf-8"))
    checks = {
        "six_editable_slides": m["six_slide_story"],
        "page_evidence_verified": m["all_evidence_quotes_verified"] and len(evidence["evidence"]) == 6 and m["missing_page_rejected"] and m["ambiguous_source_rejected"],
        "speaker_notes": m["all_notes_present"],
        "real_template_layouts": layout["all_target_masters_matched"] and m["all_template_body_placeholders_inherited"],
        "text_fit": layout["all_text_estimates_fit"],
        "figure_not_distorted": m["source_figure_aspect_preserved"],
        "honest_rendering": m["honest_rendering_status"],
        "bad_quote_negative_control": m["invalid_quote_rejected"],
        "rollback_artifact_verified": m["rollback_artifact_verified"],
        "real_pdf_page_clip": m["pdf_page_clip_verified"],
        "exact_count_contract": m["boolean_count_not_one"] and m["wrong_count_rejected"],
    }
    passed = all(checks.values())
    print(json.dumps({"passed": passed, "checks": checks}, ensure_ascii=False))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
