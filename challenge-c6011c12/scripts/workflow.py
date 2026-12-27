"""CLI for reusable scientific figure-series asset and style unification."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any, List
from xml.etree import ElementTree as ET

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
from common_case import discover_files, init_result, mirror_contract_outputs, read_json, source_records, write_json, write_text  # noqa: E402
from series_core import semantic_signature, unify_files  # noqa: E402

EXTS = (".svg", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".json")


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def requested_figure_names(case: dict) -> set[str]:
    raw = case.get("figures")
    if not isinstance(raw, list):
        return set()
    names: set[str] = set()
    for item in raw:
        if isinstance(item, str):
            names.add(Path(item).name)
        elif isinstance(item, dict):
            value = item.get("path") or item.get("file") or item.get("source") or item.get("name") or item.get("output")
            if value:
                names.add(Path(str(value)).name)
    return names


def run_prepare(input_dir: Path, work_dir: Path, out_dir: Path) -> int:
    case = read_json(input_dir / "case.json")
    result = init_result(case)
    files = discover_files(input_dir, case, EXTS)
    write_json(out_dir / "result.json", result)
    inventory = {
        "case_id": result["case_id"],
        "files": source_records(files, input_dir),
        "svg_figures": [str(p) for p in files if p.suffix.lower() == ".svg"],
        "requested_figures": sorted(requested_figure_names(case)),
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
    requested = requested_figure_names(case)
    if requested:
        input_svgs = [p for p in input_svgs if p.name in requested]
        undeclared_generated = [p.name for p in generated_svgs if p.name not in requested]
        if undeclared_generated:
            raise ValueError(f"Generated SVGs are not declared in case figures: {sorted(set(undeclared_generated))}")
        generated_svgs = [p for p in generated_svgs if p.name in requested]
        if len({p.name for p in input_svgs}) != len(input_svgs):
            raise ValueError("Duplicate requested SVG basenames are ambiguous; use unique output filenames")
    # Generated replacements supersede an input file with the same name; other
    # requested input figures remain in the series. Reference SVGs not listed in
    # case.figures are never modified. No scientific content is invented here.
    replacements = {p.name for p in generated_svgs}
    svg_files = [p for p in input_svgs if p.name not in replacements] + generated_svgs
    if requested:
        missing = requested - {p.name for p in svg_files}
        if missing:
            raise ValueError(f"Required input/generated SVG figures are missing: {sorted(missing)}")
    report = unify_files(svg_files, input_dir, work_dir, out_dir, files, style)
    declared_mapping = case.get("asset_mapping", case.get("asset_map", case.get("assets")))
    if declared_mapping is not None:
        report["asset_mapping"]["case_declared_mapping"] = declared_mapping
    report["asset_mapping"]["case_declared_figures"] = case.get("figures")
    style_path = out_dir / "style_config.json"
    mapping_path = out_dir / "asset_mapping.json"
    audit_path = out_dir / "series_audit.json"
    font_fidelity_unconfirmed = any(str(record["render"].get("font_fidelity", "")).startswith("unconfirmed") for record in report["figures"])
    write_json(style_path, report["style"])
    write_json(mapping_path, report["asset_mapping"])
    write_json(audit_path, {"case_id": result["case_id"], "requested_figures": sorted(requested), "figures": report["figures"], "all_structure_checks_pass": report["all_structure_checks_pass"], "all_previews_rendered": report["all_previews_rendered"], "font_fidelity_unconfirmed": font_fidelity_unconfirmed, "limitations": ([] if report["all_previews_rendered"] else ["At least one preview is absent or has a changed aspect ratio; structural checks alone do not certify the final figure."]) + (["PyMuPDF fallback preview has unconfirmed font/CSS fidelity; use a CSS-aware renderer or inspect and correct before acceptance."] if font_fidelity_unconfirmed else [])})
    artifacts: dict[str, Path] = {"style_config.json": style_path, "asset_mapping.json": mapping_path, "series_audit.json": audit_path}
    for record in report["figures"]:
        artifacts[record["figure"]] = out_dir / record["figure"]
        if record["preview"]:
            artifacts[record["preview"]] = out_dir / record["preview"]
    replay_generated = out_dir / "replay_generated"
    for generated_svg in generated_svgs:
        replay_generated.mkdir(parents=True, exist_ok=True)
        target = replay_generated / generated_svg.name
        target.write_bytes(generated_svg.read_bytes())
        artifacts[f"replay_generated/{generated_svg.name}"] = target
    manifest_path = out_dir / "series_manifest.json"
    manifest = {
        "schema_version": "scientific-series-manifest-1.0", "case_id": result["case_id"],
        "requested_figures": sorted(requested),
        "source_sha256": {record["source"]: sha256_file(Path(record["source"])) for record in report["figures"]},
        "resolved_style_sha256": sha256_file(style_path),
        "output_sha256": {name: sha256_file(path) for name, path in artifacts.items() if path.is_file()},
    }
    write_json(manifest_path, manifest)
    replay_path = out_dir / "reproduce_series.py"
    replay_text = '''"""Recreate the scientific SVG series from inputs and the resolved style."""
import argparse
import json
import os
from pathlib import Path
import runpy
import shutil
import sys

TAIL = json.loads(r''' + repr(json.dumps(["unify"], ensure_ascii=False)) + ''')
parser = argparse.ArgumentParser()
parser.add_argument("--input", default="/input")
parser.add_argument("--work", default="/app/work")
parser.add_argument("--out", default="/app/output")
args = parser.parse_args()
roots = [Path(os.environ["SKILL_ROOT"]) if os.environ.get("SKILL_ROOT") else None, Path("/skills/weekly-skill"), Path(__file__).resolve().parents[2]]
entry = next((root / "scripts" / "workflow.py" for root in roots if root is not None and (root / "scripts" / "workflow.py").is_file()), None)
if entry is None:
    raise SystemExit("Set SKILL_ROOT to the installed weekly-skill directory.")
source_generated = Path(__file__).resolve().parent / "replay_generated"
if source_generated.is_dir():
    target_generated = Path(args.work) / "generated"
    target_generated.mkdir(parents=True, exist_ok=True)
    for svg in source_generated.glob("*.svg"):
        shutil.copy2(svg, target_generated / svg.name)
sys.argv = [str(entry)] + TAIL + ["--input", args.input, "--work", args.work, "--out", args.out, "--style", str(Path(__file__).resolve().with_name("style_config.json"))]
runpy.run_path(str(entry), run_name="__main__")
'''
    write_text(replay_path, replay_text)
    artifacts["series_manifest.json"] = manifest_path
    artifacts["reproduce_series.py"] = replay_path
    mirror_contract_outputs(result, case, out_dir, artifacts)
    result["sources"] = source_records(files, input_dir)
    result["artifacts"] = {name: path.name for name, path in artifacts.items() if path.is_file()}
    result["figure_files"] = [r["figure"] for r in report["figures"]]
    result["style_config"] = "style_config.json"
    result["asset_mapping"] = "asset_mapping.json"
    result["status"] = "success" if report["all_structure_checks_pass"] and report["figures"] and report["all_previews_rendered"] and not font_fidelity_unconfirmed and (not requested or {r["figure"] for r in report["figures"]} == requested) else "partial"
    if not report["all_previews_rendered"]:
        result["uncertainty"].append("At least one SVG preview could not be rendered by installed renderers; use the case-provided rendering/image tool and inspect the actual preview before final delivery.")
    if font_fidelity_unconfirmed:
        result["uncertainty"].append("A fallback preview has unconfirmed font/CSS fidelity; use CairoSVG/rsvg/Inkscape or correct the figure after visual inspection.")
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
    requested = requested_figure_names(case)
    if not figures:
        errors.append("no generated figure files")
    if requested and set(figures) != requested:
        errors.append(f"figure set differs from case contract: required={sorted(requested)}, actual={sorted(figures)}")
    records = {record.get("figure"): record for record in audit.get("figures", [])}
    for name in figures:
        output_svg = out_dir / name
        if not output_svg.is_file() or output_svg.stat().st_size == 0:
            errors.append(f"missing figure: {name}")
            continue
        record = records.get(name, {})
        source_text = record.get("source")
        source_svg = Path(source_text) if source_text else None
        try:
            output_signature = semantic_signature(ET.parse(output_svg).getroot())
            if source_svg is None or not source_svg.is_file():
                errors.append(f"source SVG unavailable for independent comparison: {name}")
            else:
                source_signature = semantic_signature(ET.parse(source_svg).getroot())
                if source_signature != output_signature:
                    errors.append(f"independent text/geometry/node/canvas signature mismatch: {name}")
        except Exception as exc:
            errors.append(f"SVG parse/signature failed for {name}: {type(exc).__name__}: {exc}")
        if not record.get("audit", {}).get("all_declared_color_mappings_applied", False):
            errors.append(f"declared color mapping incomplete: {name}")
        render = record.get("render", {})
        preview_name = record.get("preview")
        if not render.get("rendered") or not preview_name or not (out_dir / preview_name).is_file():
            errors.append(f"real rendered preview missing: {name}")
        elif render.get("aspect_preserved") is not True:
            errors.append(f"preview aspect ratio changed: {name}")
    for name in ("style_config.json", "asset_mapping.json"):
        if not (out_dir / name).is_file():
            errors.append(f"missing reusable config: {name}")
    manifest_path = out_dir / "series_manifest.json"
    if not manifest_path.is_file():
        errors.append("series_manifest.json missing")
    else:
        manifest = read_json(manifest_path)
        for name, expected_hash in manifest.get("output_sha256", {}).items():
            artifact = (out_dir / name).resolve()
            if not artifact.is_relative_to(out_dir.resolve()):
                errors.append(f"unsafe manifest path: {name}")
            elif not artifact.is_file() or sha256_file(artifact) != expected_hash:
                errors.append(f"series artifact hash mismatch: {name}")
    replay_path = out_dir / "reproduce_series.py"
    if not replay_path.is_file() or "runpy.run_path" not in replay_path.read_text(encoding="utf-8"):
        errors.append("executable series replay missing")
    validation = {"valid": not errors, "errors": errors, "case_id": result.get("case_id"), "preview_visual_inspection_required": True, "independent_structure_and_hashes_checked": True}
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
