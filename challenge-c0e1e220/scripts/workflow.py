"""Official CLI entrypoint for statistical analysis and interpretation."""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, List

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from common_case import (  # noqa: E402
    discover_files,
    init_result,
    mirror_contract_outputs,
    read_json,
    sha256_file,
    write_json,
    write_text,
)
from stats_core import analyze_table, load_tabular  # noqa: E402


def _render_report(case_id: Any, analysis: Dict[str, Any], meta: Dict[str, Any]) -> str:
    lines = [
        f"# Statistical Analysis and Interpretation Report — {case_id}",
        "",
        f"- Source: `{meta.get('source')}` | Rows: **{analysis['rows']}** | Grouping column: `{analysis.get('selected_group_column')}`",
        "- Missing/sentinel values are **excluded per analysis** (never coerced to 0).",
        "",
        "## 1. Descriptive Statistics",
        "",
        "| Variable | n | Missing | Mean | SD | Median | IQR | 95% CI (Mean) |",
        "|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    for col, d in analysis["overall_descriptives"].items():
        if d.get("n", 0) == 0:
            lines.append(f"| {col} | 0 | {analysis['missing_counts_excluded_not_zeroed'].get(col, 0)} | - | - | - | - | - |")
        else:
            lines.append(
                f"| {col} | {d['n']} | {analysis['missing_counts_excluded_not_zeroed'].get(col, 0)} | "
                f"{d['mean']} | {d['sd']} | {d['median']} | {d['iqr']} | {d['ci95_mean']} |"
            )

    lines += ["", "## 2. Assumption Checks, Inferential Tests, and Effect Sizes", ""]
    if not analysis["group_comparisons"]:
        lines.append("No multi-group comparison column detected.")
    for col, res in analysis["group_comparisons"].items():
        lines.append(f"### Outcome: `{col}`")
        lines.append(f"- Selected method: `{res.get('selected_test')}` | p-value: **{res.get('p_value')}**")
        if "effect_sizes" in res:
            lines.append(f"- Effect sizes: `{json.dumps(res['effect_sizes'], ensure_ascii=False)}`")
        if "ci95_mean_diff" in res:
            lines.append(f"- Mean difference: **{res['mean_diff']}**, 95% CI: `{res['ci95_mean_diff']}` ({res.get('ci95_mean_diff_method', 'Welch t interval')})")
        if "pairwise_posthoc" in res:
            lines.append("")
            lines.append("| Pair | Mean Diff | Hedges g | Cliff delta | p_raw | p_holm | p_fdr_bh |")
            lines.append("|---|---:|---:|---:|---:|---:|---:|")
            for p in res["pairwise_posthoc"]:
                lines.append(f"| {p['pair']} | {p['mean_diff']} | {p['hedges_g']} | {p['cliffs_delta']} | {p['p_raw']} | {p['p_holm']} | {p['p_fdr_bh']} |")
        lines.append("")

    if analysis["correlations"]:
        lines += ["## 3. Continuous Associations", "", "| Pair | n | Pearson r (95% CI) | Pearson p | Spearman rho | Spearman p | R^2 |", "|---|---:|---|---:|---:|---:|---:|"]
        for c in analysis["correlations"]:
            if c.get("status"):
                continue
            lines.append(f"| {c['variables'][0]} ~ {c['variables'][1]} | {c['n']} | {c['pearson_r']} {c['pearson_ci95']} | {c['pearson_p']} | {c['spearman_rho']} | {c['spearman_p']} | {c['r_squared']} |")
        lines.append("")

    lines += [
        "## 4. Interpretation Limits",
        "",
        "- Statistical significance does not imply practical importance; inspect effect sizes and 95% CI width.",
        "- Observational correlations do not establish causality.",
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
    result["change_log"].append("Initialized honest partial result before statistical analysis.")
    write_json(out_dir / "result.json", result)
    files = discover_files(input_dir, case, (".csv", ".tsv", ".json", ".sqlite", ".db", ".sqlite3"), sources)
    write_json(work_dir / "preparation.json", {"case_id": result["case_id"], "files": [str(p) for p in files]})
    print(json.dumps({"status": "prepared", "case_id": result["case_id"], "files": len(files)}))
    return 0


def run_analyze(input_dir: Path, work_dir: Path, out_dir: Path, sources: List[str], group_col: str | None, value_col: str | None) -> int:
    case_path = input_dir / "case.json"
    if not case_path.is_file():
        print(json.dumps({"status": "failed", "error": f"Missing case.json at {case_path}"}))
        return 2
    case = read_json(case_path)
    result = init_result(case)
    files = discover_files(input_dir, case, (".csv", ".tsv", ".json", ".sqlite", ".db", ".sqlite3"), sources)
    data_files = [p for p in files if not (p.suffix.lower() == ".json" and any(k in p.stem.lower() for k in ("dict", "schema", "config")))]
    if not data_files:
        result["status"] = "failed"
        result["uncertainty"].append("No tabular or SQLite dataset found in /input.")
        write_json(out_dir / "result.json", result)
        return 2

    target = data_files[0]
    cols, rows, meta = load_tabular(target)
    if not cols or not rows:
        result["status"] = "partial"
        result["uncertainty"].append(f"Dataset {target.name} has zero rows.")
        write_json(out_dir / "result.json", result)
        return 0

    gcol = group_col or case.get("group_col") or case.get("group_column")
    vcol = value_col or case.get("value_col") or case.get("target_column")
    analysis = analyze_table(cols, rows, group_col=gcol, value_col=vcol)

    stats_json = out_dir / "stats_results.json"
    report_md = out_dir / "statistical_report.md"
    repro_script = out_dir / "reproduce_analysis.py"
    write_json(stats_json, {"case_id": result["case_id"], "metadata": meta, "analysis": analysis})
    write_text(report_md, _render_report(result["case_id"], analysis, meta))
    write_text(
        repro_script,
        f"# Reproducible analysis call\n# Run: python /skills/weekly-skill/scripts/workflow.py analyze --input /input --work /app/work --out /app/output\n",
    )

    artifacts = {"stats_results.json": stats_json, "statistical_report.md": report_md, "reproduce_analysis.py": repro_script}
    mirror_contract_outputs(result, case, out_dir, artifacts)

    result["status"] = "success" if (analysis["overall_descriptives"] or analysis["group_comparisons"]) else "partial"
    result["sources"] = [{"path": str(p), "sha256": sha256_file(p)} for p in files]
    result["artifacts"] = {k: v.name for k, v in artifacts.items()}
    if any(v > 0 for v in analysis["missing_counts_excluded_not_zeroed"].values()):
        result["uncertainty"].append("Missing or sentinel values were excluded per variable rather than imputed.")
    result["change_log"].append(
        f"Analyzed {target.name} ({analysis['rows']} rows): {len(analysis['overall_descriptives'])} numeric vars, "
        f"{len(analysis['group_comparisons'])} group comparisons, {len(analysis['correlations'])} correlations."
    )
    write_json(work_dir / "analysis_snapshot.json", analysis)
    write_json(out_dir / "result.json", result)
    print(json.dumps({"status": result["status"], "case_id": result["case_id"], "rows": analysis["rows"]}, ensure_ascii=False))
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
    stats_path = out_dir / "stats_results.json"
    report_path = out_dir / "statistical_report.md"
    if stats_path.is_file() and report_path.is_file():
        st = read_json(stats_path)["analysis"]
        txt = report_path.read_text(encoding="utf-8")
        for col, d in st.get("overall_descriptives", {}).items():
            if d.get("n", 0) > 0 and str(d["mean"]) not in txt:
                errors.append(f"mean mismatch in report for {col}")
    validation = {"valid": not errors, "errors": errors, "case_id": result.get("case_id")}
    write_json(out_dir / "validation.json", validation)
    print(json.dumps(validation, ensure_ascii=False))
    return 0 if not errors else 2


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Statistical analysis and interpretation workflow")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("prepare", "analyze", "validate"):
        p = sub.add_parser(name)
        p.add_argument("--input", type=Path, default=Path("/input"))
        p.add_argument("--work", type=Path, default=Path("/app/work"))
        p.add_argument("--out", type=Path, default=Path("/app/output"))
        p.add_argument("--source", action="append", default=[])
        if name == "analyze":
            p.add_argument("--group-col", default=None)
            p.add_argument("--value-col", default=None)
    args = parser.parse_args(argv)
    try:
        if args.command == "prepare":
            return run_prepare(args.input, args.work, args.out, args.source)
        if args.command == "analyze":
            return run_analyze(args.input, args.work, args.out, args.source, args.group_col, args.value_col)
        return run_validate(args.input, args.out)
    except Exception as exc:
        print(json.dumps({"status": "failed", "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
