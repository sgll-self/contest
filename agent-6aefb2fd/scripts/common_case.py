"""Shared case discovery, output-contract preservation, and safe JSON helpers."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from pathlib import Path
from typing import Any, Dict, Iterable, List, Sequence, Tuple

RESERVED_FIELDS = {"case_id", "status", "sources", "uncertainty", "change_log", "output_contract", "artifacts"}
SKIP_WALK_KEYS = {"output_contract", "expected", "rubric", "whiteboard", "answer", "answers"}


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def extract_contract_fields(case: Dict[str, Any]) -> List[str]:
    contract = case.get("output_contract")
    if isinstance(contract, list):
        return [str(x) for x in contract]
    if isinstance(contract, dict):
        if isinstance(contract.get("required"), list):
            extra = list(contract.get("properties", {})) if isinstance(contract.get("properties"), dict) else []
            return list(dict.fromkeys([str(x) for x in contract["required"]] + [str(x) for x in extra]))
        if isinstance(contract.get("properties"), dict):
            return list(contract["properties"])
        return [str(k) for k in contract.keys() if not str(k).startswith("$")]
    return []


def init_result(case: Dict[str, Any]) -> Dict[str, Any]:
    fields = extract_contract_fields(case)
    result: Dict[str, Any] = {f: None for f in fields if f not in RESERVED_FIELDS}
    if "output_contract" in case:
        result["output_contract"] = case["output_contract"]
    result.update({
        "case_id": case.get("case_id", case.get("id", "unknown_case")),
        "status": "partial",
        "sources": [],
        "uncertainty": [],
        "change_log": [],
        "artifacts": {},
    })
    return result


def walk_case(obj: Any, prefix: str = "") -> Iterable[Tuple[str, str, Any]]:
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in SKIP_WALK_KEYS:
                continue
            ptr = f"{prefix}/{k}"
            yield k, ptr, v
            yield from walk_case(v, ptr)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from walk_case(v, f"{prefix}/{i}")


def discover_files(input_dir: Path, case: Dict[str, Any], exts: Sequence[str], explicit: Sequence[str] | None = None) -> List[Path]:
    ext_set = {e.lower() for e in exts}
    found: List[Path] = []
    if explicit:
        for raw in explicit:
            p = Path(raw)
            if not p.is_absolute():
                p = input_dir / p
            if p.is_file():
                found.append(p.resolve())
        return list(dict.fromkeys(found))

    for _, _, val in walk_case(case):
        items = val if isinstance(val, list) else [val]
        for item in items:
            s = item if isinstance(item, str) else (item.get("path") or item.get("file") or item.get("file_path") if isinstance(item, dict) else None)
            if isinstance(s, str) and any(s.lower().endswith(e) for e in ext_set):
                candidates = [Path(s)] if Path(s).is_absolute() else [base / s for base in (input_dir, input_dir / "materials", input_dir / "data", input_dir / "assets")]
                for cand in candidates:
                    if cand.is_file():
                        found.append(cand.resolve())
                        break

    if input_dir.is_dir():
        for p in sorted(input_dir.rglob("*")):
            if p.is_file() and p.suffix.lower() in ext_set and p.name not in {"case.json", "task.md"}:
                if not any(part.startswith(".") for part in p.relative_to(input_dir).parts):
                    found.append(p.resolve())
    return list(dict.fromkeys(found))


def _norm(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", value.lower())


def _artifact_score(field: str, artifact_name: str, path: Path) -> int:
    """Conservative filename matching for JSON-Schema style contracts.

    Exact and substring matches win. Extension hints distinguish PNG/PDF/PPTX and
    prevent a generic 'figure' field from silently receiving the wrong format.
    """
    f, a = _norm(field), _norm(Path(artifact_name).stem)
    ext_hints = (".pptx", ".png", ".pdf", ".svg", ".csv", ".json", ".md", ".tif", ".tiff", ".eps")
    field_l = field.lower()
    hinted = [e for e in ext_hints if e.lstrip(".") in field_l]
    if hinted and path.suffix.lower() not in hinted and not (set(hinted) & {".tif", ".tiff"} and path.suffix.lower() in {".tif", ".tiff"}):
        return -1
    aliases = {"deck": "pptx", "presentation": "pptx", "slides": "pptx", "preview": "png", "table": "csv", "report": "md"}
    for token, ext in aliases.items():
        if token in field_l and path.suffix.lower() != "." + ext:
            if not (token == "report" and path.suffix.lower() == ".json"):
                return -1
    if f == a or f == _norm(artifact_name):
        return 100
    if f and (f in a or a in f):
        return 70 + min(len(f), len(a))
    ft = set(re.findall(r"[a-z0-9]+", field_l))
    at = set(re.findall(r"[a-z0-9]+", artifact_name.lower()))
    overlap = len(ft & at)
    return 20 + overlap * 5 if overlap else -1


def mirror_contract_outputs(result: Dict[str, Any], case: Dict[str, Any], out_dir: Path, artifacts: Dict[str, Path]) -> None:
    """Populate contract file fields from real artifacts without inventing content.

    Supports both {field: "relative/file.ext"} mappings and JSON Schemas with
    required/properties. Unmatched semantic fields remain null for the Agent to
    complete from actual analysis; no placeholder is presented as a result.
    """
    contract = case.get("output_contract")
    real = {k: p for k, p in artifacts.items() if p.is_file()}
    if isinstance(contract, dict) and "properties" not in contract and "required" not in contract:
        for key, target in contract.items():
            if key in RESERVED_FIELDS:
                continue
            if isinstance(target, str):
                target_path = out_dir / target
                if target_path.is_file():
                    result[key] = target
                    continue
                candidates = []
                for art_name, art_path in real.items():
                    score = _artifact_score(key + " " + target, art_name, art_path)
                    if art_name == target or art_path.name == Path(target).name:
                        score += 200
                    if score >= 0:
                        candidates.append((score, art_name, art_path))
                if candidates:
                    _, _, art_path = max(candidates, key=lambda x: (x[0], x[1]))
                    if art_path.resolve() != target_path.resolve():
                        target_path.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(art_path, target_path)
                    result[key] = target
                elif result.get(key) is None:
                    result[key] = target
        return

    for field in extract_contract_fields(case):
        if field in RESERVED_FIELDS or result.get(field) is not None:
            continue
        candidates = []
        for art_name, art_path in real.items():
            score = _artifact_score(field, art_name, art_path)
            if score >= 0:
                candidates.append((score, art_name, art_path))
        if candidates:
            _, _, selected = max(candidates, key=lambda x: (x[0], x[1]))
            result[field] = selected.name if selected.parent == out_dir else str(selected.relative_to(out_dir))


def source_records(paths: Sequence[Path], input_dir: Path | None = None) -> List[Dict[str, Any]]:
    records = []
    for path in paths:
        try:
            name = str(path.relative_to(input_dir)) if input_dir else str(path)
        except ValueError:
            name = str(path)
        records.append({"path": name, "sha256": sha256_file(path)})
    return records
