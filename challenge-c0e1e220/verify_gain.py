"""Independent acceptance check for sci-statistical-analysis-interpreter."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main() -> int:
    results = ROOT / "execution" / "results"
    st = json.loads((results / "stats_results.json").read_text(encoding="utf-8"))["analysis"]
    metrics = json.loads((results / "metrics.json").read_text(encoding="utf-8"))
    neg = json.loads((results / "negative_controls.json").read_text(encoding="utf-8"))
    references = json.loads((results / "reference_checks.json").read_text(encoding="utf-8"))
    report_txt = (results / "statistical_report.md").read_text(encoding="utf-8")
    cmp = st["group_comparisons"]["yield_mg"]
    checks = {
        "missing_excluded_not_zeroed": st["missing_counts_excluded_not_zeroed"]["yield_mg"] == 1 and st["overall_descriptives"]["yield_mg"]["n"] == 17,
        "posthoc_fdr_present": len(cmp.get("pairwise_posthoc", [])) == 3 and all("p_fdr_bh" in p for p in cmp["pairwise_posthoc"]),
        "effect_sizes_present": cmp["selected_test"] == "kruskal_wallis" and set(cmp.get("effect_sizes", {})) == {"epsilon_squared"},
        "effect_size_scope_verified": references["checks"]["welch_eta_is_sensitivity_only"] and references["checks"]["multi_outcome_effect_sizes_match_selected_test"],
        "report_parity": str(st["overall_descriptives"]["yield_mg"]["mean"]) in report_txt,
        "negative_controls_ok": neg["passed"] is True,
        "determinism_ok": metrics["determinism_passed"] is True,
        "numerical_reference_checks": references["passed"] is True,
        "no_silent_column_truncation": references["checks"]["all_eight_numeric_variables_retained"] is True,
        "multiplicity_families_verified": references["checks"]["all_correlation_families_adjusted"] and references["checks"]["outcome_family_holm_and_bh"],
    }
    passed = all(checks.values())
    print(json.dumps({"passed": passed, "checks": checks}, ensure_ascii=False))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
