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


def preview_mae(reference_dir: Path, candidate_dir: Path) -> float:
    with Image.open(reference_dir / "preview.png") as reference_image, Image.open(candidate_dir / "preview.png") as candidate_image:
        reference = reference_image.convert("RGB")
        candidate = candidate_image.convert("RGB")
        if reference.size != candidate.size:
            raise AssertionError("Embedded and outlined preview dimensions differ")
        channel_means = ImageStat.Stat(ImageChops.difference(reference, candidate)).mean
        return sum(channel_means) / (3.0 * 255.0)


def main() -> int:
    examples = ROOT / "examples"
    results = ROOT / "execution" / "results"
    results.mkdir(parents=True, exist_ok=True)
    metrics = {"synthetic_demo": True, "exports": {}, "stress_exports": {}}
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
        outline_pixel_mae = preview_mae(base / "pdf", base / "pdf_outline")
        outline_visual_ok = outline_pixel_mae < 0.08
        metrics["outline_reference_mean_abs_pixel_difference"] = outline_pixel_mae
        metrics["outline_visual_similarity"] = outline_visual_ok

        stress_base = {
            "journal": "Synthetic Stress Letters", "file_name": "stress.pdf", "format": "PDF",
            "width_mm": 89, "max_height_mm": 240, "dpi": 300, "color_mode": None,
            "compression": None, "transparency_allowed": False, "fonts": "embed",
            "min_line_width_pt": 0.5, "max_file_size_mb": 25,
        }
        stress_cases = {
            "stress_tiff_cmyk": ({"file_name": "cmyk.tif", "format": "TIFF", "color_mode": "CMYK", "compression": None, "dpi": 600, "fonts": None, "min_line_width_pt": None}, "cmyk.tif"),
            "stress_tiff_gray": ({"file_name": "gray.tiff", "format": "TIFF", "color_mode": "Grayscale", "compression": "LZW", "dpi": 1200, "fonts": None, "min_line_width_pt": None}, "gray.tiff"),
            "stress_pdf_embed": ({}, "stress.pdf"),
            "stress_pdf_outline": ({"file_name": "outline.pdf", "fonts": "outline"}, "outline.pdf"),
            "stress_pdf_transparent": ({"file_name": "transparent.pdf", "transparency_allowed": True}, "transparent.pdf"),
            "stress_eps_embed": ({"file_name": "embedded.eps", "format": "EPS"}, "embedded.eps"),
            "stress_eps_outline": ({"file_name": "outline.eps", "format": "EPS", "fonts": "outline"}, "outline.eps"),
            "stress_pdf_short": ({"file_name": "short.pdf", "max_height_mm": 35}, "short.pdf"),
        }
        for label, (changes, output_name) in stress_cases.items():
            requirement = dict(stress_base)
            requirement.update(changes)
            requirement_path = base / f"{label}.json"
            write_json(requirement_path, requirement)
            out = base / label
            proc = subprocess.run(
                [sys.executable, str(entrypoint), str(requirement_path), str(examples / "make_stress_figure.py"), str(out)],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, check=False,
            )
            report_path = out / "preflight.json"
            if proc.returncode != 0 or not report_path.is_file():
                print(proc.stdout + proc.stderr)
                return 1
            report = read_json(report_path)
            metrics["stress_exports"][label] = {
                "exit_code": proc.returncode, "all_pass": report["all_pass"],
                "file_bytes": (out / output_name).stat().st_size,
                "failed_checks": [name for name, item in report["checks"].items() if not item["pass"]],
                "remaining_text_collisions": report.get("export", {}).get("figure_text_layout", {}).get("remaining_collisions", []),
            }
            write_json(results / f"preflight_{label}.json", report)
        stress_pixel_mae = preview_mae(base / "stress_pdf_embed", base / "stress_pdf_outline")
        stress_layout_ok = all(not item["remaining_text_collisions"] for label, item in metrics["stress_exports"].items() if label != "stress_pdf_short")
        short_case = metrics["stress_exports"]["stress_pdf_short"]
        short_rejected = not short_case["all_pass"] and "figure_text_clearance" in short_case["failed_checks"] and bool(short_case["remaining_text_collisions"])
        metrics["stress_outline_reference_mean_abs_pixel_difference"] = stress_pixel_mae
        metrics["stress_layout_collision_free"] = stress_layout_ok
        metrics["stress_short_infeasible_rejected"] = short_rejected
        metrics["stress_passed"] = stress_layout_ok and short_rejected and stress_pixel_mae < 0.08 and all(item["all_pass"] for label, item in metrics["stress_exports"].items() if label != "stress_pdf_short")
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
        bitmap_rejected = bitmap.returncode == 0 and bitmap_report.get("all_pass") is False and bitmap_report.get("checks", {}).get("native_image_dpi", {}).get("pass") is False
        negative_ok = negative_ok and bitmap_rejected
    write_json(results / "negative_controls.json", {"passed": negative_ok, "missing_make_figure_exit": bad.returncode, "low_resolution_bitmap_rejected": bitmap_rejected, "failure_was_recorded": bool(bad_report)})
    metrics["negative_controls_passed"] = negative_ok
    metrics["official_root_entrypoint"] = root_entry_ok
    metrics["per_case_timeout_seconds"] = 120
    metrics["passed"] = negative_ok and root_entry_ok and outline_visual_ok and metrics["stress_passed"] and all(v["all_pass"] for v in metrics["exports"].values())
    write_json(results / "metrics.json", metrics)
    write_json(results / "validation.json", {"valid": metrics["passed"], "measured_files_reopened": True, "official_cases_run": False})
    write_json(results / "result.json", {"case_id": "synthetic-export-demo", "status": "success" if metrics["passed"] else "partial", "synthetic_demo": True, "artifacts": {"metrics": "metrics.json"}, "uncertainty": ["Local synthetic checks are not official benchmark results."]})
    write_text(ROOT / "execution" / "run.txt", "Official root entrypoint: five baseline and eight stress exports re-read within 120 seconds per case. CMYK/gray TIFF, transparency, native/effective DPI, tick widths, multiline math outlining and Figure-text collision controls included; low-native-resolution and missing-function negatives retained.\n")
    print(json.dumps(metrics, ensure_ascii=False))
    return 0 if metrics["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
