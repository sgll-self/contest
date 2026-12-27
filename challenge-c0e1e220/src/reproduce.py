"""Reproduce synthetic statistical analysis, negative controls, and determinism checks."""
from __future__ import annotations

import hashlib
import json
import os
import random
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from common_case import read_json, write_json, write_text  # noqa: E402
from workflow import main as wf_main  # noqa: E402
from stats_core import analyze_table, multi_group_compare, two_group_compare, welch_anova  # noqa: E402
import stats_core  # noqa: E402


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _effect_keys_match(comparison: dict) -> bool:
    expected = {"one_way_anova": {"eta_squared", "omega_squared"}, "welch_anova": {"eta_squared_sensitivity"}, "kruskal_wallis": {"epsilon_squared"}}.get(comparison.get("selected_test"))
    return expected is not None and set(comparison.get("effect_sizes", {})) == expected

def main() -> int:
    examples = ROOT / "examples"
    results = ROOT / "execution" / "results"
    results.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="repro_stats_") as tmp:
        t = Path(tmp)
        w1, o1, w2, o2 = t / "w1", t / "o1", t / "w2", t / "o2"
        assert wf_main(["prepare", "--input", str(examples), "--work", str(w1), "--out", str(o1)]) == 0
        assert read_json(o1 / "result.json")["status"] == "partial"

        assert wf_main(["analyze", "--input", str(examples), "--work", str(w1), "--out", str(o1)]) == 0
        assert wf_main(["validate", "--input", str(examples), "--out", str(o1)]) == 0
        assert wf_main(["analyze", "--input", str(examples), "--work", str(w2), "--out", str(o2)]) == 0
        det_ok = all(_sha(o1 / fn) == _sha(o2 / fn) for fn in ("stats_results.json", "statistical_report.md"))

        # SQLite input test
        sq_dir = t / "sqlite_case"
        sq_dir.mkdir()
        write_json(sq_dir / "case.json", {"case_id": "sqlite-smoke", "output_contract": {"report": "statistical_report.md"}})
        con = sqlite3.connect(sq_dir / "obs.sqlite")
        con.execute("CREATE TABLE measurements (grp TEXT, val REAL)")
        con.executemany("INSERT INTO measurements VALUES (?, ?)", [("A", 10.0), ("A", 11.0), ("A", 10.5), ("B", 20.0), ("B", 21.0), ("B", 20.5)])
        con.commit()
        con.close()
        rc_sql = wf_main(["analyze", "--input", str(sq_dir), "--work", str(t / "ws"), "--out", str(t / "os")])
        sql_res = read_json(t / "os" / "result.json")

        # Negative controls: empty table + zero variance
        neg_dir = t / "neg_zero"
        neg_dir.mkdir()
        write_json(neg_dir / "case.json", {"case_id": "neg-const"})
        (neg_dir / "const.csv").write_text("grp,val\nA,5\nA,5\nB,5\nB,5\n", encoding="utf-8")
        rc_const = wf_main(["analyze", "--input", str(neg_dir), "--work", str(t / "wc"), "--out", str(t / "oc")])

        # Independent numerical references obtained from SciPy 1.18.1.
        exact = two_group_compare([1.0, 2.0, 4.0], [3.0, 5.0, 6.0], "A", "B", include_hl=False)["sensitivity"]["mann_whitney_u"]
        tied = two_group_compare([1.0, 2.0, 2.0, 3.0, 5.0, 7.0, 8.0, 9.0], [2.0, 3.0, 3.0, 4.0, 4.0, 6.0, 6.0, 10.0], "A", "B", include_hl=False)["sensitivity"]["mann_whitney_u"]
        directed = two_group_compare([8.0, 9.0, 10.0], [1.0, 2.0, 3.0], "high", "low", include_hl=False)
        welch_groups = [[12.0, 15.0, 14.0, 13.0, 16.0, 18.0], [10.0, 11.0, 12.0, 9.0, 13.0, 14.0], [8.0, 7.0, 9.0, 6.0, 8.0, 10.0]]
        welch = welch_anova(welch_groups)
        reference_checks = {
            "exact_u_matches_scipy": abs(exact["p"] - 0.2) < 1e-12 and exact["u"] == 1.0,
            "tied_u_matches_scipy": abs(tied["p"] - 0.7913911161280311) < 1e-10,
            "u_direction_consistent": directed["sensitivity"]["mann_whitney_u"]["z"] > 0 and directed["effect_sizes"]["cliffs_delta"] == 1.0,
            "welch_f_matches_scipy": abs(welch["F"] - 20.0) < 1e-9 and abs(welch["df2"] - 9.679012345679) < 1e-6 and abs(welch["p"] - 0.00036500258887167713) < 1e-12,
        }
        scipy_backend = stats_core._scipy_stats
        try:
            stats_core._scipy_stats = None
            fallback_welch = welch_anova(welch_groups)
            fallback_tied = two_group_compare([1.0, 2.0, 2.0, 3.0, 5.0, 7.0, 8.0, 9.0], [2.0, 3.0, 3.0, 4.0, 4.0, 6.0, 6.0, 10.0], "A", "B", include_hl=False)["sensitivity"]["mann_whitney_u"]
        finally:
            stats_core._scipy_stats = scipy_backend
        reference_checks["standard_library_special_function_fallback"] = abs(fallback_welch["p"] - welch["p"]) < 1e-10 and abs(fallback_tied["p"] - tied["p"]) < 1e-10

        rng = random.Random(20261227)
        numeric_cols = [f"x{i}" for i in range(8)]
        numeric_rows = [{c: str(rng.gauss(index, 1.0)) for index, c in enumerate(numeric_cols)} for _ in range(30)]
        all_numeric = analyze_table(numeric_cols, numeric_rows)
        reference_checks["all_eight_numeric_variables_retained"] = len(all_numeric["overall_descriptives"]) == 8 and len(all_numeric["correlations"]) == 28
        reference_checks["all_correlation_families_adjusted"] = all(c.get("pearson_p_holm") is not None and c.get("spearman_p_fdr_bh") is not None and c.get("pearson_multiplicity_family_size") == 28 for c in all_numeric["correlations"])
        target_only = analyze_table(numeric_cols, numeric_rows, value_col="x0")
        reference_checks["explicit_continuous_target_limits_association_family"] = len(target_only["overall_descriptives"]) == 8 and len(target_only["correlations"]) == 7 and all(c["variables"][0] == "x0" for c in target_only["correlations"])

        group_rows = []
        for i in range(36):
            group = "ABC"[i % 3]
            group_rows.append({"group": group, "outcome1": str(rng.gauss(i % 3, 1)), "outcome2": str(rng.gauss(2 * (i % 3), 2))})
        group_rows.append({"group": "D", "outcome1": "4.0", "outcome2": "5.0"})
        multi_outcome = analyze_table(["group", "outcome1", "outcome2"], group_rows, group_col="group")
        reference_checks["outcome_family_holm_and_bh"] = set(multi_outcome["group_comparisons"]) == {"outcome1", "outcome2"} and all(c.get("across_outcomes_multiplicity_family_size") == 2 and c.get("across_outcomes_p_holm") is not None and c.get("across_outcomes_p_fdr_bh") is not None for c in multi_outcome["group_comparisons"].values())
        reference_checks["underpowered_group_not_hidden"] = all(c.get("excluded_groups", {}).get("D", {}).get("n") == 1 for c in multi_outcome["group_comparisons"].values())
        reference_checks["multi_outcome_effect_sizes_match_selected_test"] = all(_effect_keys_match(c) for c in multi_outcome["group_comparisons"].values())
        welch_rng = random.Random(78)
        welch_semantics = multi_group_compare({name: [welch_rng.gauss(0.0, scale) for _ in range(80)] for name, scale in (("A", 1.0), ("B", 10.0), ("C", 1.0))})
        reference_checks["welch_eta_is_sensitivity_only"] = welch_semantics["selected_test"] == "welch_anova" and _effect_keys_match(welch_semantics) and "epsilon_squared" not in welch_semantics["effect_sizes"]

        missing_dir = t / "missing_input"
        missing_dir.mkdir()
        write_json(missing_dir / "case.json", {"case_id": "missing-data"})
        missing_rc = wf_main(["analyze", "--input", str(missing_dir), "--work", str(t / "wm"), "--out", str(t / "om")])
        reference_checks["missing_dataset_fails_honestly"] = missing_rc == 2 and read_json(t / "om" / "result.json")["status"] == "failed"
        const_analysis = read_json(t / "oc" / "stats_results.json")["analysis"]
        reference_checks["zero_variance_levene_undefined"] = all(c["assumptions"]["homogeneity"].get("status") == "undefined_zero_variance" for c in const_analysis["group_comparisons"].values())

        replay_env = os.environ.copy()
        replay_env["SKILL_ROOT"] = str(ROOT)
        replay = subprocess.run([sys.executable, str(o1 / "reproduce_analysis.py"), "--input", str(examples), "--work", str(t / "replay_work"), "--out", str(t / "replay_output")], env=replay_env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=120)
        reference_checks["executable_replay_matches"] = replay.returncode == 0 and _sha(t / "replay_output" / "stats_results.json") == _sha(o1 / "stats_results.json")
        if replay.returncode != 0:
            print(json.dumps({"replay_stdout": replay.stdout, "replay_stderr": replay.stderr}, ensure_ascii=False))

        st = read_json(o1 / "stats_results.json")["analysis"]
        reference_checks["kruskal_effect_excludes_raw_anova_eta"] = st["group_comparisons"]["yield_mg"]["selected_test"] == "kruskal_wallis" and _effect_keys_match(st["group_comparisons"]["yield_mg"])
        res = read_json(o1 / "result.json")
        val = read_json(o1 / "validation.json")
        neg = {
            "passed": rc_sql == 0 and sql_res["status"] == "success" and rc_const == 0 and det_ok,
            "sqlite_status": sql_res["status"],
            "zero_variance_exit": rc_const,
            "determinism_equal_sha256": det_ok,
        }
        metrics = {
            "synthetic_demo": True,
            "rows": st["rows"],
            "yield_missing_excluded": st["missing_counts_excluded_not_zeroed"]["yield_mg"],
            "yield_n_valid": st["overall_descriptives"]["yield_mg"]["n"],
            "yield_mean": st["overall_descriptives"]["yield_mg"]["mean"],
            "selected_test": st["group_comparisons"]["yield_mg"]["selected_test"],
            "p_value": st["group_comparisons"]["yield_mg"]["p_value"],
            "determinism_passed": det_ok,
            "negative_controls_passed": neg["passed"],
            "reference_checks_passed": all(reference_checks.values()),
        }
        for fn in ("stats_results.json", "statistical_report.md", "reproduce_analysis.py", "analysis_manifest.json", "result.json", "validation.json"):
            (results / fn).write_text((o1 / fn).read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
        write_json(results / "negative_controls.json", neg)
        write_json(results / "reference_checks.json", {"passed": all(reference_checks.values()), "checks": reference_checks, "reference": "SciPy 1.18.1 numerical results fixed as regression gold standards"})
        write_json(results / "metrics.json", metrics)
        write_text(ROOT / "execution" / "run.txt", f"reproduce: case_id={res['case_id']} status={res['status']} valid={val['valid']} test={metrics['selected_test']} det={det_ok}\n")
        print(json.dumps({"metrics": metrics, "negative_controls": neg, "reference_checks": reference_checks}, ensure_ascii=False))
        return 0 if (val["valid"] and neg["passed"] and all(reference_checks.values())) else 1


if __name__ == "__main__":
    raise SystemExit(main())
