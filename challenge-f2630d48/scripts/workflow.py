"""CLI for exact scientific-label correction and bilingual SVG layout."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import List

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
from common_case import discover_files, init_result, mirror_contract_outputs, read_json, source_records, write_json  # noqa: E402
from label_core import correct_svg, find_mapping, render_svg  # noqa: E402

EXTS = (".svg", ".png", ".jpg", ".jpeg", ".json")


def select_svg(input_dir: Path, work_dir: Path, case: dict, files: List[Path]) -> Path:
    generated = sorted((work_dir / "generated").glob("*.svg")) if (work_dir / "generated").is_dir() else []
    candidates = generated + [p for p in files if p.suffix.lower() == ".svg"]
    for key in ("target_figure", "figure_file", "input_figure", "source_figure", "image_file"):
        value = case.get(key)
        if isinstance(value, str) and value.lower().endswith(".svg"):
            for path in candidates:
                if path.name == Path(value).name:
                    return path
    if not candidates:
        raise ValueError("No editable SVG target found. Use the real image/edit tool to create the requested figure or SVG, then rerun; do not simulate label correction in text.")
    return candidates[0]


def run_prepare(input_dir: Path, work_dir: Path, out_dir: Path) -> int:
    case = read_json(input_dir / "case.json")
    result = init_result(case)
    write_json(out_dir / "result.json", result)
    files = discover_files(input_dir, case, EXTS)
    inventory = {"case_id": result["case_id"], "files": source_records(files, input_dir), "target_language": case.get("target_language") or case.get("language") or case.get("language_version"), "next": "Transcribe only the case-approved corrections into /app/work/label_map.json; inspect the real figure and preserve non-target graphics."}
    write_json(work_dir / "label_inventory.json", inventory)
    print(json.dumps({"status": "prepared", "files": len(files), "case_id": result["case_id"]}, ensure_ascii=False))
    return 0


def run_correct(input_dir: Path, work_dir: Path, out_dir: Path, labels: Path | None) -> int:
    case = read_json(input_dir / "case.json")
    result = init_result(case)
    write_json(out_dir / "result.json", result)
    files = discover_files(input_dir, case, EXTS)
    source = select_svg(input_dir, work_dir, case, files)
    mapping = find_mapping(input_dir, work_dir, case, files, labels)
    output_name = str(case.get("output_file") or "corrected.svg")
    if not output_name.lower().endswith(".svg") or Path(output_name).name != output_name:
        output_name = "corrected.svg"
    target = out_dir / output_name
    out_dir.mkdir(parents=True, exist_ok=True)
    audit = correct_svg(source, target, mapping)
    render = render_svg(target, out_dir / "corrected.png")
    audit["render"] = render
    audit_path = out_dir / "label_audit.json"
    write_json(audit_path, {"case_id": result["case_id"], **audit})
    artifacts = {output_name: target, "label_audit.json": audit_path, "corrected.png": out_dir / "corrected.png"}
    mirror_contract_outputs(result, case, out_dir, artifacts)
    result["sources"] = source_records(files, input_dir)
    result["artifacts"] = {name: path.name for name, path in artifacts.items() if path.is_file()}
    result["figure_files"] = [output_name]
    result["language_version"] = mapping["language"]
    result["label_audit"] = "label_audit.json"
    result["status"] = "success" if audit["passed"] else "partial"
    if not render["rendered"]:
        result["uncertainty"].append("No SVG preview renderer succeeded; use the case-provided render/image tool and inspect the real output before delivery.")
    if audit["estimated_text_overlaps"]:
        result["uncertainty"].append("Approximate text-box overlap detected; adjust target positions or wrapping and inspect the preview.")
    result["change_log"].append(f"Replaced {sum(1 for a in audit['labels'] if a['found'])} case-specified labels in {source.name}; language={mapping['language']}; exact/non-target checks={audit['passed']}.")
    write_json(out_dir / "result.json", result)
    print(json.dumps({"status": result["status"], "figure": output_name, "language": mapping["language"], "audit_pass": audit["passed"], "preview": render["rendered"]}, ensure_ascii=False))
    return 0


def run_validate(input_dir: Path, out_dir: Path) -> int:
    case = read_json(input_dir / "case.json")
    result = read_json(out_dir / "result.json")
    errors: List[str] = []
    if result.get("case_id") != case.get("case_id", case.get("id", "unknown_case")):
        errors.append("case_id mismatch")
    audit = read_json(out_dir / "label_audit.json") if (out_dir / "label_audit.json").is_file() else {}
    for key in ("all_targets_found", "all_target_text_exact", "non_target_geometry_preserved", "non_target_text_preserved"):
        if not audit.get(key):
            errors.append(f"label audit failed: {key}")
    if audit.get("estimated_text_overlaps"):
        errors.append("estimated text overlap remains")
    for name in result.get("figure_files") or []:
        if not (out_dir / name).is_file() or (out_dir / name).stat().st_size == 0:
            errors.append(f"missing output figure: {name}")
    if not result.get("figure_files"):
        errors.append("no output figure")
    validation = {"valid": not errors, "errors": errors, "case_id": result.get("case_id"), "visual_preview_inspection_required": True}
    write_json(out_dir / "validation.json", validation)
    print(json.dumps(validation, ensure_ascii=False))
    return 0 if not errors else 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Scientific SVG label and bilingual layout correction")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("prepare", "correct", "validate"):
        p = sub.add_parser(name)
        p.add_argument("--input", type=Path, default=Path("/input"))
        p.add_argument("--work", type=Path, default=Path("/app/work"))
        p.add_argument("--out", type=Path, default=Path("/app/output"))
        if name == "correct":
            p.add_argument("--labels", type=Path, default=None)
    args = parser.parse_args(argv)
    try:
        if args.command == "prepare":
            return run_prepare(args.input, args.work, args.out)
        if args.command == "correct":
            return run_correct(args.input, args.work, args.out, args.labels)
        return run_validate(args.input, args.out)
    except Exception as exc:
        try:
            case = read_json(args.input / "case.json") if (args.input / "case.json").is_file() else {}
            result = init_result(case)
            result["status"] = "failed"
            result["uncertainty"].append(f"{type(exc).__name__}: {exc}")
            write_json(args.out / "result.json", result)
        except Exception:
            pass
        print(json.dumps({"status": "failed", "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
