"""Reproduce synthetic visualization, export checks, negative controls, and determinism."""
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
            "passed": rc_sc == 0 and heatmap_ok and rc_empty == 0 and empty_res["status"] == "partial" and png_ok and svg_ok and pdf_ok and det_ok,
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
        }
        # Only copy UTF-8 text artifacts to execution/results/ (keep binary PNG/PDF in temp runtime dir)
        for fn in ("chart_audit.json", "figure_caption.md", "plot_reproduce.py", "result.json", "validation.json"):
            (results / fn).write_text((o1 / fn).read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
        write_json(results / "negative_controls.json", neg)
        write_json(results / "metrics.json", metrics)
        write_text(ROOT / "execution" / "run.txt", f"reproduce: case_id={res['case_id']} status={res['status']} obs={metrics['plotted_observations']} exports={metrics['exports_valid']} det={det_ok}\n")
        print(json.dumps({"metrics": metrics, "negative_controls": neg}, ensure_ascii=False))
        return 0 if (val["valid"] and neg["passed"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
