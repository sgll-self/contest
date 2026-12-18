"""Independent acceptance checks for label correction and layout."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main() -> int:
    results = ROOT / "execution" / "results"
    metrics = json.loads((results / "metrics.json").read_text(encoding="utf-8"))
    audit = json.loads((results / "label_audit.json").read_text(encoding="utf-8"))
    checks = {
        "exact_bilingual_and_unicode": metrics["exact_bilingual_and_unicode"],
        "all_targets_found": audit["all_targets_found"],
        "target_text_exact": audit["all_target_text_exact"],
        "geometry_unchanged": audit["non_target_geometry_preserved"],
        "other_labels_unchanged": audit["non_target_text_preserved"],
        "no_estimated_overlap": not audit["estimated_text_overlaps"],
        "actual_preview": metrics["preview_rendered"],
        "requested_language_only": metrics["one_requested_language_version"],
        "negative_control": metrics["missing_target_honestly_partial"],
    }
    passed = all(checks.values())
    print(json.dumps({"passed": passed, "checks": checks}, ensure_ascii=False))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
