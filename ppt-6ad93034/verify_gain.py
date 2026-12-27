"""Acceptance checks for non-destructive academic PPT editing."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main() -> int:
    r = ROOT / "execution" / "results"
    m = json.loads((r / "metrics.json").read_text(encoding="utf-8"))
    d = json.loads((r / "slide_diff.json").read_text(encoding="utf-8"))
    checks = {
        "original_deck_unchanged": m["source_unchanged"],
        "non_target_slides_unchanged": m["only_slide_two_text_changed"],
        "scientific_values_preserved": m["new_values_preserved"],
        "notes_present": m["target_notes_updated_non_target_notes_untouched"],
        "non_target_xml_and_notes_preserved": d["all_non_target_content_preserved"],
        "invalid_shape_selector_rejected": m["invalid_shape_selector_rejected"],
        "edit_evidence_verified": m["all_edit_evidence_verified"],
        "rollback_hash_recorded": bool(d["source_sha256"]) and bool(d["output_sha256"]) and m["rollback_version_verified"],
        "paper_generation_with_pdf_clip": m["paper_generation_with_pdf_clip"],
        "whole_deck_diff": m["diff_records_three_slides"],
        "honest_rendering": m["honest_rendering_status"],
        "missing_evidence_negative_control": m["missing_edit_evidence_rejected"],
    }
    passed = all(checks.values())
    print(json.dumps({"passed": passed, "checks": checks}, ensure_ascii=False))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
