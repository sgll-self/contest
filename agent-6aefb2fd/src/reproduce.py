"""Reproduce synthetic multistep pipeline, negative controls, and determinism."""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from common_case import read_json, write_json, write_text  # noqa: E402
from workflow import main as wf_main  # noqa: E402
from stats_core import two_group_compare, welch_anova  # noqa: E402


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main() -> int:
    examples = ROOT / "examples"
    results = ROOT / "execution" / "results"
    results.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="repro_multi_") as tmp:
        t = Path(tmp)
        w1, o1, w2, o2 = t / "w1", t / "o1", t / "w2", t / "o2"
        assert wf_main(["prepare", "--input", str(examples), "--work", str(w1), "--out", str(o1)]) == 0
        assert read_json(o1 / "result.json")["status"] == "partial"

        assert wf_main(["run", "--input", str(examples), "--work", str(w1), "--out", str(o1)]) == 0
        assert wf_main(["validate", "--input", str(examples), "--out", str(o1)]) == 0
        assert wf_main(["run", "--input", str(examples), "--work", str(w2), "--out", str(o2)]) == 0

        det_ok = all(_sha(o1 / fn) == _sha(o2 / fn) for fn in ("cleaned_data.csv", "stats_results.json", "analysis_report.md", "pipeline_audit.json"))
        png_ok = (o1 / "figure.png").read_bytes()[:4] == b"\x89PNG"
        svg_ok = "<svg" in (o1 / "figure.svg").read_text(encoding="utf-8", errors="replace")

        empty_dir = t / "empty"
        empty_dir.mkdir()
        write_json(empty_dir / "case.json", {"case_id": "neg-empty"})
        (empty_dir / "empty.csv").write_text("id,grp,val\n", encoding="utf-8")
        rc_empty = wf_main(["run", "--input", str(empty_dir), "--work", str(t / "we"), "--out", str(t / "oe")])
        empty_res = read_json(t / "oe" / "result.json")

        # A visualization-stage failure must still produce the cleaned table,
        # statistical artifact, backfilled report, and honest partial audit.
        stage_dir = t / "stage_failure"
        stage_dir.mkdir()
        write_json(stage_dir / "case.json", {"case_id": "neg-viz-stage", "group_col": "grp", "value_col": "val"})
        (stage_dir / "missing_values.csv").write_text("id,grp,val\n1,A,-999\n2,A,-999\n3,B,-999\n4,B,-999\n", encoding="utf-8")
        rc_stage = wf_main(["run", "--input", str(stage_dir), "--work", str(t / "wstage"), "--out", str(t / "ostage")])
        stage_res = read_json(t / "ostage" / "result.json")
        stage_audit = read_json(t / "ostage" / "pipeline_audit.json")
        stage_ok = (
            rc_stage == 0 and stage_res["status"] == "partial"
            and (t / "ostage" / "cleaned_data.csv").is_file()
            and (t / "ostage" / "stats_results.json").is_file()
            and (t / "ostage" / "analysis_report.md").is_file()
            and not stage_audit["cross_step_consistency"]["passed"]
            and any("Visualization failed" in item for item in stage_res["uncertainty"])
        )

        exact = two_group_compare([1.0, 2.0, 4.0], [3.0, 5.0, 6.0], "A", "B", include_hl=False)["sensitivity"]["mann_whitney_u"]
        tied = two_group_compare([1.0, 2.0, 2.0, 3.0, 5.0, 7.0, 8.0, 9.0], [2.0, 3.0, 3.0, 4.0, 4.0, 6.0, 6.0, 10.0], "A", "B", include_hl=False)["sensitivity"]["mann_whitney_u"]
        welch = welch_anova([[12.0, 15.0, 14.0, 13.0, 16.0, 18.0], [10.0, 11.0, 12.0, 9.0, 13.0, 14.0], [8.0, 7.0, 9.0, 6.0, 8.0, 10.0]])
        statistical_references = {
            "exact_u": abs(exact["p"] - 0.2) < 1e-12,
            "tied_asymptotic_u": abs(tied["p"] - 0.7913911161280311) < 1e-10,
            "welch_anova": abs(welch["F"] - 20.0) < 1e-9 and abs(welch["p"] - 0.00036500258887167713) < 1e-12,
        }
        reference_ok = all(statistical_references.values())

        audit = read_json(o1 / "pipeline_audit.json")
        res = read_json(o1 / "result.json")
        val = read_json(o1 / "validation.json")
        neg = {"passed": rc_empty == 0 and empty_res["status"] == "partial" and stage_ok and png_ok and svg_ok and det_ok, "empty_status": empty_res["status"], "visualization_failure_delivers_partial_pipeline": stage_ok, "determinism_equal_sha256": det_ok}
        metrics = {
            "synthetic_demo": True,
            "rows_in": audit["clean"]["rows_in"],
            "rows_out": audit["clean"]["rows_out"],
            "plotted_observations": audit["viz"]["plotted_observations"],
            "cross_step_passed": audit["cross_step_consistency"]["passed"],
            "exports_valid": png_ok and svg_ok,
            "determinism_passed": det_ok,
            "negative_controls_passed": neg["passed"],
            "statistical_reference_checks_passed": reference_ok,
        }
        for fn in ("cleaned_data.csv", "stats_results.json", "analysis_report.md", "pipeline_audit.json", "result.json", "validation.json"):
            (results / fn).write_text((o1 / fn).read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
        write_json(results / "negative_controls.json", neg)
        write_json(results / "statistical_reference_checks.json", {"passed": reference_ok, "checks": statistical_references, "reference": "SciPy 1.18.1 fixed regression values"})
        write_json(results / "metrics.json", metrics)
        write_text(ROOT / "execution" / "run.txt", f"reproduce: case_id={res['case_id']} status={res['status']} rows={metrics['rows_in']}->{metrics['rows_out']} obs={metrics['plotted_observations']} det={det_ok}\n")
        print(json.dumps({"metrics": metrics, "negative_controls": neg, "statistical_reference_checks": statistical_references}, ensure_ascii=False))
        return 0 if (val["valid"] and neg["passed"] and reference_ok) else 1


if __name__ == "__main__":
    raise SystemExit(main())
