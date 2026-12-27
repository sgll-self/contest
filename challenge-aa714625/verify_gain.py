"""Independent acceptance checks for official-schema measured artwork exports."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main() -> int:
    results = ROOT / "execution" / "results"
    metrics = json.loads((results / "metrics.json").read_text(encoding="utf-8"))
    labels = ("tiff", "pdf", "eps", "pdf_outline", "eps_outline")
    reports = {label: json.loads((results / f"preflight_{label}.json").read_text(encoding="utf-8")) for label in labels}
    common = {"format", "width_mm", "height_mm", "file_size_mb"}
    schema_ok = True
    units_ok = True
    for label, report in reports.items():
        required = set(common)
        checks = report["checks"]
        if label == "tiff":
            required |= {"dpi", "color_mode", "compression", "transparency"}
        else:
            required |= {"fonts", "min_line_width_pt", "transparency"}
            if label == "pdf" and checks.get("vector_content", {}).get("measured", {}).get("images", 0):
                required.add("dpi")
        schema_ok &= required <= set(checks)
        schema_ok &= all({"required", "measured", "pass"} <= set(item) and isinstance(item["pass"], bool) for item in checks.values())
        for key in ("width_mm", "height_mm", "file_size_mb"):
            units_ok &= isinstance(checks[key]["measured"], (int, float))
        schema_ok &= report["all_pass"] == all(item["pass"] for item in checks.values())
    checks = {
        "five_real_exports": set(metrics["exports"]) == set(labels),
        "official_root_entrypoint": metrics.get("official_root_entrypoint") is True,
        "official_required_keys_and_boolean_pass": schema_ok,
        "official_numeric_units": units_ok,
        "all_measured_checks_pass": all(report["all_pass"] for report in reports.values()),
        "width_contract_not_ignored": all(abs(report["checks"]["width_mm"]["measured"] - 89) <= 0.5 for report in reports.values()),
        "native_tiff_dpi": reports["tiff"]["checks"]["dpi"]["measured"] == 300,
        "lzw_enum": reports["tiff"]["checks"]["compression"]["measured"] == "LZW",
        "embedded_pdf_fonts": reports["pdf"]["checks"]["fonts"]["measured"] == "TrueType",
        "outlined_pdf_no_font_or_text": reports["pdf_outline"]["checks"]["fonts"]["measured"] == "outline",
        "outlined_eps_no_font_or_text": reports["eps_outline"]["checks"]["fonts"]["measured"] == "outline",
        "outline_matches_reference_render": metrics.get("outline_visual_similarity") is True and metrics.get("outline_reference_mean_abs_pixel_difference", 1) < 0.08,
        "eight_case_stress_matrix": len(metrics.get("stress_exports", {})) == 8 and metrics.get("stress_passed") is True,
        "stress_outline_visual_match": metrics.get("stress_outline_reference_mean_abs_pixel_difference", 1) < 0.08,
        "figure_text_collision_control": metrics.get("stress_layout_collision_free") is True and metrics.get("stress_short_infeasible_rejected") is True,
        "actual_vector_line_widths": all(reports[label]["checks"]["min_line_width_pt"]["measured"] >= 0.5 for label in ("pdf", "eps", "pdf_outline", "eps_outline")),
        "negative_control_recorded": metrics["negative_controls_passed"],
        "timeout_within_120_seconds": metrics.get("per_case_timeout_seconds") == 120,
    }
    passed = all(checks.values())
    print(json.dumps({"passed": passed, "checks": checks}, ensure_ascii=False))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
