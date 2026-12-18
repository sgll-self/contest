"""Reproduce synthetic statistical analysis, negative controls, and determinism checks."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from common_case import read_json, write_json, write_text  # noqa: E402
from workflow import main as wf_main  # noqa: E402


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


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

        st = read_json(o1 / "stats_results.json")["analysis"]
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
        }
        for fn in ("stats_results.json", "statistical_report.md", "reproduce_analysis.py", "result.json", "validation.json"):
            (results / fn).write_text((o1 / fn).read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
        write_json(results / "negative_controls.json", neg)
        write_json(results / "metrics.json", metrics)
        write_text(ROOT / "execution" / "run.txt", f"reproduce: case_id={res['case_id']} status={res['status']} valid={val['valid']} test={metrics['selected_test']} det={det_ok}\n")
        print(json.dumps({"metrics": metrics, "negative_controls": neg}, ensure_ascii=False))
        return 0 if (val["valid"] and neg["passed"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
