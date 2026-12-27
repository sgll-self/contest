"""Acceptance checks for the synthetic series-unification run."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main() -> int:
    results = ROOT / "execution" / "results"
    metrics = json.loads((results / "metrics.json").read_text(encoding="utf-8"))
    audit = json.loads((results / "series_audit.json").read_text(encoding="utf-8"))
    mapping = json.loads((results / "asset_mapping.json").read_text(encoding="utf-8"))
    edges = json.loads((results / "edge_case_checks.json").read_text(encoding="utf-8"))
    validation = json.loads((results / "validation.json").read_text(encoding="utf-8"))
    checks = {
        "two_actual_figures": metrics["figures_generated"] == 2,
        "text_and_geometry_preserved": metrics["structure_pass"] and metrics["scientific_text_preserved"],
        "fonts_unified": metrics["fonts_unified"],
        "real_png_previews": metrics["previews_rendered"] and audit.get("all_previews_rendered") and all(r["render"].get("aspect_preserved") for r in audit["figures"]),
        "independent_structure_and_hashes": validation.get("independent_structure_and_hashes_checked") and validation["valid"],
        "css_scope_replay_tamper": edges["passed"],
        "reusable_asset_mapping": len(mapping["figures"]) == 2 and mapping["style_config"] == "style_config.json",
        "per_figure_node_counts": all(r["audit"]["node_count_before"] == r["audit"]["node_count_after"] for r in audit["figures"]),
        "negative_control": metrics["no_svg_honestly_failed"],
    }
    passed = all(checks.values())
    print(json.dumps({"passed": passed, "checks": checks}, ensure_ascii=False))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
