"""CLI for reusable scientific figure-series asset and style unification."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, List

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
from common_case import discover_files, init_result, mirror_contract_outputs, read_json, source_records, write_json  # noqa: E402
from series_core import unify_files  # noqa: E402

EXTS = (".svg", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".json")


def run_prepare(input_dir: Path, work_dir: Path, out_dir: Path) -> int:
    case = read_json(input_dir / "case.json")
    result = init_result(case)
    files = discover_files(input_dir, case, EXTS)
    write_json(out_dir / "result.json", result)
    inventory = {
        "case_id": result["case_id"],
        "files": source_records(files, input_dir),
        "svg_figures": [str(p) for p in files if p.suffix.lower() == ".svg"],
        "raster_assets": [str(p) for p in files if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".gif"}],
        "next": "Inspect the real case and images; confirm work/style_config.json and asset mapping. Generate any required new/replacement figure with the provided image tool before unify.",
    }
    write_json(work_dir / "asset_inventory.json", inventory)
    print(json.dumps({"status": "prepared", "case_id": result["case_id"], "files": len(files), "svg": len(inventory["svg_figures"])}, ensure_ascii=False))
    return 0


def run_unify(input_dir: Path, work_dir: Path, out_dir: Path, style: Path | None) -> int:
    case = read_json(input_dir / "case.json")
    result = init_result(case)
    write_json(out_dir / "result.json", result)
    files = discover_files(input_dir, case, EXTS)
    generated = work_dir / "generated"
    generated_svgs = sorted(generated.rglob("*.svg")) if generated.is_dir() else []
    input_svgs = [p for p in files if p.suffix.lower() == ".svg"]
    # Generated replacements supersede an input file with the same name; other
    # input figures remain in the series. No generated scientific content is
    # invented by this script.
    replacements = {p.name for p in generated_svgs}
    svg_files = [p for p in input_svgs if p.name not in replacements] + generated_svgs
    report = unify_files(svg_files, input_dir, work_dir, out_dir, files, style)
    style_path = out_dir / "style_config.json"
    mapping_path = out_dir / "asset_mapping.json"
    audit_path = out_dir / "series_audit.json"
    write_json(style_path, report["style"])
    write_json(mapping_path, report["asset_mapping"])
    write_json(audit_path, {"case_id": result["case_id"], "figures": report["figures"], "all_structure_checks_pass": report["all_structure_checks_pass"]})
    artifacts: dict[str, Path] = {"style_config.json": style_path, "asset_mapping.json": mapping_path, "series_audit.json": audit_path}
    for record in report["figures"]:
        artifacts[record["figure"]] = out_dir / record["figure"]
        if record["preview"]:
            artifacts[record["preview"]] = out_dir / record["preview"]
    mirror_contract_outputs(result, case, out_dir, artifacts)
    result["sources"] = source_records(files, input_dir)
    result["artifacts"] = {name: path.name for name, path in artifacts.items() if path.is_file()}
    result["figure_files"] = [r["figure"] for r in report["figures"]]
    result["style_config"] = "style_config.json"
    result["asset_mapping"] = "asset_mapping.json"
    result["status"] = "success" if report["all_structure_checks_pass"] and report["figures"] else "partial"
    if not report["all_previews_rendered"]:
        result["uncertainty"].append("At least one SVG preview could not be rendered by installed renderers; use the case-provided rendering/image tool and inspect the actual preview before final delivery.")
    result["change_log"].append(f"Unified {len(report['figures'])} real SVG figures using explicit reusable style and asset mappings; structure checks={report['all_structure_checks_pass']}.")
    write_json(out_dir / "result.json", result)
    print(json.dumps({"status": result["status"], "figures": len(report["figures"]), "structure_pass": report["all_structure_checks_pass"], "previews": report["all_previews_rendered"]}, ensure_ascii=False))
    return 0


def run_validate(input_dir: Path, out_dir: Path) -> int:
    case = read_json(input_dir / "case.json")
    result = read_json(out_dir / "result.json")
    errors: List[str] = []
    if result.get("case_id") != case.get("case_id", case.get("id", "unknown_case")):
        errors.append("case_id mismatch")
    audit = read_json(out_dir / "series_audit.json") if (out_dir / "series_audit.json").is_file() else {}
    if not audit.get("all_structure_checks_pass"):
        errors.append("scientific structure preservation failed")
    figures = result.get("figure_files") or []
    if not figures:
        errors.append("no generated figure files")
    for name in figures:
        if not (out_dir / name).is_file() or (out_dir / name).stat().st_size == 0:
            errors.append(f"missing figure: {name}")
    for name in ("style_config.json", "asset_mapping.json"):
        if not (out_dir / name).is_file():
            errors.append(f"missing reusable config: {name}")
    validation = {"valid": not errors, "errors": errors, "case_id": result.get("case_id"), "preview_visual_inspection_required": True}
    write_json(out_dir / "validation.json", validation)
    print(json.dumps(validation, ensure_ascii=False))
    return 0 if not errors else 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Scientific SVG series unification")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("prepare", "unify", "validate"):
        p = sub.add_parser(name)
        p.add_argument("--input", type=Path, default=Path("/input"))
        p.add_argument("--work", type=Path, default=Path("/app/work"))
        p.add_argument("--out", type=Path, default=Path("/app/output"))
        if name == "unify":
            p.add_argument("--style", type=Path, default=None)
    args = parser.parse_args(argv)
    try:
        if args.command == "prepare":
            return run_prepare(args.input, args.work, args.out)
        if args.command == "unify":
            return run_unify(args.input, args.work, args.out, args.style)
        return run_validate(args.input, args.out)
    except Exception as exc:
        out = args.out
        try:
            case = read_json(args.input / "case.json") if (args.input / "case.json").is_file() else {}
            result = init_result(case)
            result["status"] = "failed"
            result["uncertainty"].append(f"{type(exc).__name__}: {exc}")
            write_json(out / "result.json", result)
        except Exception:
            pass
        print(json.dumps({"status": "failed", "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
