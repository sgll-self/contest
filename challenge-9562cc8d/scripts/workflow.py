"""Official CLI entrypoint for scientific data visualization."""
from __future__ import annotations

import argparse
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

from common_case import (  # noqa: E402
    discover_files,
    init_result,
    mirror_contract_outputs,
    read_json,
    sha256_file,
    write_json,
    write_text,
)
from viz_core import load_tabular, render_chart, select_chart_spec  # noqa: E402


def _caption_md(case_id: Any, spec: Dict[str, Any], audit: Dict[str, Any], meta: Dict[str, Any]) -> str:
    lines = [
        f"# Figure Caption & Design Rationale — {case_id}",
        "",
        f"- **Source Data**: `{meta.get('source')}` (N={audit['plotted_observations']} plotted observations; missing/sentinel values excluded).",
        f"- **Selected Chart**: `{spec['chart_type']}` — {spec['rationale']}",
        f"- **Encoding & Accessibility**: {audit['colorblind_safe_palette']}.",
        f"- **Error Bars / Summary**: {audit['error_bar_definition']}.",
        "",
        "## Rejected Chart Alternatives",
        "",
    ]
    for alt in spec.get("rejected_alternatives", []):
        lines.append(f"- `{alt['chart']}`: {alt['reason']}")
    lines += [
        "",
        "## Data-to-Visual Verification",
        "",
        f"```json\n{json.dumps(audit['plotted_stats'], ensure_ascii=False, indent=2)}\n```",
        "",
        f"- Consistency checks: `{json.dumps(audit.get('consistency_checks', {}), ensure_ascii=False)}`",
        f"- Export checks: `{json.dumps(audit.get('export_checks', {}), ensure_ascii=False)}`",
        f"- Export metadata: `{json.dumps(audit.get('export_metadata', {}), ensure_ascii=False)}`",
        f"- Limitations: {audit.get('limitations') or 'none recorded by these mechanical checks; scientific interpretation still requires review'}",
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
    result["change_log"].append("Initialized honest partial result before figure generation.")
    write_json(out_dir / "result.json", result)
    files = discover_files(input_dir, case, (".csv", ".tsv", ".json", ".sqlite", ".db", ".sqlite3"), sources)
    write_json(work_dir / "preparation.json", {"case_id": result["case_id"], "files": [str(p) for p in files]})
    print(json.dumps({"status": "prepared", "case_id": result["case_id"], "files": len(files)}))
    return 0


def run_plot(
    input_dir: Path,
    work_dir: Path,
    out_dir: Path,
    sources: List[str],
    group_col: str | None,
    x_col: str | None,
    y_col: str | None,
    chart_type: str | None,
) -> int:
    case_path = input_dir / "case.json"
    if not case_path.is_file():
        print(json.dumps({"status": "failed", "error": f"Missing case.json at {case_path}"}))
        return 2
    case = read_json(case_path)
    task_text = (input_dir / "task.md").read_text(encoding="utf-8", errors="replace") if (input_dir / "task.md").is_file() else ""
    result = init_result(case)

    files = discover_files(input_dir, case, (".csv", ".tsv", ".json", ".sqlite", ".db", ".sqlite3"), sources)
    data_files = [p for p in files if not (p.suffix.lower() == ".json" and any(k in p.stem.lower() for k in ("dict", "schema", "config")))]
    if not data_files:
        result["status"] = "failed"
        result["uncertainty"].append("No dataset found to plot.")
        write_json(out_dir / "result.json", result)
        return 2

    target = data_files[0]
    cols, rows, meta = load_tabular(target)
    if not cols or not rows:
        result["status"] = "partial"
        result["uncertainty"].append(f"Dataset {target.name} is empty.")
        write_json(out_dir / "result.json", result)
        return 0

    spec = select_chart_spec(
        cols, rows, task_text=task_text,
        group_col=group_col or case.get("group_col"),
        x_col=x_col or case.get("x_col"),
        y_col=y_col or case.get("y_col"),
        chart_type=chart_type or case.get("chart_type"),
    )
    units = case.get("units") if isinstance(case.get("units"), dict) else {}
    title = str(case.get("title") or result["case_id"])
    audit = render_chart(cols, rows, spec, out_dir, units=units, title=title)

    audit_path = out_dir / "chart_audit.json"
    cap_path = out_dir / "figure_caption.md"
    script_path = out_dir / "plot_reproduce.py"
    manifest_path = out_dir / "figure_manifest.json"
    write_json(audit_path, {"case_id": result["case_id"], "spec": spec, "audit": audit})
    write_text(cap_path, _caption_md(result["case_id"], spec, audit, meta))
    try:
        source_argument = str(target.relative_to(input_dir))
    except ValueError:
        source_argument = target.name
    replay_tail = ["--source", source_argument, "--chart-type", spec["chart_type"]]
    for flag, key in (("--group-col", "group_col"), ("--x-col", "x_col"), ("--y-col", "y_col")):
        if spec.get(key):
            replay_tail += [flag, str(spec[key])]
    replay_text = '''"""Re-run the recorded figure specification against the original data."""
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
sys.argv = [str(entry), "plot", "--input", args.input, "--work", args.work, "--out", args.out] + TAIL
runpy.run_path(str(entry), run_name="__main__")
'''
    write_text(script_path, replay_text)
    try:
        matplotlib_version = importlib.metadata.version("matplotlib")
    except importlib.metadata.PackageNotFoundError:
        matplotlib_version = None
    manifest = {
        "schema_version": "scientific-figure-manifest-1.0", "case_id": result["case_id"],
        "source": source_argument, "source_sha256": sha256_file(target), "resolved_spec": spec,
        "replay_arguments": replay_tail, "python_version": platform.python_version(), "matplotlib_version": matplotlib_version,
        "artifact_sha256": {name: sha256_file(out_dir / name) for name in ("figure.png", "figure.svg", "figure.pdf", "chart_audit.json") if (out_dir / name).is_file()},
    }
    write_json(manifest_path, manifest)

    artifacts = {
        "figure.png": out_dir / "figure.png",
        "figure.svg": out_dir / "figure.svg",
        "figure.pdf": out_dir / "figure.pdf",
        "chart_audit.json": audit_path,
        "figure_caption.md": cap_path,
        "plot_reproduce.py": script_path,
        "figure_manifest.json": manifest_path,
    }
    mirror_contract_outputs(result, case, out_dir, artifacts)

    result["status"] = "success" if audit["data_visual_consistency_passed"] and not audit.get("limitations") else "partial"
    result["sources"] = [{"path": str(p), "sha256": sha256_file(p)} for p in files]
    result["artifacts"] = {k: v.name for k, v in artifacts.items() if v.is_file()}
    result["uncertainty"].extend(audit.get("limitations", []))
    result["change_log"].append(f"Generated {spec['chart_type']} figure ({audit['plotted_observations']} obs) with PNG/SVG/PDF and consistency audit.")
    write_json(work_dir / "viz_summary.json", {"spec": spec, "audit": audit})
    write_json(out_dir / "result.json", result)
    print(json.dumps({"status": result["status"], "case_id": result["case_id"], "chart_type": spec["chart_type"], "obs": audit["plotted_observations"]}, ensure_ascii=False))
    return 0


def run_validate(input_dir: Path, out_dir: Path) -> int:
    case = read_json(input_dir / "case.json")
    result = read_json(out_dir / "result.json")
    errors: List[str] = []
    if result.get("case_id") != case.get("case_id", case.get("id")):
        errors.append("case_id mismatch")
    audit_path = out_dir / "chart_audit.json"
    if not audit_path.is_file():
        errors.append("chart_audit.json missing")
    else:
        a = read_json(audit_path)["audit"]
        if not a.get("data_visual_consistency_passed"):
            errors.append("data_visual_consistency_passed is false")
        if a.get("consistency_checks") and not all(a["consistency_checks"].values()):
            errors.append("one or more data-visual consistency checks failed")
        if a.get("export_checks") and not all(a["export_checks"].values()):
            errors.append("one or more figure export checks failed")
        for kind in ("png", "svg", "pdf"):
            p = out_dir / Path(a["exports"].get(kind, "")).name
            if not p.is_file() or p.stat().st_size == 0:
                errors.append(f"missing or empty {kind} export")
            elif kind == "png":
                with Image.open(p) as image:
                    dpi = image.info.get("dpi", (0.0, 0.0))
                    if min(dpi) < 299.0 or image.width < 300 or image.height < 300:
                        errors.append("PNG does not contain native 300-DPI publication pixels")
            elif kind == "pdf" and p.read_bytes()[:4] != b"%PDF":
                errors.append("invalid PDF header")
        manifest_path = out_dir / "figure_manifest.json"
        if not manifest_path.is_file():
            errors.append("figure_manifest.json missing")
        else:
            manifest = read_json(manifest_path)
            source_relative = manifest.get("source")
            source_path = input_dir / str(source_relative or "")
            if not source_relative or not source_path.is_file():
                errors.append("manifest source data missing")
            elif manifest.get("source_sha256") != sha256_file(source_path):
                errors.append("source data hash differs from figure manifest")
            for name, expected_hash in manifest.get("artifact_sha256", {}).items():
                artifact = out_dir / name
                if not artifact.is_file() or sha256_file(artifact) != expected_hash:
                    errors.append(f"figure artifact hash mismatch: {name}")
        replay_path = out_dir / "plot_reproduce.py"
        if not replay_path.is_file() or "runpy.run_path" not in replay_path.read_text(encoding="utf-8"):
            errors.append("executable plot replay missing")
    validation = {"valid": not errors, "errors": errors, "case_id": result.get("case_id")}
    write_json(out_dir / "validation.json", validation)
    print(json.dumps(validation, ensure_ascii=False))
    return 0 if not errors else 2


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Scientific data visualization workflow")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("prepare", "plot", "validate"):
        p = sub.add_parser(name)
        p.add_argument("--input", type=Path, default=Path("/input"))
        p.add_argument("--work", type=Path, default=Path("/app/work"))
        p.add_argument("--out", type=Path, default=Path("/app/output"))
        p.add_argument("--source", action="append", default=[])
        if name == "plot":
            p.add_argument("--group-col", default=None)
            p.add_argument("--x-col", default=None)
            p.add_argument("--y-col", default=None)
            p.add_argument("--chart-type", default=None)
    args = parser.parse_args(argv)
    try:
        if args.command == "prepare":
            return run_prepare(args.input, args.work, args.out, args.source)
        if args.command == "plot":
            return run_plot(args.input, args.work, args.out, args.source, args.group_col, args.x_col, args.y_col, args.chart_type)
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
