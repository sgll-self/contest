"""Reproduce synthetic visualization, export checks, negative controls, and determinism."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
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
from viz_core import render_chart, select_chart_spec  # noqa: E402


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main() -> int:
    examples = ROOT / "examples"
    results = ROOT / "execution" / "results"
    results.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="repro_viz_") as tmp:
        t = Path(tmp)
        w1, o1, w2, o2 = t / "w1", t / "o1", t / "w2", t / "o2"
        assert wf_main(["prepare", "--input", str(examples), "--work", str(w1), "--out", str(o1)]) == 0
        assert read_json(o1 / "result.json")["status"] == "partial"

        assert wf_main(["plot", "--input", str(examples), "--work", str(w1), "--out", str(o1)]) == 0
        assert wf_main(["validate", "--input", str(examples), "--out", str(o1)]) == 0
        assert wf_main(["plot", "--input", str(examples), "--work", str(w2), "--out", str(o2)]) == 0

        png_ok = (o1 / "figure.png").read_bytes()[:4] == b"\x89PNG"
        svg_ok = "<svg" in (o1 / "figure.svg").read_text(encoding="utf-8", errors="replace")
        pdf_ok = (o1 / "figure.pdf").read_bytes()[:4] == b"%PDF"
        det_ok = _sha(o1 / "chart_audit.json") == _sha(o2 / "chart_audit.json") and _sha(o1 / "figure_caption.md") == _sha(o2 / "figure_caption.md")

        # Test scatter regression variant
        sc_dir = t / "scatter"
        sc_dir.mkdir()
        write_json(sc_dir / "case.json", {"case_id": "scatter-smoke", "x_col": "x", "y_col": "y"})
        (sc_dir / "xy.csv").write_text("x,y\n1,2.1\n2,3.9\n3,6.2\n4,8.0\n", encoding="utf-8")
        rc_sc = wf_main(["plot", "--input", str(sc_dir), "--work", str(t / "ws"), "--out", str(t / "os")])

        # Multivariable heatmap: pairwise-complete N must exclude NA/-999 and
        # perfect synthetic relationships must remain exactly reconstructable.
        hm_dir = t / "heatmap"
        hm_dir.mkdir()
        write_json(hm_dir / "case.json", {"case_id": "heatmap-smoke", "chart_type": "correlation_heatmap"})
        (hm_dir / "multi.csv").write_text(
            "x,y,z,a,b\n1,2,3,2,1\n2,4,6,1,3\n3,6,9,4,-999\n4,8,12,3,9\n5,NA,15,5,11\n6,12,18,2,13\n",
            encoding="utf-8",
        )
        rc_hm = wf_main(["plot", "--input", str(hm_dir), "--work", str(t / "wh"), "--out", str(t / "oh")])
        hm_doc = read_json(t / "oh" / "chart_audit.json")
        hm_stats = hm_doc["audit"]["plotted_stats"]
        heatmap_ok = (
            rc_hm == 0 and hm_doc["spec"]["chart_type"] == "correlation_heatmap"
            and hm_stats["pairwise_n"][0][1] == 5 and hm_stats["pairwise_n"][0][2] == 6
            and hm_stats["correlation_matrix"][0][1] == 1.0
        )

        ci_audit = render_chart(["g", "y"], [{"g": "A", "y": "1"}, {"g": "A", "y": "3"}, {"g": "B", "y": "5"}], {"chart_type": "box_jitter", "group_col": "g", "y_col": "y"}, t / "ci_figure")
        ci_ok = ci_audit["plotted_stats"]["A"]["ci95_half"] == 12.7062 and ci_audit["plotted_stats"]["B"]["ci95_half"] is None and ci_audit["plotted_stats"]["B"]["ci95_df"] is None and ci_audit["data_visual_consistency_passed"]

        zero_x_dir = t / "zero_x"
        zero_x_dir.mkdir()
        write_json(zero_x_dir / "case.json", {"case_id": "zero-x", "chart_type": "scatter_regression", "x_col": "x", "y_col": "y"})
        (zero_x_dir / "xy.csv").write_text("x,y\n2,1\n2,3\n2,5\n", encoding="utf-8")
        zero_x_rc = wf_main(["plot", "--input", str(zero_x_dir), "--work", str(t / "wzx"), "--out", str(t / "ozx")])
        zero_x_audit = read_json(t / "ozx" / "chart_audit.json")["audit"]
        zero_x_ok = zero_x_rc == 0 and zero_x_audit["plotted_stats"]["fit"]["status"] == "not_fitted_zero_x_variance" and zero_x_audit["plotted_stats"]["pearson_r"] is None and read_json(t / "ozx" / "result.json")["status"] == "partial"

        time_dir = t / "time"
        time_dir.mkdir()
        write_json(time_dir / "case.json", {"case_id": "real-time-axis", "chart_type": "time_series", "x_col": "date", "y_col": "value"})
        (time_dir / "series.csv").write_text("date,value\n2024-01-01,2\nnot-a-date,99\n2024-01-03,4\n2024-01-05,6\n", encoding="utf-8")
        time_rc = wf_main(["plot", "--input", str(time_dir), "--work", str(t / "wt"), "--out", str(t / "ot")])
        time_audit = read_json(t / "ot" / "chart_audit.json")["audit"]
        time_ok = time_rc == 0 and time_audit["plotted_observations"] == 3 and time_audit["excluded_invalid_time_rows"] == 1 and time_audit["time_axis_encoding"] == "ISO datetime" and time_audit["plotted_stats"]["Series"]["min_x"] > 10000 and read_json(t / "ot" / "result.json")["status"] == "partial"

        class_rows = [{"class": str(1 + i % 2), "feature": str(i + 0.5)} for i in range(12)]
        class_spec = select_chart_spec(["class", "feature"], class_rows)
        numeric_class_ok = class_spec["chart_type"] == "box_jitter" and class_spec["group_col"] == "class" and class_spec["y_col"] == "feature" and "class" not in class_spec["numeric_columns"]

        missing_group_box = render_chart(["g", "y"], [{"g": "A", "y": "1"}, {"g": "A", "y": "3"}, {"g": "B", "y": "5"}, {"g": "NA", "y": "99"}, {"g": "", "y": "100"}], {"chart_type": "box_jitter", "group_col": "g", "y_col": "y"}, t / "missing_group_box")
        missing_group_scatter = render_chart(["x", "y", "g"], [{"x": "1", "y": "2", "g": "A"}, {"x": "2", "y": "4", "g": "A"}, {"x": "3", "y": "6", "g": "B"}, {"x": "4", "y": "99", "g": "NA"}, {"x": "5", "y": "100", "g": ""}], {"chart_type": "scatter_regression", "x_col": "x", "y_col": "y", "group_col": "g"}, t / "missing_group_scatter")
        missing_group_time = render_chart(["date", "y", "g"], [{"date": "2024-01-01", "y": "2", "g": "A"}, {"date": "2024-01-02", "y": "4", "g": "A"}, {"date": "2024-01-03", "y": "6", "g": "B"}, {"date": "2024-01-04", "y": "99", "g": "NA"}, {"date": "2024-01-05", "y": "100", "g": ""}], {"chart_type": "time_series", "x_col": "date", "y_col": "y", "group_col": "g"}, t / "missing_group_time")
        missing_groups_ok = all(a["plotted_observations"] == 3 and a.get("excluded_missing_group_rows") == 2 and any("missing/sentinel group" in item for item in a["limitations"]) for a in (missing_group_box, missing_group_scatter, missing_group_time)) and "NA" not in missing_group_box["plotted_stats"] and "NA" not in missing_group_time["plotted_stats"]
        dense_rows = [{"x": str(i % 40), "y": str((i * 7 % 41) + 0.01 * i)} for i in range(400)]
        dense_audit = render_chart(["x", "y"], dense_rows, {"chart_type": "scatter_regression", "x_col": "x", "y_col": "y", "group_col": None}, t / "dense_scatter")
        dense_style_ok = dense_audit["plotted_observations"] == 400 and dense_audit["plotted_stats"]["display_style"]["point_size"] < 32 and dense_audit["plotted_stats"]["display_style"]["alpha"] < 0.85 and "overplotting_mitigation" in dense_audit
        unsupported_rejected = incomplete_rejected = False
        try:
            select_chart_spec(["g", "y"], [{"g": "A", "y": "1"}], chart_type="pie")
        except ValueError:
            unsupported_rejected = True
        try:
            select_chart_spec(["y"], [{"y": "1"}, {"y": "2"}], chart_type="box_jitter")
        except ValueError:
            incomplete_rejected = True

        wide_dir = t / "wide"
        wide_dir.mkdir()
        write_json(wide_dir / "case.json", {"case_id": "wide-data-loss", "chart_type": "scatter_regression", "x_col": "x", "y_col": "y"})
        (wide_dir / "wide.csv").write_text("x,y\n1,2,99\n2,4,100\n", encoding="utf-8")
        wide_rc = wf_main(["plot", "--input", str(wide_dir), "--work", str(t / "wwide"), "--out", str(t / "owide")])
        wide_ok = wide_rc == 2 and read_json(t / "owide" / "result.json")["status"] == "failed" and not (t / "owide" / "figure.png").exists()

        source_tamper = t / "source_tamper"
        shutil.copytree(examples, source_tamper)
        with (source_tamper / "viz_groups.csv").open("a", encoding="utf-8") as fh:
            fh.write("tampered,999\n")
        source_tamper_rc = wf_main(["validate", "--input", str(source_tamper), "--out", str(o1)])
        source_tamper_ok = source_tamper_rc == 2 and any("source data hash" in error for error in read_json(o1 / "validation.json")["errors"])
        # Restore the main validation artifact after the intentional source-tamper check.
        assert wf_main(["validate", "--input", str(examples), "--out", str(o1)]) == 0

        method_edges = {"student_t_ci_and_n1": ci_ok, "zero_x_fit_honest": zero_x_ok, "invalid_time_not_row_index": time_ok, "numeric_class_not_self_outcome": numeric_class_ok, "missing_groups_excluded_across_chart_types": missing_groups_ok, "dense_scatter_overplotting_reduced": dense_style_ok, "unsupported_chart_rejected": unsupported_rejected, "incomplete_chart_rejected": incomplete_rejected, "wide_csv_data_loss_refused": wide_ok, "source_tamper_rejected": source_tamper_ok}

        replay_env = os.environ.copy()
        replay_env["SKILL_ROOT"] = str(ROOT)
        replay = subprocess.run([sys.executable, str(o1 / "plot_reproduce.py"), "--input", str(examples), "--work", str(t / "replay_work"), "--out", str(t / "replay_output")], env=replay_env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=120)
        replay_ok = replay.returncode == 0 and read_json(t / "replay_output" / "chart_audit.json")["audit"] == read_json(o1 / "chart_audit.json")["audit"]
        tampered = t / "tampered"
        shutil.copytree(o1, tampered)
        with (tampered / "figure.png").open("ab") as fh:
            fh.write(b"tampered")
        tamper_rc = wf_main(["validate", "--input", str(examples), "--work", str(t / "wta"), "--out", str(tampered)])
        method_edges["executable_replay_identical"] = replay_ok
        method_edges["tampered_png_rejected"] = tamper_rc == 2

        # Negative control: empty CSV
        empty_dir = t / "empty"
        empty_dir.mkdir()
        write_json(empty_dir / "case.json", {"case_id": "neg-empty"})
        (empty_dir / "empty.csv").write_text("group,val\n", encoding="utf-8")
        rc_empty = wf_main(["plot", "--input", str(empty_dir), "--work", str(t / "we"), "--out", str(t / "oe")])
        empty_res = read_json(t / "oe" / "result.json")

        audit_doc = read_json(o1 / "chart_audit.json")
        res = read_json(o1 / "result.json")
        val = read_json(o1 / "validation.json")
        neg = {
            "passed": rc_sc == 0 and heatmap_ok and rc_empty == 0 and empty_res["status"] == "partial" and png_ok and svg_ok and pdf_ok and det_ok and all(method_edges.values()),
            "scatter_exit": rc_sc,
            "pairwise_complete_heatmap": heatmap_ok,
            "empty_status": empty_res["status"],
            "exports_verified": {"png": png_ok, "svg": svg_ok, "pdf": pdf_ok},
            "determinism_equal_sha256": det_ok,
        }
        metrics = {
            "synthetic_demo": True,
            "chart_type": audit_doc["spec"]["chart_type"],
            "plotted_observations": audit_doc["audit"]["plotted_observations"],
            "png_bytes": (o1 / "figure.png").stat().st_size,
            "svg_bytes": (o1 / "figure.svg").stat().st_size,
            "pdf_bytes": (o1 / "figure.pdf").stat().st_size,
            "exports_valid": png_ok and svg_ok and pdf_ok,
            "determinism_passed": det_ok,
            "negative_controls_passed": neg["passed"],
            "method_edge_checks_passed": all(method_edges.values()),
        }
        # Only copy UTF-8 text artifacts to execution/results/ (keep binary PNG/PDF in temp runtime dir)
        for fn in ("chart_audit.json", "figure_caption.md", "plot_reproduce.py", "figure_manifest.json", "result.json", "validation.json"):
            (results / fn).write_text((o1 / fn).read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
        write_json(results / "negative_controls.json", neg)
        write_json(results / "method_edge_checks.json", {"passed": all(method_edges.values()), "checks": method_edges})
        write_json(results / "metrics.json", metrics)
        write_text(ROOT / "execution" / "run.txt", f"reproduce: case_id={res['case_id']} status={res['status']} obs={metrics['plotted_observations']} exports={metrics['exports_valid']} det={det_ok}\n")
        print(json.dumps({"metrics": metrics, "negative_controls": neg, "method_edge_checks": method_edges}, ensure_ascii=False))
        return 0 if (val["valid"] and neg["passed"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
