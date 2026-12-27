"""Multi-step pipeline orchestrator: ingest -> clean -> stats -> visualize -> backfill report."""
from __future__ import annotations

import argparse
import csv
import importlib.metadata
import json
import platform
import sys
from pathlib import Path
from typing import Any, Dict, List

from PIL import Image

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
from stats_core import analyze_table  # noqa: E402
from viz_core import render_chart, select_chart_spec  # noqa: E402


def _find_aux_json(files: List[Path], keywords: tuple[str, ...]) -> Dict[str, Any]:
    for path in files:
        if path.suffix.lower() == ".json" and any(key in path.stem.lower() for key in keywords):
            obj = read_json(path)
            if isinstance(obj, dict):
                return obj
    return {}


def _write_clean_csv(path: Path, cols: List[str], rows: List[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    export_cols = cols + ["_source_row", "_qc_flags"]
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=export_cols)
        w.writeheader()
        for r in rows:
            w.writerow({k: (";".join(r[k]) if k == "_qc_flags" else ("" if r.get(k) is None else r.get(k))) for k in export_cols})


def _to_str_rows(cols: List[str], rows: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    return [{c: ("" if r.get(c) is None else str(r.get(c))) for c in cols} for r in rows]


def _backfill_report(case_id: Any, step_log: List[Dict[str, Any]], clean_sum: Dict[str, Any], stats_sum: Dict[str, Any], viz_audit: Dict[str, Any]) -> str:
    lines = [
        f"# Multistep Scientific Analysis Report — {case_id}",
        "",
        "All numbers below are programmatically backfilled from verified step artifacts.",
        "",
        "## Step Execution Ledger",
        "",
        "| Step | Status | Summary |",
        "|---|---|---|",
    ]
    for s in step_log:
        lines.append(f"| {s['step']} | {s['status']} | {s['summary']} |")

    lines += [
        "",
        "## 1. Ingestion & Cleaning Summary",
        "",
        f"- Rows ingested: **{clean_sum['rows_in']}** | Duplicates removed: **{clean_sum['duplicates_removed']}** | Rows retained: **{clean_sum['rows_out']}**",
        f"- Row and every-field missing reconciliation: **{clean_sum['consistency_check']['passed']}** (row arithmetic={clean_sum['consistency_check'].get('row_arithmetic_passed')}; field reconciliation={clean_sum['consistency_check'].get('field_level_missing_reconciliation_passed')})",
        f"- Unresolved QC issues: `{json.dumps(clean_sum.get('unresolved_issue_counts', {}), ensure_ascii=False)}`",
        "",
        "## 2. Statistical Results (Cleaned Data Only)",
        "",
        "| Variable | n | Mean | SD | Median | IQR |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for col, d in stats_sum["overall_descriptives"].items():
        if d.get("n", 0) > 0:
            lines.append(f"| {col} | {d['n']} | {d['mean']} | {d['sd']} | {d['median']} | {d['iqr']} |")
    for col, cmp in stats_sum["group_comparisons"].items():
        lines.append(f"\n- Group comparison on `{col}`: `{cmp.get('selected_test')}` statistic={cmp.get('statistic')}, df={cmp.get('df')}, raw p={cmp.get('p_value')}, Holm={cmp.get('across_outcomes_p_holm')}, BH={cmp.get('across_outcomes_p_fdr_bh')}, effect/CI=`{json.dumps(cmp.get('effect_sizes', {}), ensure_ascii=False)}`")

    lines += [
        "",
        "## 3. Visualization Audit",
        "",
        f"- Chart type: `{viz_audit['chart_type']}` | Plotted observations: **{viz_audit['plotted_observations']}**",
        f"- Palette: {viz_audit['colorblind_safe_palette']} | Error bar rule: {viz_audit['error_bar_definition']}",
        f"- Mapping/export checks: `{json.dumps(viz_audit.get('consistency_checks', {}), ensure_ascii=False)}` / `{json.dumps(viz_audit.get('export_checks', {}), ensure_ascii=False)}`",
        f"- Visualization limitations: {viz_audit.get('limitations') or 'none recorded by mechanical checks'}",
        "",
    ]
    return "\n".join(lines)


def run_prepare(input_dir: Path, work_dir: Path, out_dir: Path, sources: List[str]) -> int:
    case_path = input_dir / "case.json"
    if not case_path.is_file():
        print(json.dumps({"status": "failed", "error": f"Missing case.json at {case_path}"}))
        return 2
    case = read_json(case_path)
    result = init_result(case)
    result["change_log"].append("Initialized honest partial result for multistep pipeline.")
    write_json(out_dir / "result.json", result)
    files = discover_files(input_dir, case, (".csv", ".tsv", ".json", ".sqlite", ".db", ".sqlite3"), sources)
    write_json(work_dir / "steps" / "step_0_prepare.json", {"case_id": result["case_id"], "files": [str(p) for p in files]})
    print(json.dumps({"status": "prepared", "case_id": result["case_id"], "files": len(files)}))
    return 0


def run_pipeline(input_dir: Path, work_dir: Path, out_dir: Path, sources: List[str], group_col: str | None, value_col: str | None) -> int:
    case_path = input_dir / "case.json"
    if not case_path.is_file():
        print(json.dumps({"status": "failed", "error": f"Missing case.json at {case_path}"}))
        return 2
    case = read_json(case_path)
    task_text = (input_dir / "task.md").read_text(encoding="utf-8", errors="replace") if (input_dir / "task.md").is_file() else ""
    result = init_result(case)
    steps_dir = work_dir / "steps"
    step_log: List[Dict[str, Any]] = []

    files = discover_files(input_dir, case, (".csv", ".tsv", ".json", ".sqlite", ".db", ".sqlite3"), sources)
    data_files = [p for p in files if not (p.suffix.lower() == ".json" and any(k in p.stem.lower() for k in ("dict", "schema", "config", "workorder", "rule")))]
    if not data_files:
        result["status"] = "failed"
        result["uncertainty"].append("No tabular or SQLite file found in /input.")
        write_json(out_dir / "result.json", result)
        return 2

    target = data_files[0]
    cols, raw_rows, meta = load_table(target)
    step_log.append({"step": "1_ingest", "status": "ok" if raw_rows else "empty", "summary": f"{target.name}: {len(raw_rows)} rows, {len(cols)} cols"})
    write_json(steps_dir / "step_1_ingest.json", {"meta": meta, "rows": len(raw_rows), "cols": cols})
    if not cols or not raw_rows:
        result["status"] = "partial"
        result["uncertainty"].append("Empty dataset.")
        write_json(out_dir / "result.json", result)
        return 0

    dictionary = case.get("data_dictionary") or _find_aux_json(files, ("dict", "schema", "glossary"))
    workorder = case.get("workorder") or _find_aux_json(files, ("workorder", "rule", "config"))
    clean_sum = clean_dataset(cols, raw_rows, dictionary=dictionary, workorder=workorder)
    cleaned_csv = out_dir / "cleaned_data.csv"
    _write_clean_csv(cleaned_csv, clean_sum["columns"], clean_sum["cleaned_rows"])
    clean_meta = {k: v for k, v in clean_sum.items() if k != "cleaned_rows"}
    write_json(steps_dir / "step_2_clean.json", clean_meta)
    clean_step_ok = clean_sum["consistency_check"]["passed"] and not clean_sum.get("unresolved_issue_counts")
    step_log.append({"step": "2_clean", "status": "ok" if clean_step_ok else "partial", "summary": f"{clean_sum['rows_in']}->{clean_sum['rows_out']} rows, dedup={clean_sum['duplicates_removed']}, unresolved={clean_sum.get('unresolved_issue_counts', {})}"})

    clean_str_rows = _to_str_rows(clean_sum["columns"], clean_sum["cleaned_rows"])
    gcol = group_col or case.get("group_col") or case.get("group_column")
    vcol = value_col or case.get("value_col") or case.get("target_column")
    stage_errors: List[str] = []
    stats_json = out_dir / "stats_results.json"
    try:
        stats_sum = analyze_table(clean_sum["columns"], clean_str_rows, group_col=gcol, value_col=vcol)
        write_json(stats_json, {"case_id": result["case_id"], "analysis": stats_sum})
        write_json(steps_dir / "step_3_stats.json", stats_sum)
        step_log.append({"step": "3_stats", "status": "ok", "summary": f"{len(stats_sum['overall_descriptives'])} vars, {len(stats_sum['group_comparisons'])} comparisons"})
    except Exception as exc:
        stats_sum = {"rows": clean_sum["rows_out"], "overall_descriptives": {}, "group_comparisons": {}, "correlations": [], "selected_group_column": gcol, "error": f"{type(exc).__name__}: {exc}"}
        stage_errors.append(f"Statistics failed: {type(exc).__name__}: {exc}")
        write_json(stats_json, {"case_id": result["case_id"], "analysis": stats_sum})
        write_json(steps_dir / "step_3_stats.json", stats_sum)
        step_log.append({"step": "3_stats", "status": "partial", "summary": stats_sum["error"]})

    try:
        viz_spec = select_chart_spec(clean_sum["columns"], clean_str_rows, task_text=task_text, group_col=gcol or stats_sum.get("selected_group_column"), y_col=vcol)
        units = case.get("units") if isinstance(case.get("units"), dict) else {}
        viz_audit = render_chart(clean_sum["columns"], clean_str_rows, viz_spec, out_dir, units=units, title=str(case.get("title") or result["case_id"]))
        write_json(steps_dir / "step_4_viz.json", {"spec": viz_spec, "audit": viz_audit})
        viz_step_ok = viz_audit["data_visual_consistency_passed"] and not viz_audit.get("limitations")
        if viz_audit.get("limitations"):
            stage_errors.extend(f"Visualization limitation: {item}" for item in viz_audit["limitations"])
        step_log.append({"step": "4_visualize", "status": "ok" if viz_step_ok else "partial", "summary": f"{viz_spec['chart_type']} ({viz_audit['plotted_observations']} obs), limitations={viz_audit.get('limitations', [])}"})
    except Exception as exc:
        viz_audit = {"chart_type": "not_generated", "plotted_observations": 0, "colorblind_safe_palette": "not_generated", "error_bar_definition": "not_generated", "plotted_stats": {}, "exports": {}, "data_visual_consistency_passed": False, "error": f"{type(exc).__name__}: {exc}"}
        stage_errors.append(f"Visualization failed: {type(exc).__name__}: {exc}")
        write_json(steps_dir / "step_4_viz.json", viz_audit)
        step_log.append({"step": "4_visualize", "status": "partial", "summary": viz_audit["error"]})

    report_md = out_dir / "analysis_report.md"
    audit_json = out_dir / "pipeline_audit.json"
    report_text = _backfill_report(result["case_id"], step_log, clean_meta, stats_sum, viz_audit)
    write_text(report_md, report_text)

    cross_check = {
        "clean_rows_match_stats_rows": clean_sum["rows_out"] == stats_sum["rows"],
        "field_level_cleaning_reconciliation": clean_sum["consistency_check"].get("field_level_missing_reconciliation_passed", False),
        "no_unresolved_cleaning_issues": not clean_sum.get("unresolved_issue_counts"),
        "viz_data_visual_consistency": viz_audit.get("data_visual_consistency_passed", False),
        "viz_no_unresolved_limitations": not viz_audit.get("limitations"),
        "report_contains_rows_out": str(clean_sum["rows_out"]) in report_text,
        "report_contains_plotted_obs": str(viz_audit["plotted_observations"]) in report_text,
        "all_steps_ok": all(s["status"] == "ok" for s in step_log),
    }
    cross_check["passed"] = all(cross_check.values())
    write_json(audit_json, {"case_id": result["case_id"], "steps": step_log, "clean": clean_meta, "viz": viz_audit, "cross_step_consistency": cross_check})
    step_log.append({"step": "5_backfill_audit", "status": "ok" if cross_check["passed"] else "partial", "summary": f"consistency={cross_check['passed']}"})

    artifacts = {
        "cleaned_data.csv": cleaned_csv,
        "stats_results.json": stats_json,
        "figure.png": out_dir / "figure.png",
        "figure.svg": out_dir / "figure.svg",
        "figure.pdf": out_dir / "figure.pdf",
        "analysis_report.md": report_md,
        "pipeline_audit.json": audit_json,
    }
    manifest_path = out_dir / "analysis_manifest.json"
    replay_tail = ["run"]
    for source in sources:
        replay_tail += ["--source", source]
    if group_col:
        replay_tail += ["--group-col", group_col]
    if value_col:
        replay_tail += ["--value-col", value_col]
    try:
        matplotlib_version = importlib.metadata.version("matplotlib")
    except importlib.metadata.PackageNotFoundError:
        matplotlib_version = None
    manifest = {
        "schema_version": "multistep-analysis-manifest-1.0", "case_id": result["case_id"],
        "target": str(target), "source_sha256": {str(path): sha256_file(path) for path in files},
        "resolved_arguments": {"sources": sources, "group_col": group_col, "value_col": value_col},
        "replay_arguments": replay_tail[1:], "python_version": platform.python_version(), "matplotlib_version": matplotlib_version,
        "artifact_sha256": {name: sha256_file(path) for name, path in artifacts.items() if path.is_file()},
    }
    write_json(manifest_path, manifest)
    replay_path = out_dir / "reproduce_pipeline.py"
    replay_text = '''"""Replay the complete ingest-clean-statistics-figure-report pipeline."""
import argparse
import json
import os
from pathlib import Path
import runpy
import sys

TAIL = json.loads(r''' + repr(json.dumps(replay_tail[1:], ensure_ascii=False)) + ''')
parser = argparse.ArgumentParser()
parser.add_argument("--input", default="/input")
parser.add_argument("--work", default="/app/work")
parser.add_argument("--out", default="/app/output")
args = parser.parse_args()
roots = [Path(os.environ["SKILL_ROOT"]) if os.environ.get("SKILL_ROOT") else None, Path("/skills/weekly-skill"), Path(__file__).resolve().parents[2]]
entry = next((root / "scripts" / "workflow.py" for root in roots if root is not None and (root / "scripts" / "workflow.py").is_file()), None)
if entry is None:
    raise SystemExit("Set SKILL_ROOT to the installed weekly-skill directory.")
sys.argv = [str(entry), "run", "--input", args.input, "--work", args.work, "--out", args.out] + TAIL
runpy.run_path(str(entry), run_name="__main__")
'''
    write_text(replay_path, replay_text)
    artifacts["analysis_manifest.json"] = manifest_path
    artifacts["reproduce_pipeline.py"] = replay_path
    mirror_contract_outputs(result, case, out_dir, artifacts)
    result["status"] = "success" if cross_check["passed"] else "partial"
    result["sources"] = [{"path": str(p), "sha256": sha256_file(p)} for p in files]
    result["uncertainty"].extend(stage_errors)
    result["artifacts"] = {k: v.name for k, v in artifacts.items() if v.is_file()}
    result["change_log"].append(f"Completed 5-step pipeline on {target.name}: {clean_sum['rows_in']}->{clean_sum['rows_out']} rows, consistency={cross_check['passed']}.")
    write_json(out_dir / "result.json", result)
    print(json.dumps({"status": result["status"], "case_id": result["case_id"], "consistency": cross_check["passed"]}, ensure_ascii=False))
    return 0


def run_validate(input_dir: Path, out_dir: Path) -> int:
    case = read_json(input_dir / "case.json")
    result = read_json(out_dir / "result.json")
    audit = read_json(out_dir / "pipeline_audit.json")
    errors: List[str] = []
    if result.get("case_id") != case.get("case_id", case.get("id")):
        errors.append("case_id mismatch")
    if not audit.get("cross_step_consistency", {}).get("passed"):
        errors.append("cross_step_consistency failed")
    cleaned_path = out_dir / "cleaned_data.csv"
    if not cleaned_path.is_file():
        errors.append("cleaned_data.csv missing")
    else:
        with cleaned_path.open("r", encoding="utf-8-sig", newline="") as fh:
            cleaned_rows = list(csv.DictReader(fh))
        if len(cleaned_rows) != audit.get("clean", {}).get("rows_out"):
            errors.append("independent cleaned CSV row count mismatch")
        for col, expected_nulls in audit.get("clean", {}).get("post_clean_nulls", {}).items():
            observed = sum(1 for row in cleaned_rows if row.get(col, "").strip() == "")
            if observed != expected_nulls:
                errors.append(f"independent post-clean null mismatch: {col}: {observed} != {expected_nulls}")
    stats_path = out_dir / "stats_results.json"
    if not stats_path.is_file() or read_json(stats_path).get("analysis", {}).get("rows") != audit.get("clean", {}).get("rows_out"):
        errors.append("statistics row count does not match cleaned data")
    viz = audit.get("viz", {})
    if not viz.get("data_visual_consistency_passed") or (viz.get("consistency_checks") and not all(viz["consistency_checks"].values())):
        errors.append("data-visual mapping checks failed")
    if viz.get("export_checks") and not all(viz["export_checks"].values()):
        errors.append("figure export checks failed")
    png_path = out_dir / "figure.png"
    if not png_path.is_file():
        errors.append("figure.png missing")
    else:
        with Image.open(png_path) as image:
            dpi = image.info.get("dpi", (0.0, 0.0))
            if min(dpi) < 299.0 or image.width < 300 or image.height < 300:
                errors.append("figure PNG lacks native 300-DPI publication pixels")
    pdf_path = out_dir / "figure.pdf"
    if not pdf_path.is_file() or pdf_path.read_bytes()[:4] != b"%PDF":
        errors.append("figure.pdf missing or invalid")
    report_path = out_dir / "analysis_report.md"
    if not report_path.is_file():
        errors.append("analysis_report.md missing")
    else:
        report = report_path.read_text(encoding="utf-8")
        if str(audit.get("clean", {}).get("rows_out")) not in report or str(viz.get("plotted_observations")) not in report:
            errors.append("report does not contain verified row/plotted counts")
    manifest_path = out_dir / "analysis_manifest.json"
    if not manifest_path.is_file():
        errors.append("analysis_manifest.json missing")
    else:
        manifest = read_json(manifest_path)
        for name, expected_hash in manifest.get("artifact_sha256", {}).items():
            artifact = out_dir / name
            if Path(name).name != name:
                errors.append(f"unsafe manifest artifact path: {name}")
            elif not artifact.is_file() or sha256_file(artifact) != expected_hash:
                errors.append(f"pipeline artifact hash mismatch: {name}")
        for source, expected_hash in manifest.get("source_sha256", {}).items():
            source_path = Path(source)
            if not source_path.is_file() or sha256_file(source_path) != expected_hash:
                errors.append(f"source hash mismatch or unavailable: {source}")
    replay_path = out_dir / "reproduce_pipeline.py"
    if not replay_path.is_file() or "runpy.run_path" not in replay_path.read_text(encoding="utf-8"):
        errors.append("executable pipeline replay missing")
    validation = {"valid": not errors, "errors": errors, "case_id": result.get("case_id"), "independent_csv_export_hash_checks": True}
    write_json(out_dir / "validation.json", validation)
    print(json.dumps(validation, ensure_ascii=False))
    return 0 if not errors else 2


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Multistep scientific data analysis workflow")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("prepare", "run", "validate"):
        p = sub.add_parser(name)
        p.add_argument("--input", type=Path, default=Path("/input"))
        p.add_argument("--work", type=Path, default=Path("/app/work"))
        p.add_argument("--out", type=Path, default=Path("/app/output"))
        p.add_argument("--source", action="append", default=[])
        if name == "run":
            p.add_argument("--group-col", default=None)
            p.add_argument("--value-col", default=None)
    args = parser.parse_args(argv)
    try:
        if args.command == "prepare":
            return run_prepare(args.input, args.work, args.out, args.source)
        if args.command == "run":
            return run_pipeline(args.input, args.work, args.out, args.source, args.group_col, args.value_col)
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
