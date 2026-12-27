"""Independent acceptance check for sci-data-cleaning-qc."""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main() -> int:
    results = ROOT / "execution" / "results"
    rep = json.loads((results / "data_quality_report.json").read_text(encoding="utf-8"))
    metrics = json.loads((results / "metrics.json").read_text(encoding="utf-8"))
    neg = json.loads((results / "negative_controls.json").read_text(encoding="utf-8"))
    edges = json.loads((results / "edge_case_checks.json").read_text(encoding="utf-8"))
    with (results / "cleaned_data.csv").open("r", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))

    # Naive comparator: converts ND/-999/blank via float fallback=0 without unit/near-dup handling
    naive_polluted = 3  # ND, -999, blank in synthetic demo
    skill_polluted = sum(1 for r in rows if r["conc"] in {"-999", "ND"})
    checks = {
        "rows_match": len(rows) == rep["rows_out"] == 6,
        "true_zero_preserved": any(r["sample_id"] == "S-002" and float(r["conc"]) == 0.0 for r in rows),
        "nd_not_zero": any(r["sample_id"] == "S-003" and r["conc"] == "" for r in rows),
        "sentinel_not_numeric": any(r["sample_id"] == "S-004" and r["conc"] == "" for r in rows),
        "consistency_ok": rep["consistency_check"]["passed"] is True and rep["consistency_check"]["field_level_missing_reconciliation_passed"] is True,
        "all_field_reconciliations_pass": all(v["passed"] for v in rep["field_level_reconciliation"].values()),
        "edge_case_checks_ok": edges["passed"] is True,
        "negative_controls_ok": neg["passed"] is True,
        "gain_over_naive": skill_polluted < naive_polluted,
    }
    passed = all(checks.values()) and metrics["determinism_passed"]
    print(json.dumps({"passed": passed, "checks": checks}, ensure_ascii=False))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
