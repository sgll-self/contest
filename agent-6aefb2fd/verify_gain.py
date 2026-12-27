"""Independent acceptance check for sci-multistep-data-pipeline."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main() -> int:
    results = ROOT / "execution" / "results"
    audit = json.loads((results / "pipeline_audit.json").read_text(encoding="utf-8"))
    metrics = json.loads((results / "metrics.json").read_text(encoding="utf-8"))
    neg = json.loads((results / "negative_controls.json").read_text(encoding="utf-8"))
    references = json.loads((results / "statistical_reference_checks.json").read_text(encoding="utf-8"))
    integration = json.loads((results / "integration_edge_checks.json").read_text(encoding="utf-8"))
    validation = json.loads((results / "validation.json").read_text(encoding="utf-8"))
    checks = {
        "dedup_and_clean_ok": audit["clean"]["rows_in"] == 17 and audit["clean"]["rows_out"] == 16,
        "plotted_excludes_sentinel": audit["viz"]["plotted_observations"] == 15,
        "cross_step_consistency": audit["cross_step_consistency"]["passed"] is True,
        "field_level_reconciliation": audit["clean"]["consistency_check"]["field_level_missing_reconciliation_passed"] is True,
        "native_export_checks": all(audit["viz"]["export_checks"].values()),
        "independent_validation": validation.get("independent_csv_export_hash_checks") is True and validation["valid"],
        "integration_edges": integration["passed"] is True,
        "exports_ok": metrics["exports_valid"] is True,
        "negative_controls_ok": neg["passed"] is True,
        "determinism_ok": metrics["determinism_passed"] is True,
        "statistical_reference_checks": references["passed"] is True,
    }
    passed = all(checks.values())
    print(json.dumps({"passed": passed, "checks": checks}, ensure_ascii=False))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
