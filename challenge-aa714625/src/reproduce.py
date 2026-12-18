"""Execute real TIFF/PDF/EPS exports on the labelled synthetic example."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from common_case import read_json, write_json, write_text  # noqa: E402


def main() -> int:
    examples = ROOT / "examples"
    results = ROOT / "execution" / "results"
    results.mkdir(parents=True, exist_ok=True)
    metrics = {"synthetic_demo": True, "exports": {}}
    with tempfile.TemporaryDirectory(prefix="artwork_repro_") as tmp:
        base = Path(tmp)
        for fmt in ("tiff", "pdf", "eps"):
            out = base / fmt
            proc = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "export_artwork.py"), str(examples / f"requirements_{fmt}.json"), str(examples / "make_figure.py"), str(out)],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180, check=False,
            )
            report_path = out / "preflight.json"
            if proc.returncode != 0 or not report_path.is_file():
                print(proc.stdout + proc.stderr)
                return 1
            report = read_json(report_path)
            target = out / f"figure.{fmt}"
            checks = {name: item["pass"] for name, item in report["checks"].items()}
            metrics["exports"][fmt] = {
                "exit_code": proc.returncode, "all_pass": report["all_pass"], "file_bytes": target.stat().st_size,
                "checks": checks, "preview_exists": (out / "preview.png").is_file(),
            }
            write_json(results / f"preflight_{fmt}.json", report)
        invalid = base / "invalid.py"
        write_text(invalid, "VALUE = 1\n")
        bad_out = base / "bad"
        bad = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "export_artwork.py"), str(examples / "requirements_pdf.json"), str(invalid), str(bad_out)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60, check=False,
        )
        bad_report = read_json(bad_out / "preflight.json") if (bad_out / "preflight.json").is_file() else {}
        negative_ok = bad.returncode == 2 and bad_report.get("all_pass") is False and bad_report.get("checks", {}).get("export_execution", {}).get("pass") is False
    write_json(results / "negative_controls.json", {"passed": negative_ok, "missing_make_figure_exit": bad.returncode, "failure_was_recorded": bool(bad_report)})
    metrics["negative_controls_passed"] = negative_ok
    metrics["passed"] = negative_ok and all(v["all_pass"] for v in metrics["exports"].values())
    write_json(results / "metrics.json", metrics)
    write_json(results / "validation.json", {"valid": metrics["passed"], "measured_files_reopened": True, "official_cases_run": False})
    write_json(results / "result.json", {"case_id": "synthetic-export-demo", "status": "success" if metrics["passed"] else "partial", "synthetic_demo": True, "artifacts": {"metrics": "metrics.json"}, "uncertainty": ["Local synthetic checks are not official benchmark results."]})
    write_text(ROOT / "execution" / "run.txt", "Real TIFF/PDF/EPS export and re-read checks; see metrics.json and per-format preflight reports.\n")
    print(json.dumps(metrics, ensure_ascii=False))
    return 0 if metrics["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
