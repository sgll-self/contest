"""Independent acceptance checks for measured artwork exports."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main() -> int:
    results = ROOT / "execution" / "results"
    metrics = json.loads((results / "metrics.json").read_text(encoding="utf-8"))
    reports = {fmt: json.loads((results / f"preflight_{fmt}.json").read_text(encoding="utf-8")) for fmt in ("tiff", "pdf", "eps")}
    checks = {
        "three_real_exports": set(metrics["exports"]) == {"tiff", "pdf", "eps"},
        "tiff_all_measured_pass": reports["tiff"]["all_pass"],
        "pdf_all_measured_pass": reports["pdf"]["all_pass"],
        "eps_all_measured_pass": reports["eps"]["all_pass"],
        "required_measured_pass_schema": all(
            {"required", "measured", "pass", "measurement_source"} <= set(item)
            for report in reports.values() for item in report["checks"].values()
        ),
        "negative_control_recorded": metrics["negative_controls_passed"],
        "native_tiff_dpi": reports["tiff"]["checks"]["resolution_dpi"]["measured"][0] == 300,
        "pdf_fonts_measured": bool(reports["pdf"]["checks"]["font_embedding"]["measured"]),
    }
    passed = all(checks.values())
    print(json.dumps({"passed": passed, "checks": checks}, ensure_ascii=False))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
