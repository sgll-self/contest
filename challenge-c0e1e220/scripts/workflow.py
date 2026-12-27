"""Official CLI entrypoint for statistical analysis and interpretation."""
from __future__ import annotations

import argparse
import importlib.metadata
import json
import platform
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
        if res.get("excluded_groups"):
            lines.append(f"- Groups excluded from inference for insufficient valid n: `{json.dumps(res['excluded_groups'], ensure_ascii=False)}`. Their observations remain in the descriptive audit and are not silently imputed.")
        lines.append(f"- Selected method: `{res.get('selected_test')}` | statistic: **{res.get('statistic')}** | df: **{res.get('df')}** | raw p-value: **{res.get('p_value')}**")
        if res.get("across_outcomes_p_holm") is not None:
            lines.append(f"- Across-outcome multiplicity ({res.get('across_outcomes_multiplicity_family_size')} outcomes): Holm p={res.get('across_outcomes_p_holm')}; BH-FDR p={res.get('across_outcomes_p_fdr_bh')}.")
        assumptions = res.get("assumptions", {})
        normal_p = {name: check.get("p_value") for name, check in assumptions.get("normality", {}).items()}
        if normal_p:
            lines.append(f"- Assumptions: normality p-values `{json.dumps(normal_p)}`; median-centered Levene p={assumptions.get('homogeneity', {}).get('p_value')}. These diagnostics do not prove an assumption is true.")
        if res.get("interpretation"):
            lines.append(f"- Estimand and interpretation: {res['interpretation']}")
        alpha_decision = "rejects" if res.get("p_value") is not None and res["p_value"] < 0.05 else "does not reject"
        lines.append(f"- At alpha=0.05 the primary test {alpha_decision} the null hypothesis; non-rejection is not proof of equivalence or absence of an effect.")
        if "effect_sizes" in res:
            lines.append(f"- Effect sizes: `{json.dumps(res['effect_sizes'], ensure_ascii=False)}`")
        if "ci95_mean_diff" in res:
            lines.append(f"- Mean difference: **{res['mean_diff']}**, 95% CI: `{res['ci95_mean_diff']}` ({res.get('ci95_mean_diff_method', 'Welch t interval')})")
        if res.get("hodges_lehmann_shift"):
            hl = res["hodges_lehmann_shift"]
            lines.append(f"- Hodges-Lehmann shift: **{hl.get('estimate')}**, 95% CI: `{hl.get('ci95')}`; {hl.get('method')}.")
        if "pairwise_posthoc" in res:
            lines.append("")
            lines.append("| Pair | Mean Diff | Hedges g | Cliff delta | p_raw | p_holm | p_fdr_bh |")
            lines.append("|---|---:|---:|---:|---:|---:|---:|")
            for p in res["pairwise_posthoc"]:
                lines.append(f"| {p['pair']} | {p['mean_diff']} | {p['hedges_g']} | {p['cliffs_delta']} | {p['p_raw']} | {p['p_holm']} | {p['p_fdr_bh']} |")
        lines.append("")

    if analysis["correlations"]:
        lines += ["## 3. Continuous Associations", "", "All pairwise correlations form one multiplicity family for Pearson and one for Spearman. OLS slopes are simple linear associations, not adjusted multivariable effects.", "", "| Pair | n | Pearson r (95% CI) | Pearson p | Pearson Holm p | Spearman rho | Spearman Holm p | OLS slope (95% CI) | R^2 |", "|---|---:|---|---:|---:|---:|---:|---|---:|"]
        for c in analysis["correlations"]:
            if c.get("status"):
                continue
            lines.append(f"| {c['variables'][0]} ~ {c['variables'][1]} | {c['n']} | {c['pearson_r']} {c['pearson_ci95']} | {c['pearson_p']} | {c.get('pearson_p_holm')} | {c['spearman_rho']} | {c.get('spearman_p_holm')} | {c['ols_slope']} {c['ols_slope_ci95']} | {c['r_squared']} |")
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
    try:
        source_argument = str(target.relative_to(input_dir))
    except ValueError:
        source_argument = target.name
    replay_tail = ["--source", source_argument]
    if analysis.get("selected_group_column"):
        replay_tail += ["--group-col", analysis["selected_group_column"]]
    if vcol:
        replay_tail += ["--value-col", vcol]
    repro_script_text = '''"""Re-run the recorded statistical analysis against the original input."""
import argparse
import json
import os
from pathlib import Path
import runpy
import sys

TAIL = json.loads(r''' + repr(json.dumps(replay_tail, ensure_ascii=False)) + ''')
parser = argparse.ArgumentParser()
parser.add_argument("--input", default="/input")
parser.add_argument("--work", default="/app/work")
parser.add_argument("--out", default="/app/output")
args = parser.parse_args()
roots = [Path(os.environ["SKILL_ROOT"]) if os.environ.get("SKILL_ROOT") else None, Path("/skills/weekly-skill"), Path(__file__).resolve().parents[2]]
entry = next((root / "scripts" / "workflow.py" for root in roots if root is not None and (root / "scripts" / "workflow.py").is_file()), None)
if entry is None:
    raise SystemExit("Set SKILL_ROOT to the installed weekly-skill directory.")
sys.argv = [str(entry), "analyze", "--input", args.input, "--work", args.work, "--out", args.out] + TAIL
runpy.run_path(str(entry), run_name="__main__")
'''
    write_text(repro_script, repro_script_text)
    try:
        scipy_version = importlib.metadata.version("scipy")
    except importlib.metadata.PackageNotFoundError:
        scipy_version = None
    manifest = {
        "case_id": result["case_id"], "source": source_argument, "source_sha256": sha256_file(target),
        "rows": analysis["rows"], "resolved_group_column": analysis.get("selected_group_column"),
        "requested_value_column": vcol, "replay_arguments": replay_tail,
        "python_version": platform.python_version(), "scipy_version": scipy_version,
        "stats_results_sha256": sha256_file(stats_json),
    }
    manifest_path = out_dir / "analysis_manifest.json"
    write_json(manifest_path, manifest)

    artifacts = {"stats_results.json": stats_json, "statistical_report.md": report_md, "reproduce_analysis.py": repro_script, "analysis_manifest.json": manifest_path}
    mirror_contract_outputs(result, case, out_dir, artifacts)

    excluded = {name: comparison.get("excluded_groups") for name, comparison in analysis["group_comparisons"].items() if comparison.get("excluded_groups")}
    has_results = bool(analysis["overall_descriptives"] or analysis["group_comparisons"])
    result["status"] = "partial" if excluded else ("success" if has_results else "partial")
    result["sources"] = [{"path": str(p), "sha256": sha256_file(p)} for p in files]
    result["artifacts"] = {k: v.name for k, v in artifacts.items()}
    if any(v > 0 for v in analysis["missing_counts_excluded_not_zeroed"].values()):
        result["uncertainty"].append("Missing or sentinel values were excluded per variable rather than imputed.")
    if excluded:
        result["uncertainty"].append(f"Groups with fewer than two valid observations were excluded from inference and retained in the audit: {json.dumps(excluded, ensure_ascii=False)}")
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
        manifest_path = out_dir / "analysis_manifest.json"
        if not manifest_path.is_file():
            errors.append("analysis_manifest.json missing")
        else:
            manifest = read_json(manifest_path)
            if manifest.get("stats_results_sha256") != sha256_file(stats_path):
                errors.append("stats_results.json hash differs from analysis manifest")
        replay_path = out_dir / "reproduce_analysis.py"
        if not replay_path.is_file() or "runpy.run_path" not in replay_path.read_text(encoding="utf-8"):
            errors.append("executable analysis replay is missing")
        txt = report_path.read_text(encoding="utf-8")
        for col, d in st.get("overall_descriptives", {}).items():
            if d.get("n", 0) > 0 and str(d["mean"]) not in txt:
                errors.append(f"mean mismatch in report for {col}")
        for col, comparison in st.get("group_comparisons", {}).items():
            if comparison.get("p_value") is not None and str(comparison["p_value"]) not in txt:
                errors.append(f"p-value mismatch in report for {col}")
            if comparison.get("selected_test") == "welch_anova" and comparison.get("sensitivity", {}).get("welch_anova", {}).get("status") != "ok":
                errors.append(f"Welch ANOVA selected without a valid statistic for {col}")
        for association in st.get("correlations", []):
            if not association.get("status") and association.get("pearson_p_holm") is not None and str(association["pearson_p_holm"]) not in txt:
                errors.append(f"adjusted correlation p-value mismatch for {association.get('variables')}")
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
