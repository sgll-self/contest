"""Independent acceptance check for sci-research-data-viz."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main() -> int:
    results = ROOT / "execution" / "results"
    audit_doc = json.loads((results / "chart_audit.json").read_text(encoding="utf-8"))
    metrics = json.loads((results / "metrics.json").read_text(encoding="utf-8"))
    neg = json.loads((results / "negative_controls.json").read_text(encoding="utf-8"))
    edges = json.loads((results / "method_edge_checks.json").read_text(encoding="utf-8"))
    checks = {
        "valid_obs_exclude_sentinel": audit_doc["audit"]["plotted_observations"] == 17,
        "exports_verified": metrics["exports_valid"] is True and metrics["png_bytes"] > 5000 and metrics["svg_bytes"] > 1000 and all(audit_doc["audit"]["export_checks"].values()),
        "native_png_dpi": min(audit_doc["audit"]["export_metadata"]["png"]["dpi"]) >= 299.0,
        "mapping_checks_verified": all(audit_doc["audit"]["consistency_checks"].values()),
        "method_edges_verified": edges["passed"] is True,
        "rejected_alternatives_recorded": len(audit_doc["spec"]["rejected_alternatives"]) >= 1,
        "pairwise_complete_heatmap": neg.get("pairwise_complete_heatmap") is True,
        "negative_controls_ok": neg["passed"] is True,
        "determinism_ok": metrics["determinism_passed"] is True,
    }
    passed = all(checks.values())
    print(json.dumps({"passed": passed, "checks": checks}, ensure_ascii=False))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
