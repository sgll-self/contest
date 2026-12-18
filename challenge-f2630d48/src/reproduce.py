"""Run the synthetic bilingual-label example and an incomplete-map negative control."""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from common_case import read_json, write_json, write_text  # noqa: E402
from workflow import main as workflow  # noqa: E402


def main() -> int:
    examples = ROOT / "examples"
    results = ROOT / "execution" / "results"
    results.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="label_repro_") as tmp:
        base = Path(tmp)
        inp, work, out = base / "input", base / "work", base / "output"
        inp.mkdir()
        for name in ("case.json", "label_map.json"):
            shutil.copyfile(examples / name, inp / name)
        shutil.copyfile(examples / "labels.svg.txt", inp / "labels.svg")
        if workflow(["prepare", "--input", str(inp), "--work", str(work), "--out", str(out)]) != 0:
            return 1
        if workflow(["correct", "--input", str(inp), "--work", str(work), "--out", str(out)]) != 0:
            return 1
        valid_rc = workflow(["validate", "--input", str(inp), "--out", str(out)])
        audit = read_json(out / "label_audit.json")
        result = read_json(out / "result.json")
        negative_in = base / "negative_input"
        negative_in.mkdir()
        shutil.copyfile(inp / "labels.svg", negative_in / "labels.svg")
        write_json(negative_in / "case.json", {"case_id": "missing-label-negative", "synthetic_demo": True})
        write_json(negative_in / "label_map.json", {"language": "en", "replacements": [{"id": "not-present", "after": "Must not pass"}]})
        negative_rc = workflow(["correct", "--input", str(negative_in), "--work", str(base / "nw"), "--out", str(base / "no")])
        negative_validation = workflow(["validate", "--input", str(negative_in), "--out", str(base / "no")])
        negative_result = read_json(base / "no" / "result.json")
        negative_ok = negative_rc == 0 and negative_validation == 2 and negative_result["status"] == "partial"
        expected = {"dose": ["Catalyst loading", "催化剂负载量"], "unit": ["µmol L⁻¹"]}
        actual = {item["id"]: item["actual_lines"] for item in audit["labels"]}
        metrics = {
            "synthetic_demo": True, "exact_bilingual_and_unicode": actual == expected,
            "all_targets_found": audit["all_targets_found"], "non_target_geometry_preserved": audit["non_target_geometry_preserved"],
            "non_target_text_preserved": audit["non_target_text_preserved"], "no_estimated_overlap": not audit["estimated_text_overlaps"],
            "preview_rendered": audit["render"]["rendered"], "renderer": audit["render"].get("renderer"),
            "validation_exit": valid_rc, "missing_target_honestly_partial": negative_ok,
            "one_requested_language_version": result["language_version"] == "bilingual" and result["figure_files"] == ["corrected.svg"],
        }
        metrics["passed"] = all(v for k, v in metrics.items() if k not in {"synthetic_demo", "renderer", "validation_exit", "passed"}) and valid_rc == 0
        for name in ("result.json", "label_audit.json", "validation.json"):
            shutil.copyfile(out / name, results / name)
        write_json(results / "metrics.json", metrics)
        write_json(results / "negative_controls.json", {"passed": negative_ok, "correct_exit": negative_rc, "validate_exit": negative_validation})
    write_text(ROOT / "execution" / "run.txt", "Synthetic bilingual labels and Unicode units were actually replaced in SVG and rendered; non-target structures were compared.\n")
    print(json.dumps(metrics, ensure_ascii=False))
    return 0 if metrics["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
