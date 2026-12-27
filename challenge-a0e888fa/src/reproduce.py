"""Reproduce synthetic cleaning, negative controls, and determinism checks locally."""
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
from clean_core import clean_dataset  # noqa: E402
from workflow import main as wf_main  # noqa: E402


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    examples = ROOT / "examples"
    results = ROOT / "execution" / "results"
    results.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="repro_clean_") as tmp:
        t = Path(tmp)
        w1, o1 = t / "w1", t / "o1"
        w2, o2 = t / "w2", t / "o2"
        assert wf_main(["prepare", "--input", str(examples), "--work", str(w1), "--out", str(o1)]) == 0
        early = read_json(o1 / "result.json")
        assert early["status"] == "partial"

        assert wf_main(["clean", "--input", str(examples), "--work", str(w1), "--out", str(o1)]) == 0
        assert wf_main(["validate", "--input", str(examples), "--out", str(o1)]) == 0

        assert wf_main(["clean", "--input", str(examples), "--work", str(w2), "--out", str(o2)]) == 0
        det_ok = all(
            _sha(o1 / fn) == _sha(o2 / fn)
            for fn in ("cleaned_data.csv", "data_quality_report.json", "data_quality_report.md", "cleaning_changelog.json")
        )

        # Negative controls
        missing_dir = t / "missing_in"
        missing_dir.mkdir()
        rc_missing = wf_main(["clean", "--input", str(missing_dir), "--work", str(t / "wm"), "--out", str(t / "om")])

        empty_dir = t / "empty_in"
        empty_dir.mkdir()
        write_json(empty_dir / "case.json", {"case_id": "neg-empty", "output_contract": {"cleaned_table": "cleaned_data.csv"}})
        (empty_dir / "empty.csv").write_text("sample_id,conc\n", encoding="utf-8")
        rc_empty = wf_main(["clean", "--input", str(empty_dir), "--work", str(t / "we"), "--out", str(t / "oe")])
        empty_res = read_json(t / "oe" / "result.json")

        rep = read_json(o1 / "data_quality_report.json")
        # A declared sample key alone cannot authorize deletion of conflicting
        # repeated measurements; both observations must survive by default.
        conflict = clean_dataset(
            ["sample_id", "value"],
            [{"sample_id": "S1", "value": "1.0"}, {"sample_id": "S1", "value": "2.0"}],
            workorder={"primary_key": ["sample_id"]},
        )
        conflict_ok = conflict["rows_out"] == 2 and conflict["duplicates_removed"] == 0 and sum(conflict["unresolved_issue_counts"].values()) == 1
        duplicate_missing = clean_dataset(["sample_id", "value"], [{"sample_id": "S1", "value": "NA"}, {"sample_id": "S1", "value": "NA"}])
        duplicate_missing_ok = duplicate_missing["rows_out"] == 1 and duplicate_missing["pre_dedup_classified_nulls"]["value"] == 2 and duplicate_missing["removed_missing_breakdown"]["value"]["missing_entry"] == 1 and duplicate_missing["post_clean_nulls"]["value"] == 1 and duplicate_missing["field_level_reconciliation"]["value"]["passed"]
        zero_key = clean_dataset(["sample_id", "value"], [{"sample_id": "0", "value": "1"}, {"sample_id": "0", "value": "1"}], workorder={"primary_key": "sample_id"})
        zero_key_ok = zero_key["rows_out"] == 1 and zero_key["duplicates_removed"] == 1
        invalid_date = clean_dataset(["date"], [{"date": "2024-02-30"}], dictionary={"columns": {"date": {"type": "date"}}})
        invalid_date_ok = invalid_date["unresolved_issue_counts"].get("date:invalid_date") == 1 and invalid_date["cleaned_rows"][0]["date"] == "2024-02-30"

        unresolved_dir = t / "unresolved"
        unresolved_dir.mkdir()
        write_json(unresolved_dir / "case.json", {
            "case_id": "unmapped-and-conflict", "data_file": "data.csv",
            "data_dictionary": {"columns": {"sample_id": {"type": "text"}, "value": {"type": "numeric", "source_unit": "mystery", "target_unit": "mg/L"}}},
            "workorder": {"primary_key": "sample_id"},
        })
        (unresolved_dir / "data.csv").write_text("sample_id,value\nS1,1\nS1,2\n", encoding="utf-8")
        unresolved_rc = wf_main(["clean", "--input", str(unresolved_dir), "--work", str(t / "wu"), "--out", str(t / "ou")])
        unresolved_result = read_json(t / "ou" / "result.json")
        unresolved_report = read_json(t / "ou" / "data_quality_report.json")
        unresolved_status_ok = unresolved_rc == 0 and unresolved_result["status"] == "partial" and unresolved_report["unresolved_issue_counts"].get("value:unmapped_unit") == 2 and unresolved_report["unresolved_issue_counts"].get("conflicting_primary_key_retained") == 1
        unit_metadata = clean_dataset(["value", "unit"], [{"value": "5", "unit": "mystery"}], dictionary={"columns": {"value": {"type": "numeric", "target_unit": "mg/L"}, "unit": {"type": "text"}}})
        unit_metadata_ok = unit_metadata["cleaned_rows"][0]["value"] == 5.0 and unit_metadata["cleaned_rows"][0]["unit"] == "mystery" and unit_metadata["unresolved_issue_counts"].get("value:unmapped_unit") == 1 and not unit_metadata["unit_conversions"]

        extra_cell_dir = t / "extra_cell"
        extra_cell_dir.mkdir()
        write_json(extra_cell_dir / "case.json", {"case_id": "extra-cell-data-loss", "data_file": "wide.csv"})
        (extra_cell_dir / "wide.csv").write_text("a,b\n1,2,3\n", encoding="utf-8")
        extra_rc = wf_main(["clean", "--input", str(extra_cell_dir), "--work", str(t / "wextra"), "--out", str(t / "oextra")])
        extra_ok = extra_rc == 2 and read_json(t / "oextra" / "result.json")["status"] == "failed" and not (t / "oextra" / "cleaned_data.csv").exists()
        duplicate_header_dir = t / "duplicate_header"
        duplicate_header_dir.mkdir()
        write_json(duplicate_header_dir / "case.json", {"case_id": "duplicate-header", "data_file": "dup.csv"})
        (duplicate_header_dir / "dup.csv").write_text("a,a\n1,2\n", encoding="utf-8")
        duplicate_header_rc = wf_main(["clean", "--input", str(duplicate_header_dir), "--work", str(t / "wdh"), "--out", str(t / "odh")])
        duplicate_header_ok = duplicate_header_rc == 2 and read_json(t / "odh" / "result.json")["status"] == "failed"

        replay_env = os.environ.copy()
        replay_env["SKILL_ROOT"] = str(ROOT)
        replay = subprocess.run([sys.executable, str(o1 / "reproduce_cleaning.py"), "--input", str(examples), "--work", str(t / "replay_work"), "--out", str(t / "replay_output")], env=replay_env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=120)
        replay_ok = replay.returncode == 0 and _sha(t / "replay_output" / "cleaned_data.csv") == _sha(o1 / "cleaned_data.csv")
        tampered = t / "tampered"
        shutil.copytree(o1, tampered)
        with (tampered / "cleaned_data.csv").open("a", encoding="utf-8", newline="") as fh:
            fh.write("tampered,1,,\n")
        tamper_rc = wf_main(["validate", "--input", str(examples), "--work", str(t / "wt"), "--out", str(tampered)])
        tamper_ok = tamper_rc == 2
        edge_checks = {
            "duplicate_missing_reconciled": duplicate_missing_ok, "numeric_zero_primary_key": zero_key_ok,
            "invalid_date_flagged_not_normalized": invalid_date_ok, "unresolved_units_and_conflicts_partial": unresolved_status_ok,
            "failed_unit_conversion_preserves_unit_metadata": unit_metadata_ok,
            "extra_csv_cell_refused_not_discarded": extra_ok, "duplicate_header_refused": duplicate_header_ok,
            "executable_replay_identical": replay_ok, "tampered_output_rejected": tamper_ok,
        }
        res = read_json(o1 / "result.json")
        val = read_json(o1 / "validation.json")
        neg = {
            "passed": rc_missing == 2 and rc_empty == 0 and empty_res["status"] == "partial" and det_ok and conflict_ok and all(edge_checks.values()),
            "missing_input_exit": rc_missing,
            "empty_table_status": empty_res["status"],
            "conflicting_repeated_measurements_retained": conflict_ok,
            "determinism_equal_sha256": det_ok,
        }
        metrics = {
            "synthetic_demo": True,
            "rows_in": rep["rows_in"],
            "rows_out": rep["rows_out"],
            "duplicates_removed": rep["duplicates_removed"],
            "unit_conversions": len(rep["unit_conversions"]),
            "outlier_flags": len(rep["outlier_flags"]),
            "consistency_passed": rep["consistency_check"]["passed"],
            "determinism_passed": det_ok,
            "negative_controls_passed": neg["passed"],
            "edge_case_checks_passed": all(edge_checks.values()),
        }
        for fn in ("cleaned_data.csv", "data_quality_report.json", "data_quality_report.md", "cleaning_changelog.json", "cleaning_rules.json", "reproduce_cleaning.py", "cleaning_manifest.json", "result.json", "validation.json"):
            (results / fn).write_text((o1 / fn).read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
        write_json(results / "negative_controls.json", neg)
        write_json(results / "edge_case_checks.json", {"passed": all(edge_checks.values()), "checks": edge_checks})
        write_json(results / "metrics.json", metrics)
        write_text(
            ROOT / "execution" / "run.txt",
            f"reproduce: case_id={res['case_id']} status={res['status']} valid={val['valid']} "
            f"rows={rep['rows_in']}->{rep['rows_out']} det={det_ok} neg={neg['passed']}\n",
        )
        print(json.dumps({"metrics": metrics, "negative_controls": neg, "edge_case_checks": edge_checks}, ensure_ascii=False))
        return 0 if (val["valid"] and neg["passed"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
