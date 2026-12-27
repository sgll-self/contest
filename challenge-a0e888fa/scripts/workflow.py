"""Official CLI entrypoint for scientific data cleaning and quality auditing."""
from __future__ import annotations

import argparse
import csv
import json
import platform
import sys
from pathlib import Path
from typing import Any, Dict, List

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from clean_core import DEFAULT_SENTINELS, MISSING_TOKENS, clean_dataset, load_table  # noqa: E402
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
        f"- Consistency check: **{summary['consistency_check']['passed']}**; row arithmetic: **{summary['consistency_check']['row_arithmetic_passed']}** (`{summary['consistency_check']['rows_in_minus_dedup_equals_rows_out']}`); field-level missing reconciliation: **{summary['consistency_check']['field_level_missing_reconciliation_passed']}**",
        "",
        "## Field-Level Missing / Sentinel Classification (Not Imputed)",
        "",
        "| Column | Pre-dedup classification | Removed with duplicates | Retained classification | Post-clean Nulls | Reconciled |",
        "|---|---|---:|---|---:|---|",
    ]
    for col in summary["columns"]:
        bd = summary["missing_breakdown"].get(col, {})
        removed = summary["removed_missing_breakdown"].get(col, {})
        retained = summary["post_clean_missing_breakdown"].get(col, {})
        reconciled = summary["field_level_reconciliation"][col]["passed"]
        lines.append(f"| {col} | {json.dumps(bd, ensure_ascii=False) if bd else 'none'} | {json.dumps(removed, ensure_ascii=False) if removed else '0'} | {json.dumps(retained, ensure_ascii=False) if retained else 'none'} | {summary['post_clean_nulls'].get(col, 0)} | {reconciled} |")
    lines += [
        "",
        f"## Unit Conversions ({len(summary['unit_conversions'])})",
        "",
        f"## Outlier Flags ({len(summary['outlier_flags'])})",
        "",
        f"## Duplicate Groups ({len(summary['duplicate_groups'])})",
        "",
        f"## Unresolved QC Issues ({sum(summary['unresolved_issue_counts'].values())})",
        "",
        f"`{json.dumps(summary['unresolved_issue_counts'], ensure_ascii=False)}`. Unmapped units, invalid dates and retained key conflicts require review and preclude an unqualified success status.",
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
    if sources:
        auxiliary_json = [p for p in discover_files(input_dir, case, (".json",), None) if any(k in p.stem.lower() for k in ("dict", "schema", "glossary", "workorder", "rule", "config"))]
        all_files = list(dict.fromkeys(all_files + auxiliary_json))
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
    replay_script = out_dir / "reproduce_cleaning.py"
    manifest_path = out_dir / "cleaning_manifest.json"

    _write_csv(cleaned_csv, summary["columns"], summary["cleaned_rows"])
    report_payload = {k: v for k, v in summary.items() if k != "cleaned_rows"}
    report_payload["table_metadata"] = meta
    write_json(report_json, report_payload)
    write_text(report_md, _render_report_md(result["case_id"], summary, meta))
    write_json(changelog_json, {"case_id": result["case_id"], "changes": summary["change_records"]})
    write_json(rules_json, {
        "schema_version": "scientific-cleaning-rules-1.1", "dictionary_used": bool(dictionary), "workorder_used": bool(workorder),
        "dictionary": dictionary, "workorder": workorder, "column_rename_map": summary["column_rename_map"],
        "missing_tokens": sorted(MISSING_TOKENS), "default_numeric_sentinels": sorted(DEFAULT_SENTINELS),
        "rule_inventory": ["classify_missing_lod_sentinel_without_imputation", "declared_unit_conversion_only", "date_iso8601_with_invalid_date_flag", "physical_bounds_and_3IQR_flag_retained", "canonical_key_exact_or_explicit_conflict_dedup", "field_level_missing_reconciliation"],
    })
    try:
        source_argument = str(target.relative_to(input_dir))
    except ValueError:
        source_argument = target.name
    replay_text = '''"""Re-run the recorded deterministic cleaning against the original input."""
import argparse
import json
import os
from pathlib import Path
import runpy
import sys

SOURCE = json.loads(r''' + repr(json.dumps(source_argument, ensure_ascii=False)) + ''')
parser = argparse.ArgumentParser()
parser.add_argument("--input", default="/input")
parser.add_argument("--work", default="/app/work")
parser.add_argument("--out", default="/app/output")
args = parser.parse_args()
roots = [Path(os.environ["SKILL_ROOT"]) if os.environ.get("SKILL_ROOT") else None, Path("/skills/weekly-skill"), Path(__file__).resolve().parents[2]]
entry = next((root / "scripts" / "workflow.py" for root in roots if root is not None and (root / "scripts" / "workflow.py").is_file()), None)
if entry is None:
    raise SystemExit("Set SKILL_ROOT to the installed weekly-skill directory.")
sys.argv = [str(entry), "clean", "--input", args.input, "--work", args.work, "--out", args.out, "--source", SOURCE]
runpy.run_path(str(entry), run_name="__main__")
'''
    write_text(replay_script, replay_text)
    manifest = {
        "schema_version": "scientific-cleaning-manifest-1.0", "case_id": result["case_id"],
        "source": source_argument, "source_sha256": sha256_file(target), "source_encoding": meta.get("encoding"),
        "dictionary_used": bool(dictionary), "workorder_used": bool(workorder), "python_version": platform.python_version(),
        "cleaned_data_sha256": sha256_file(cleaned_csv), "quality_report_sha256": sha256_file(report_json),
        "replay_arguments": ["--source", source_argument],
    }
    write_json(manifest_path, manifest)

    artifacts = {
        "cleaned_data.csv": cleaned_csv,
        "data_quality_report.json": report_json,
        "data_quality_report.md": report_md,
        "cleaning_changelog.json": changelog_json,
        "cleaning_rules.json": rules_json,
        "reproduce_cleaning.py": replay_script,
        "cleaning_manifest.json": manifest_path,
    }
    mirror_contract_outputs(result, case, out_dir, artifacts)

    unresolved = summary["unresolved_issue_counts"]
    semantic_gap = not bool(dictionary)
    decode_problem = int(meta.get("decode_replacements") or 0) > 0
    result["status"] = "partial" if (unresolved or semantic_gap or decode_problem or not summary["consistency_check"]["passed"]) else "success"
    result["sources"] = [{"path": str(p), "sha256": sha256_file(p)} for p in all_files]
    result["artifacts"] = {k: str(v.name) for k, v in artifacts.items()}
    if semantic_gap:
        result["uncertainty"].append("No data dictionary was resolved; automatic field semantics require review, so the result is partial.")
    if decode_problem:
        result["uncertainty"].append(f"Text decoding required {meta.get('decode_replacements')} replacement characters; verify the original encoding before downstream use.")
    if meta.get("padded_short_rows"):
        result["uncertainty"].append(f"Rows with missing trailing cells were padded as missing and audited: {meta['padded_short_rows']}")
    if unresolved:
        result["uncertainty"].append(f"Unresolved QC issues require review: {json.dumps(unresolved, ensure_ascii=False)}")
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
        for col, reconciliation in rep.get("field_level_reconciliation", {}).items():
            if not reconciliation.get("passed"):
                errors.append(f"missing-value reconciliation failed for {col}")
        cleaned_path = out_dir / "cleaned_data.csv"
        if not cleaned_path.is_file():
            errors.append("cleaned_data.csv missing")
        else:
            with cleaned_path.open("r", encoding="utf-8", newline="") as fh:
                cleaned_rows = list(csv.DictReader(fh))
            if len(cleaned_rows) != rep.get("rows_out"):
                errors.append("cleaned CSV row count differs from quality report")
            for col in rep.get("columns", []):
                observed = sum(1 for row in cleaned_rows if row.get(col, "") == "")
                if observed != rep.get("post_clean_nulls", {}).get(col):
                    errors.append(f"post-clean null count differs from CSV for {col}")
        manifest_path = out_dir / "cleaning_manifest.json"
        if not manifest_path.is_file():
            errors.append("cleaning_manifest.json missing")
        else:
            manifest = read_json(manifest_path)
            if cleaned_path.is_file() and manifest.get("cleaned_data_sha256") != sha256_file(cleaned_path):
                errors.append("cleaned CSV hash differs from manifest")
            source_path = input_dir / str(manifest.get("source", ""))
            if source_path.is_file() and manifest.get("source_sha256") != sha256_file(source_path):
                errors.append("source hash differs from manifest")
        replay_path = out_dir / "reproduce_cleaning.py"
        if not replay_path.is_file() or "runpy.run_path" not in replay_path.read_text(encoding="utf-8"):
            errors.append("executable cleaning replay missing")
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
        message = f"{type(exc).__name__}: {exc}"
        try:
            case = read_json(args.input / "case.json") if (args.input / "case.json").is_file() else {}
            result = init_result(case)
            result["status"] = "failed"
            result["uncertainty"].append(message)
            write_json(args.out / "result.json", result)
        except Exception:
            pass
        print(json.dumps({"status": "failed", "error": message}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
