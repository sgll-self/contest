"""Execute real TIFF/PDF/EPS exports on the labelled synthetic example."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageChops, ImageStat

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
        entrypoint = ROOT / "export_artwork.py"
        root_entry_ok = entrypoint.is_file() and entrypoint.read_bytes() == (ROOT / "scripts" / "export_artwork.py").read_bytes()
        cases = {
            "tiff": ("requirements_tiff.json", "figure.tiff"),
            "pdf": ("requirements_pdf.json", "figure.pdf"),
            "eps": ("requirements_eps.json", "figure.eps"),
            "pdf_outline": ("requirements_pdf_outline.json", "outline.pdf"),
            "eps_outline": ("requirements_eps_outline.json", "outline.eps"),
        }
        for label, (requirement_name, output_name) in cases.items():
            out = base / label
            proc = subprocess.run(
                [sys.executable, str(entrypoint), str(examples / requirement_name), str(examples / "make_figure.py"), str(out)],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, check=False,
            )
            report_path = out / "preflight.json"
            if proc.returncode != 0 or not report_path.is_file():
                print(proc.stdout + proc.stderr)
                return 1
            report = read_json(report_path)
            target = out / output_name
            checks = {name: item["pass"] for name, item in report["checks"].items()}
            metrics["exports"][label] = {
                "exit_code": proc.returncode, "all_pass": report["all_pass"], "file_bytes": target.stat().st_size,
                "checks": checks, "preview_exists": (out / "preview.png").is_file(),
            }
            write_json(results / f"preflight_{label}.json", report)
        with Image.open(base / "pdf" / "preview.png") as reference_image, Image.open(base / "pdf_outline" / "preview.png") as outline_image:
            reference = reference_image.convert("RGB")
            outlined = outline_image.convert("RGB")
            if reference.size != outlined.size:
                raise AssertionError("Embedded and outlined preview dimensions differ")
            channel_means = ImageStat.Stat(ImageChops.difference(reference, outlined)).mean
            outline_pixel_mae = sum(channel_means) / (3.0 * 255.0)
        outline_visual_ok = outline_pixel_mae < 0.08
        metrics["outline_reference_mean_abs_pixel_difference"] = outline_pixel_mae
        metrics["outline_visual_similarity"] = outline_visual_ok
        invalid = base / "invalid.py"
        write_text(invalid, "VALUE = 1\n")
        bad_out = base / "bad"
        bad = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "export_artwork.py"), str(examples / "requirements_pdf.json"), str(invalid), str(bad_out)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60, check=False,
        )
        bad_report = read_json(bad_out / "preflight.json") if (bad_out / "preflight.json").is_file() else {}
        negative_ok = bad.returncode == 2 and bad_report.get("all_pass") is False and bad_report.get("checks", {}).get("export_execution", {}).get("pass") is False

        bitmap_script = base / "low_resolution_bitmap.py"
        write_text(bitmap_script, "import matplotlib.pyplot as plt\nimport numpy as np\ndef make_figure():\n    fig, ax = plt.subplots()\n    ax.imshow(np.arange(256).reshape(16, 16), cmap='viridis')\n    ax.set_title('Synthetic low-resolution control')\n    return fig\n")
        bitmap_out = base / "bitmap_bad"
        bitmap = subprocess.run(
            [sys.executable, str(entrypoint), str(examples / "requirements_pdf.json"), str(bitmap_script), str(bitmap_out)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, check=False,
        )
        bitmap_report = read_json(bitmap_out / "preflight.json") if (bitmap_out / "preflight.json").is_file() else {}
        bitmap_rejected = bitmap.returncode == 0 and bitmap_report.get("all_pass") is False and bitmap_report.get("checks", {}).get("dpi", {}).get("pass") is False
        negative_ok = negative_ok and bitmap_rejected
    write_json(results / "negative_controls.json", {"passed": negative_ok, "missing_make_figure_exit": bad.returncode, "low_resolution_bitmap_rejected": bitmap_rejected, "failure_was_recorded": bool(bad_report)})
    metrics["negative_controls_passed"] = negative_ok
    metrics["official_root_entrypoint"] = root_entry_ok
    metrics["per_case_timeout_seconds"] = 120
    metrics["passed"] = negative_ok and root_entry_ok and outline_visual_ok and all(v["all_pass"] for v in metrics["exports"].values())
    write_json(results / "metrics.json", metrics)
    write_json(results / "validation.json", {"valid": metrics["passed"], "measured_files_reopened": True, "official_cases_run": False})
    write_json(results / "result.json", {"case_id": "synthetic-export-demo", "status": "success" if metrics["passed"] else "partial", "synthetic_demo": True, "artifacts": {"metrics": "metrics.json"}, "uncertainty": ["Local synthetic checks are not official benchmark results."]})
    write_text(ROOT / "execution" / "run.txt", "Official root entrypoint: TIFF, PDF, EPS, outlined PDF and outlined EPS exports re-read within a 120-second per-case timeout; see metrics and preflight reports.\n")
    print(json.dumps(metrics, ensure_ascii=False))
    return 0 if metrics["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
