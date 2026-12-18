"""Official CLI entrypoint for scientific data cleaning and quality auditing."""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from clean_core import clean_dataset, load_table  # noqa: E402
from common_case import (  # noqa: E402
    discover_files,
    init_result,
    mirror_contract_outputs,
    read_json,
    sha256_file,
    write_json,
    write_text,
)


def _find_aux_json(files: List[Path], keywords: tuple[str, ...]) -> Dict[str, Any]:
    for p in files:
        if p.suffix.lower() == ".json" and any(k in p.stem.lower() for k in keywords):
            obj = read_json(p)
            if isinstance(obj, dict):
                return obj
    return {}


def _write_csv(path: Path, cols: List[str], rows: List[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    export_cols = cols + ["_source_row", "_qc_flags"]
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=export_cols)
        writer.writeheader()
        for r in rows:
            out = {k: (";".join(r[k]) if k == "_qc_flags" else ("" if r.get(k) is None else r.get(k))) for k in export_cols}
            writer.writerow(out)


def _render_report_md(case_id: Any, summary: Dict[str, Any], table_meta: Dict[str, Any]) -> str:
    lines = [
        f"# Data Quality and Cleaning Report — {case_id}",
        "",
        f"- Source file: `{table_meta.get('source_file')}` (encoding: `{table_meta.get('encoding')}`, delimiter: `{table_meta.get('delimiter')}`)",
        f"- Rows in: **{summary['rows_in']}** | Duplicates removed: **{summary['duplicates_removed']}** | Rows out: **{summary['rows_out']}**",
        f"- Consistency check (`rows_in - duplicates_removed == rows_out`): **{summary['consistency_check']['passed']}** (`{summary['consistency_check']['rows_in_minus_dedup_equals_rows_out']}`)",
        "",
        "## Field-Level Missing / Sentinel Classification (Not Imputed)",
        "",
        "| Column | Breakdown | Post-clean Nulls |",
        "|---|---|---:|",
    ]
    for col in summary["columns"]:
        bd = summary["missing_breakdown"].get(col, {})
        lines.append(f"| {col} | {json.dumps(bd, ensure_ascii=False) if bd else 'none'} | {summary['post_clean_nulls'].get(col, 0)} |")
    lines += [
        "",
        f"## Unit Conversions ({len(summary['unit_conversions'])})",
        "",
        f"## Outlier Flags ({len(summary['outlier_flags'])})",
        "",
        f"## Duplicate Groups ({len(summary['duplicate_groups'])})",
        "",
        "All changes are recorded in `cleaning_changelog.json`; missing/LOD/invalid values are preserved as null with QC flags rather than silently imputed.",
        "",
    ]
    return "\n".join(lines)


def run_prepare(input_dir: Path, work_dir: Path, out_dir: Path, sources: List[str] | None) -> int:
    case_path = input_dir / "case.json"
    if not case_path.is_file():
        print(json.dumps({"status": "failed", "error": f"Missing case.json at {case_path}"}))
        return 2
    case = read_json(case_path)
    result = init_result(case)
    result["change_log"].append("Initialized honest partial result from /input/case.json.")
    write_json(out_dir / "result.json", result)

    files = discover_files(input_dir, case, (".csv", ".tsv", ".json", ".md", ".sqlite", ".db", ".sqlite3"), sources)
    manifest = {
        "case_id": result["case_id"],
        "discovered_files": [{"path": str(p), "sha256": sha256_file(p)} for p in files],
    }
    write_json(work_dir / "preparation.json", manifest)
    print(json.dumps({"status": "prepared", "case_id": result["case_id"], "files": len(files)}))
    return 0


def run_clean(input_dir: Path, work_dir: Path, out_dir: Path, sources: List[str] | None) -> int:
    case_path = input_dir / "case.json"
    if not case_path.is_file():
        print(json.dumps({"status": "failed", "error": f"Missing case.json at {case_path}"}))
        return 2
    case = read_json(case_path)
    result = init_result(case)

    all_files = discover_files(input_dir, case, (".csv", ".tsv", ".json", ".md", ".sqlite", ".db", ".sqlite3"), sources)
    aux_files = [p for p in all_files if p.suffix.lower() == ".json"]
    dictionary = case.get("data_dictionary") or _find_aux_json(aux_files, ("dict", "schema", "glossary"))
    workorder = case.get("workorder") or _find_aux_json(aux_files, ("workorder", "rule", "config"))

    data_files = [
        p for p in all_files
        if not (p.suffix.lower() == ".json" and any(k in p.stem.lower() for k in ("dict", "schema", "glossary", "workorder", "rule", "config")))
    ]
    if not data_files:
        result["status"] = "failed"
        result["uncertainty"].append("No tabular input file found in /input.")
        write_json(out_dir / "result.json", result)
        print(json.dumps({"status": "failed", "error": "No tabular data file found"}))
        return 2

    target = data_files[0]
    cols, rows, meta = load_table(target)
    if not cols or not rows:
        result["status"] = "partial"
        result["uncertainty"].append(f"Table {target.name} was empty or unreadable.")
        write_json(out_dir / "result.json", result)
        print(json.dumps({"status": "partial", "warning": "empty table"}))
        return 0

    summary = clean_dataset(cols, rows, dictionary=dictionary, workorder=workorder)
    cleaned_csv = out_dir / "cleaned_data.csv"
    report_json = out_dir / "data_quality_report.json"
    report_md = out_dir / "data_quality_report.md"
    changelog_json = out_dir / "cleaning_changelog.json"
    rules_json = out_dir / "cleaning_rules.json"

    _write_csv(cleaned_csv, summary["columns"], summary["cleaned_rows"])
    report_payload = {k: v for k, v in summary.items() if k != "cleaned_rows"}
    report_payload["table_metadata"] = meta
    write_json(report_json, report_payload)
    write_text(report_md, _render_report_md(result["case_id"], summary, meta))
    write_json(changelog_json, {"case_id": result["case_id"], "changes": summary["change_records"]})
    write_json(rules_json, {"dictionary_used": bool(dictionary), "workorder_used": bool(workorder), "column_rename_map": summary["column_rename_map"]})

    artifacts = {
        "cleaned_data.csv": cleaned_csv,
        "data_quality_report.json": report_json,
        "data_quality_report.md": report_md,
        "cleaning_changelog.json": changelog_json,
        "cleaning_rules.json": rules_json,
    }
    mirror_contract_outputs(result, case, out_dir, artifacts)

    result["status"] = "success" if summary["consistency_check"]["passed"] else "partial"
    result["sources"] = [{"path": str(p), "sha256": sha256_file(p)} for p in all_files]
    result["artifacts"] = {k: str(v.name) for k, v in artifacts.items()}
    if summary["outlier_flags"]:
        result["uncertainty"].append(f"{len(summary['outlier_flags'])} outlier values flagged and retained for domain review.")
    if summary["duplicate_groups"]:
        conflicts = sum(1 for g in summary["duplicate_groups"] if g["value_conflicts"])
        if conflicts:
            result["uncertainty"].append(f"{conflicts} duplicate group(s) had conflicting non-key values; rows are retained unless the workorder explicitly authorized removal.")
    result["change_log"].append(
        f"Cleaned {meta['source_file']}: {summary['rows_in']} -> {summary['rows_out']} rows, "
        f"{len(summary['unit_conversions'])} unit conversions, {len(summary['outlier_flags'])} outlier flags."
    )
    write_json(work_dir / "cleaning_summary.json", report_payload)
    write_json(out_dir / "result.json", result)
    print(json.dumps({"status": result["status"], "case_id": result["case_id"], "rows_out": summary["rows_out"]}, ensure_ascii=False))
    return 0


def run_validate(input_dir: Path, out_dir: Path) -> int:
    case = read_json(input_dir / "case.json")
    result_path = out_dir / "result.json"
    if not result_path.is_file():
        print(json.dumps({"valid": False, "error": "result.json missing"}))
        return 2
    result = read_json(result_path)
    errors: List[str] = []
    if result.get("case_id") != case.get("case_id", case.get("id")):
        errors.append("case_id mismatch")
    if result.get("status") not in {"success", "partial", "failed"}:
        errors.append("invalid status")
    report_path = out_dir / "data_quality_report.json"
    if report_path.is_file():
        rep = read_json(report_path)
        if not rep.get("consistency_check", {}).get("passed"):
            errors.append("consistency check failed")
    validation = {"valid": not errors, "errors": errors, "case_id": result.get("case_id")}
    write_json(out_dir / "validation.json", validation)
    print(json.dumps(validation, ensure_ascii=False))
    return 0 if not errors else 2


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Scientific data cleaning workflow")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("prepare", "clean", "validate"):
        p = sub.add_parser(name)
        p.add_argument("--input", type=Path, default=Path("/input"))
        p.add_argument("--work", type=Path, default=Path("/app/work"))
        p.add_argument("--out", type=Path, default=Path("/app/output"))
        p.add_argument("--source", action="append", default=[])
    args = parser.parse_args(argv)
    try:
        if args.command == "prepare":
            return run_prepare(args.input, args.work, args.out, args.source)
        if args.command == "clean":
            return run_clean(args.input, args.work, args.out, args.source)
        return run_validate(args.input, args.out)
    except Exception as exc:
        print(json.dumps({"status": "failed", "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
