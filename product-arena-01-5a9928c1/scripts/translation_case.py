#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Safe prepare/finalize/validate workflow for scientific literature translation.

The Agent supplies translations; this script never fabricates them. All state is
stored under explicit work/output directories, batches are stable, and existing
translation work is not silently overwritten.
"""
from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
import re

import parse_pdf as P
import translation_qa as Q
import verify as V


UNIT_SCHEMA = "sci-literature-translation/source-unit/v1"
SCOPE_SCHEMA = "sci-literature-translation/scope/v1"
RESULT_SCHEMA = "sci-literature-translation/result-validation/v1"
BILINGUAL_SCHEMA = "sci-literature-translation/bilingual/v1"
GLOSSARY_SCHEMA = "sci-literature-translation/glossary/v1"


def _atomic_text(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temporary = path + ".tmp"
    with open(temporary, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    os.replace(temporary, path)


def _atomic_json(path, value):
    _atomic_text(path, json.dumps(value, ensure_ascii=False, indent=1))


def _write_jsonl(path, records):
    text = "".join(json.dumps(record, ensure_ascii=False) + "\n" for record in records)
    _atomic_text(path, text)


def _read_jsonl(path):
    records = []
    with open(path, encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            value = json.loads(line)
            if not isinstance(value, dict):
                raise ValueError(f"{path}:{line_number}: every JSONL record must be an object")
            value["_record_location"] = f"{os.path.basename(path)}:{line_number}"
            records.append(value)
    return records


def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _contract_fields(case):
    contract = case.get("output_contract", {})
    if isinstance(contract, list):
        return [str(item) for item in contract]
    if isinstance(contract, dict):
        fields = []
        if isinstance(contract.get("properties"), dict):
            fields.extend(str(key) for key in contract["properties"])
        if isinstance(contract.get("required"), list):
            fields.extend(str(item) for item in contract["required"])
        if fields:
            return list(dict.fromkeys(fields))
        return [str(key) for key in contract if not str(key).startswith("$")]
    return []


def _base_result(case, fields):
    result = {field: None for field in fields}
    result.update({
        "case_id": case.get("case_id", case.get("id", "")),
        "status": "failed", "sources": [], "uncertainty": [],
        "change_log": ["translation_case initialized a contract-shaped checkpoint before reading materials"],
    })
    return result


def resolve_materials(case, case_path):
    case_dir = os.path.dirname(os.path.abspath(case_path))
    found = []

    def candidates(value):
        if not isinstance(value, str) or not re.search(r"\.(?:pdf|txt|md)$", value, re.I):
            return []
        if os.path.basename(value).lower() == "task.md":
            return []
        paths = [value] if os.path.isabs(value) else [
            os.path.join(case_dir, value), os.path.join(case_dir, "materials", value),
            os.path.join("/input", value), os.path.join("/input/materials", value),
        ]
        excluded = {os.path.abspath(os.path.join(case_dir, "task.md")), os.path.abspath("/input/task.md")}
        return [os.path.abspath(path) for path in paths
                if os.path.isfile(path) and os.path.abspath(path) not in excluded]

    def walk(value):
        if isinstance(value, dict):
            for nested in value.values():
                walk(nested)
        elif isinstance(value, list):
            for nested in value:
                walk(nested)
        else:
            found.extend(candidates(value))

    walk(case)
    if not found and os.path.isdir(case_dir):
        task_path = os.path.abspath(os.path.join(case_dir, "task.md"))
        for directory, dirnames, filenames in os.walk(case_dir):
            dirnames[:] = [name for name in dirnames if not name.startswith(".") and
                           name.lower() not in ("work", "out", "output", "outputs")]
            for filename in filenames:
                if filename.lower() == "task.md":
                    continue
                path = os.path.abspath(os.path.join(directory, filename))
                if path != task_path and re.search(r"\.(?:pdf|txt|md)$", filename, re.I):
                    found.append(path)
    return list(dict.fromkeys(os.path.abspath(path) for path in found))


def _policy(role, include_references=False):
    if role in ("equation", "authors"):
        return "preserve"
    if role == "reference" and not include_references:
        return "preserve"
    return "translate"


def _pdf_units(path, document_index, include_references=False):
    parsed, _ = P.parse(path, case_id=f"translation-d{document_index}")
    block_map = {block["id"]: block for block in parsed["blocks"]}
    table_map = {table["id"]: table for table in parsed["tables"]}
    units = []
    last_section = []
    for item in parsed.get("reading_items", []):
        if item["kind"] == "block":
            block = block_map[item["id"]]
            role = block["role"]
            if role in ("header", "footer", "table_text"):
                continue
            if block.get("section_path"):
                last_section = block["section_path"]
            source = block["text"]
            source_id = block["id"]
            continuation = block.get("continuation_of")
            unit = {
                "schema": UNIT_SCHEMA, "unit_id": f"d{document_index}:{source_id}",
                "source_id": source_id, "kind": "block", "document_index": document_index,
                "document_sha256": None, "source_document": os.path.basename(path),
                "page": block["page"], "bbox": block["bbox"], "role": role,
                "reading_order": block["reading_order"], "section_path": block.get("section_path", []),
                "continuation_of": f"d{document_index}:{continuation}" if continuation else None,
                "source": source, "raw_source": block.get("raw_text", source),
                "translation_text": Q.translation_view(source),
                "translation_policy": _policy(role, include_references),
            }
        elif item["kind"] == "table":
            table = table_map[item["id"]]
            source = table["markdown"]
            source_id = table["id"]
            unit = {
                "schema": UNIT_SCHEMA, "unit_id": f"d{document_index}:{source_id}",
                "source_id": source_id, "kind": "table", "document_index": document_index,
                "document_sha256": None, "source_document": os.path.basename(path),
                "page": table["page"], "bbox": table["bbox"], "role": "table",
                "reading_order": table.get("reading_order", -1), "section_path": last_section,
                "continuation_of": None, "source": source, "raw_source": source,
                "translation_text": source, "translation_policy": "translate",
            }
        else:
            continue
        unit["source_sha256"] = Q.source_digest(source)
        units.append(unit)
    return parsed, units


def _text_units(path, document_index):
    with open(path, encoding="utf-8-sig") as handle:
        text = handle.read().replace("\r\n", "\n").replace("\r", "\n")
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n", text) if part.strip()]
    units = []
    for index, source in enumerate(paragraphs):
        role = "heading" if source.startswith("#") else "body"
        units.append({
            "schema": UNIT_SCHEMA, "unit_id": f"d{document_index}:text_p{index + 1:04d}",
            "source_id": f"text_p{index + 1:04d}", "kind": "block", "document_index": document_index,
            "document_sha256": None, "source_document": os.path.basename(path),
            "page": 1, "bbox": None, "role": role, "reading_order": index,
            "section_path": [], "continuation_of": None, "source": source, "raw_source": source,
            "translation_text": Q.translation_view(source),
            "source_sha256": Q.source_digest(source), "translation_policy": _policy(role),
        })
    parsed = {"schema": "plain-text-paragraphs/v1", "source": os.path.basename(path),
              "stats": {"n_pages": 1, "n_blocks": len(units)}}
    return parsed, units


def _parse_pages(spec):
    if not spec:
        return None
    pages = set()
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        match = re.fullmatch(r"(\d+)(?:-(\d+))?", part)
        if not match:
            raise ValueError(f"invalid page range: {part}")
        start = int(match.group(1))
        end = int(match.group(2) or start)
        if start < 1 or end < start:
            raise ValueError(f"invalid page range: {part}")
        pages.update(range(start, end + 1))
    return pages


def _select_units(units, pages=None, sections=None, unit_ids=None):
    pages = _parse_pages(pages) if isinstance(pages, str) else pages
    section_needles = [item.casefold() for item in (sections or []) if item]
    id_set = set(unit_ids or [])
    if not pages and not section_needles and not id_set:
        selected = list(units)
    else:
        selected = []
        for unit in units:
            page_ok = not pages or unit["page"] in pages
            section_text = " ".join(unit.get("section_path", []) + [unit["source"][:160]]).casefold()
            section_ok = not section_needles or any(needle in section_text for needle in section_needles)
            id_ok = not id_set or unit["unit_id"] in id_set or unit["source_id"] in id_set
            if page_ok and section_ok and id_ok:
                selected.append(unit)
    # Expand cross-page continuation links in both directions so a selected range
    # never starts or ends in the middle of a linked paragraph.
    initial_ids = {unit["unit_id"] for unit in selected}
    by_id = {unit["unit_id"]: unit for unit in units}
    selected_ids = set(initial_ids)
    changed = True
    while changed:
        changed = False
        for unit in units:
            linked = unit.get("continuation_of")
            if unit["unit_id"] in selected_ids and linked in by_id and linked not in selected_ids:
                selected_ids.add(linked)
                changed = True
            if linked in selected_ids and unit["unit_id"] not in selected_ids:
                selected_ids.add(unit["unit_id"])
                changed = True
    selected = [unit for unit in units if unit["unit_id"] in selected_ids]
    for unit in selected:
        unit["scope_expanded"] = unit["unit_id"] not in initial_ids
    return selected


def _sort_units(units):
    return sorted(units, key=lambda unit: (
        unit["document_index"],
        unit["reading_order"] if unit.get("reading_order", -1) >= 0 else 10**9,
        unit["page"], (unit.get("bbox") or [0, 0, 0, 0])[1],
    ))


def _source_markdown(units):
    lines = ["# Source translation units", ""]
    for unit in units:
        lines.extend([
            f"## {unit['unit_id']}",
            f"<!-- source={unit['source_id']} document={unit['source_document']} page={unit['page']} bbox={unit['bbox']} role={unit['role']} policy={unit['translation_policy']} -->",
            "", unit["source"], "",
        ])
    return "\n".join(lines)


def _progress_snapshot(case_work, units):
    """Derive resumable state from durable unit and translation JSONL files."""
    submitted = _translation_records(case_work)
    unit_map = {unit["unit_id"]: unit for unit in units}
    counts = {}
    for record in submitted:
        unit_id = record.get("unit_id") or record.get("id")
        counts[unit_id] = counts.get(unit_id, 0) + 1
    duplicates = {unit_id for unit_id, count in counts.items() if unit_id and count > 1}
    valid_targets = set()
    invalid_records = []
    for record in submitted:
        unit_id = record.get("unit_id") or record.get("id")
        location = record.get("_record_location", "unknown")
        unit = unit_map.get(unit_id)
        code = None
        if unit is None:
            code = "unknown_translation_unit"
        elif unit_id in duplicates:
            code = "duplicate_translation_unit"
        elif not record.get("source_sha256"):
            code = "missing_source_hash"
        elif record.get("source_sha256") != unit["source_sha256"]:
            code = "stale_source_hash"
        elif not isinstance(record.get("target", record.get("target_zh")), str) or \
                not record.get("target", record.get("target_zh", "")).strip():
            code = "empty_translation"
        if code:
            invalid_records.append({"unit_id": unit_id, "location": location, "code": code})
        elif unit["translation_policy"] == "translate":
            valid_targets.add(unit_id)
    translate_units = [unit for unit in units if unit["translation_policy"] == "translate"]
    pending_ids = [unit["unit_id"] for unit in translate_units if unit["unit_id"] not in valid_targets]
    batches = []
    for batch_id in dict.fromkeys(unit.get("batch_id", "batch_001") for unit in units):
        members = [unit for unit in units if unit.get("batch_id", "batch_001") == batch_id]
        required = [unit for unit in members if unit["translation_policy"] == "translate"]
        translated = [unit["unit_id"] for unit in required if unit["unit_id"] in valid_targets]
        pending = [unit["unit_id"] for unit in required if unit["unit_id"] not in valid_targets]
        member_ids = {unit["unit_id"] for unit in members}
        invalid = [item for item in invalid_records if item["unit_id"] in member_ids or
                   str(item["location"]).startswith(batch_id + ".jsonl:")]
        state = "needs_repair" if invalid else ("complete" if not pending else (
            "in_progress" if translated else "pending"))
        batches.append({"batch_id": batch_id, "input": f"batches/{batch_id}.jsonl",
                        "translation_output": f"translations/{batch_id}.jsonl",
                        "n_units": len(members), "n_translate": len(required),
                        "n_translated": len(translated), "pending_unit_ids": pending,
                        "invalid_records": invalid, "state": state})
    repair_batches = [batch["batch_id"] for batch in batches if batch["state"] == "needs_repair"]
    next_batch = (repair_batches[0] if repair_batches else
                  next((unit.get("batch_id", "batch_001") for unit in translate_units
                        if unit["unit_id"] in pending_ids), None))
    if invalid_records:
        next_action = "Repair invalid_records in the identified JSONL files, then rerun status."
    elif next_batch:
        next_action = (f"Translate {next_batch}, including concrete notes and all requested review decisions; "
                       "save its translations JSONL and rerun status.")
    elif units:
        next_action = "All translation units have text; run finalize and resolve any glossary/review/contract errors."
    else:
        next_action = "No readable source units; inspect result.json and evidence.json rather than inventing text."
    return {
        "schema": "sci-literature-translation/progress/v1",
        "complete": bool(units) and not pending_ids and not invalid_records,
        "n_units": len(units), "n_translate": len(translate_units),
        "n_translated": len(valid_targets), "n_pending": len(pending_ids),
        "pending_unit_ids": pending_ids, "invalid_records": invalid_records,
        "batches": batches, "next_batch": next_batch,
        "next_translation_path": (os.path.join(case_work, "translations", next_batch + ".jsonl")
                                  if next_batch else None),
        "next_action": next_action,
        "recovery": "Existing units/translations are reused; do not rerun prepare over this case work directory.",
    }


def _record_progress(case_path, output_dir, work_dir, result=None):
    with open(case_path, encoding="utf-8") as handle:
        case = json.load(handle)
    case_id = case.get("case_id", case.get("id", "")) or "case"
    case_work = os.path.join(work_dir, str(case_id))
    units = _read_jsonl(os.path.join(case_work, "units.jsonl"))
    progress = _progress_snapshot(case_work, units)
    result_path = os.path.join(output_dir, "result.json")
    if result is None:
        with open(result_path, encoding="utf-8") as handle:
            result = json.load(handle)
    if result.get("status") == "success" and progress["complete"]:
        progress["next_action"] = "Complete: bilingual artifacts, review records and contract fields are finalized; see validation.json for the separate contract/anchor check."
    _atomic_json(os.path.join(case_work, "progress.json"), progress)
    _atomic_json(os.path.join(output_dir, "progress.json"), progress)
    result["artifacts"] = dict(result.get("artifacts", {}), progress="progress.json",
                               bilingual_md="bilingual.md", bilingual_json="bilingual.json",
                               qa_report="translation_qa.json", glossary="glossary.json")
    result["translation_progress"] = {key: progress[key] for key in (
        "complete", "n_units", "n_translate", "n_translated", "n_pending", "next_batch", "next_action")}
    _atomic_json(result_path, result)
    return progress


def translation_status(case_path, output_dir, work_dir):
    """Public resume entry point; never clears or regenerates existing work."""
    return _record_progress(case_path, output_dir, work_dir)


def prepare_case(case_path, task_path, output_dir, work_dir, pages=None, sections=None,
                 unit_ids=None, batch_size=6, target_language="zh-CN", include_references=False):
    if batch_size < 1:
        raise ValueError("batch_size must be at least 1")
    with open(case_path, encoding="utf-8") as handle:
        case = json.load(handle)
    case_id = case.get("case_id", case.get("id", "")) or "case"
    case_work = os.path.join(work_dir, str(case_id))
    units_path = os.path.join(case_work, "units.jsonl")
    if os.path.exists(units_path):
        raise ValueError(f"case work already exists; refusing to overwrite translation state: {case_work}")
    os.makedirs(output_dir, exist_ok=True)
    result_path = os.path.join(output_dir, "result.json")
    result = _base_result(case, _contract_fields(case))
    _atomic_json(result_path, result)
    os.makedirs(case_work, exist_ok=True)
    task_text = ""
    if task_path and os.path.isfile(task_path):
        with open(task_path, encoding="utf-8") as handle:
            task_text = handle.read()
    _atomic_text(os.path.join(case_work, "task.md"), task_text)
    materials = resolve_materials(case, case_path)
    evidence = {"schema": "sci-literature-translation/case-evidence/v1", "case_id": case_id,
                "documents": [], "errors": []}
    if not materials:
        evidence["errors"].append("no declared or discoverable PDF/text source material")
    all_units = []
    for document_index, path in enumerate(materials):
        record = {"document_index": document_index, "input_path": path,
                  "source": os.path.basename(path), "sha256": _sha256_file(path), "status": "failed"}
        try:
            if path.lower().endswith(".pdf"):
                parsed, units = _pdf_units(path, document_index, include_references)
                parsed_path = os.path.join(case_work, f"document_{document_index}", "parsed.json")
                _atomic_json(parsed_path, parsed)
                verification = V.verify(path, parsed_path)
                _atomic_json(os.path.join(case_work, f"document_{document_index}", "verify.json"), verification)
                record["verification"] = verification
            else:
                parsed, units = _text_units(path, document_index)
                parsed_path = os.path.join(case_work, f"document_{document_index}", "parsed.json")
                _atomic_json(parsed_path, parsed)
            for unit in units:
                unit["document_sha256"] = record["sha256"]
            record.update({"status": "parsed", "parsed_path": parsed_path,
                           "n_units_before_scope": len(units),
                           "warnings": parsed.get("warnings", [])})
            all_units.extend(units)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            record["error"] = str(exc)
            evidence["errors"].append(f"{record['source']}: {exc}")
        evidence["documents"].append(record)
    selected = _sort_units(_select_units(all_units, pages, sections, unit_ids))
    for index, unit in enumerate(selected):
        unit["translation_index"] = index
        unit["context_before"] = selected[index - 1]["translation_text"][-800:] if index else ""
        unit["context_after"] = selected[index + 1]["translation_text"][:800] if index + 1 < len(selected) else ""
    _write_jsonl(units_path, selected)
    scope = {
        "schema": SCOPE_SCHEMA, "case_id": case_id, "target_language": target_language,
        "pages": pages, "sections": sections or [], "unit_ids": unit_ids or [],
        "selected_units": [unit["unit_id"] for unit in selected],
        "n_units": len(selected),
        "n_translate": sum(unit["translation_policy"] == "translate" for unit in selected),
        "n_preserve": sum(unit["translation_policy"] == "preserve" for unit in selected),
        "include_references": include_references,
    }
    _atomic_json(os.path.join(case_work, "scope.json"), scope)
    glossary = {"schema": GLOSSARY_SCHEMA, "source_language": "auto",
                "target_language": target_language, "terms": [],
                "instructions": ("Review source/target pairs before translating. Optional source_aliases and "
                                 "target_aliases are string lists; regular case/number variants are recognized. "
                                 "Use exceptions=[{context, reason}] only for explicit non-applicable source contexts.")}
    _atomic_json(os.path.join(case_work, "glossary.json"), glossary)
    batches_dir = os.path.join(case_work, "batches")
    translations_dir = os.path.join(case_work, "translations")
    os.makedirs(batches_dir, exist_ok=True)
    os.makedirs(translations_dir, exist_ok=True)
    batch_records = []
    for start in range(0, len(selected), batch_size):
        batch_number = start // batch_size + 1
        batch_name = f"batch_{batch_number:03d}"
        records = []
        for unit in selected[start:start + batch_size]:
            unit["batch_id"] = batch_name
            records.append({
                "unit_id": unit["unit_id"], "source_id": unit["source_id"],
                "source_sha256": unit["source_sha256"], "source": unit["source"],
                "source_document": unit["source_document"], "document_sha256": unit["document_sha256"],
                "page": unit["page"], "bbox": unit["bbox"], "role": unit["role"],
                "section_path": unit.get("section_path", []), "reading_order": unit["reading_order"],
                "translation_text": unit["translation_text"], "target": "", "notes": "",
                "notes_rule": "Required for each translation: give a concrete source-target choice/rationale, not boilerplate.",
                "translation_policy": unit["translation_policy"],
                "context_before": unit["context_before"], "context_after": unit["context_after"],
                "protected": Q.extract_protected(unit["source"]),
                "review_checklist": Q.review_checklist(unit),
                "review": None,
                "sentence_alignment": [],
                "alignment_rule": ("Optional translator-supplied exact source/target sentence snippets; "
                                   "the workflow checks anchors only and never infers semantic equivalence."),
            })
        _write_jsonl(os.path.join(batches_dir, batch_name + ".jsonl"), records)
        batch_records.append({"batch_id": batch_name, "input": f"batches/{batch_name}.jsonl",
                              "translation_output": f"translations/{batch_name}.jsonl",
                              "n_units": len(records)})
    # Persist batch IDs in the canonical units file as well.
    _write_jsonl(units_path, selected)
    _atomic_json(os.path.join(case_work, "batches.json"), batch_records)
    _atomic_json(os.path.join(case_work, "evidence.json"), evidence)
    _atomic_text(os.path.join(output_dir, "source_units.md"), _source_markdown(selected))
    result["status"] = "partial" if selected else "failed"
    preparation_note = ("Source units are prepared. The Agent must write translations, maintain glossary.json, answer task.md, and run finalize."
                        if selected else "No source unit was available; translation cannot proceed without inventing content.")
    result["uncertainty"] = evidence["errors"] + [preparation_note]
    result["artifacts"] = {"source_units": "source_units.md", "bilingual": "bilingual.md",
                           "bilingual_md": "bilingual.md", "bilingual_json": "bilingual.json",
                           "glossary": "glossary.json", "qa_report": "translation_qa.json",
                           "progress": "progress.json", "validation": "validation.json"}
    result["change_log"].append(
        f"prepared {len(selected)} units from {len(materials)} materials in {len(batch_records)} batches; no translation fabricated")
    _record_progress(case_path, output_dir, work_dir, result=result)
    return result, {"scope": scope, "evidence": evidence, "batches": batch_records}


def _translation_records(case_work):
    paths = []
    single = os.path.join(case_work, "translations.jsonl")
    if os.path.isfile(single):
        paths.append(single)
    paths.extend(sorted(glob.glob(os.path.join(case_work, "translations", "*.jsonl"))))
    records = []
    for path in paths:
        records.extend(_read_jsonl(path))
    return records


def validate_result(case_path, result_path, work_dir):
    with open(case_path, encoding="utf-8") as handle:
        case = json.load(handle)
    with open(result_path, encoding="utf-8") as handle:
        result = json.load(handle)
    case_id = case.get("case_id", case.get("id", ""))
    case_work = os.path.join(work_dir, str(case_id or "case"))
    errors = []
    for field in dict.fromkeys(_contract_fields(case) + ["case_id", "status", "sources", "uncertainty", "change_log"]):
        if field not in result:
            errors.append(f"missing required field: {field}")
    if result.get("case_id") != case_id:
        errors.append("case_id does not match case.json")
    if result.get("status") not in ("success", "partial", "failed"):
        errors.append("status must be success, partial or failed")
    if result.get("status") == "success":
        for field in _contract_fields(case):
            if result.get(field) is None:
                errors.append(f"successful result has null contract field: {field}")
    anchors = {}
    bilingual_path = os.path.join(os.path.dirname(result_path), "bilingual.json")
    if os.path.isfile(bilingual_path):
        with open(bilingual_path, encoding="utf-8") as handle:
            bilingual = json.load(handle)
        for record in bilingual.get("records", []):
            unit = record["unit"]
            for anchor_id in (unit["unit_id"], unit["source_id"]):
                anchors[anchor_id] = {"page": unit["page"], "bbox": unit["bbox"]}
    else:
        errors.append("bilingual.json is missing")
    sources = result.get("sources", [])
    if not isinstance(sources, list):
        errors.append("sources must be a list")
        sources = []
    for index, source in enumerate(sources):
        if not isinstance(source, dict):
            errors.append(f"source {index} is not an object")
            continue
        source_id = source.get("unit_id") or source.get("block_id") or source.get("table_id") or source.get("id")
        if source_id and source_id not in anchors:
            errors.append(f"source {index} has unknown evidence id: {source_id}")
        if source_id in anchors and source.get("page") is not None and source["page"] != anchors[source_id]["page"]:
            errors.append(f"source {index} page does not match evidence")
    if result.get("status") == "success":
        artifacts = result.get("artifacts", {})
        if not isinstance(artifacts, dict):
            errors.append("artifacts must be an object for a successful translation")
            artifacts = {}
        for key, filename in (("bilingual_md", "bilingual.md"), ("bilingual_json", "bilingual.json"),
                              ("glossary", "glossary.json"), ("qa_report", "translation_qa.json"),
                              ("progress", "progress.json")):
            if artifacts.get(key) != filename:
                errors.append(f"successful result does not declare artifact {key}={filename}")
            if not os.path.isfile(os.path.join(os.path.dirname(result_path), filename)):
                errors.append(f"successful result artifact is missing: {filename}")
    report = {"schema": RESULT_SCHEMA, "case_id": case_id, "valid": not errors,
              "errors": errors, "known_evidence_anchors": len(anchors), "sources_checked": len(sources)}
    _atomic_json(os.path.join(os.path.dirname(result_path), "validation.json"), report)
    return report


def finalize_case(case_path, output_dir, work_dir):
    with open(case_path, encoding="utf-8") as handle:
        case = json.load(handle)
    case_id = case.get("case_id", case.get("id", "")) or "case"
    case_work = os.path.join(work_dir, str(case_id))
    previous_issue_keys = set()
    previous_qa_path = os.path.join(output_dir, "translation_qa.json")
    if os.path.isfile(previous_qa_path):
        try:
            with open(previous_qa_path, encoding="utf-8") as handle:
                previous_qa = json.load(handle)
            previous_issue_keys = {f"{issue.get('code')}:{issue.get('unit_id', 'global')}"
                                   for issue in previous_qa.get("errors", []) + previous_qa.get("warnings", [])}
        except (OSError, ValueError, json.JSONDecodeError):
            previous_issue_keys = set()
    units = _read_jsonl(os.path.join(case_work, "units.jsonl"))
    with open(os.path.join(case_work, "scope.json"), encoding="utf-8") as handle:
        scope = json.load(handle)
    with open(os.path.join(case_work, "glossary.json"), encoding="utf-8") as handle:
        glossary = json.load(handle)
    if glossary.get("schema") != GLOSSARY_SCHEMA:
        raise ValueError("unsupported glossary schema")
    unit_map = {unit["unit_id"]: unit for unit in units}
    submitted = _translation_records(case_work)
    target_map = {}
    global_issues = []
    terms = glossary.get("terms", [])
    if not isinstance(terms, list):
        global_issues.append({"severity": "error", "code": "glossary_terms_must_be_list"})
        glossary = dict(glossary, terms=[])
        terms = []
    if any(unit["translation_policy"] == "translate" for unit in units) and not terms:
        global_issues.append({"severity": "warning", "code": "empty_glossary",
                              "message": "No glossary terms defined; terminology consistency cannot be mechanically verified. Consider running term_extract.py to generate candidate terms."})
    term_targets = {}
    for index, term in enumerate(terms):
        if not isinstance(term, dict):
            continue
        source_term = str(term.get("source", "")).strip().casefold()
        target_term = Q.normalize_text(str(term.get("target", ""))).casefold()
        if source_term in term_targets and term_targets[source_term] != target_term:
            global_issues.append({"severity": "error", "code": "conflicting_glossary_term",
                                  "term_index": index, "source_term": term.get("source")})
        term_targets[source_term] = target_term
    for index, record in enumerate(submitted):
        unit_id = record.get("unit_id") or record.get("id")
        location = record.get("_record_location", str(index))
        if not unit_id or unit_id not in unit_map:
            global_issues.append({"severity": "error", "code": "unknown_translation_unit",
                                  "unit_id": unit_id, "location": location})
            continue
        if unit_id in target_map:
            global_issues.append({"severity": "error", "code": "duplicate_translation_unit",
                                  "unit_id": unit_id, "location": location})
            continue
        digest = record.get("source_sha256")
        if not digest:
            global_issues.append({"severity": "error", "code": "missing_source_hash",
                                  "unit_id": unit_id, "location": location})
            continue
        if digest != unit_map[unit_id]["source_sha256"]:
            global_issues.append({"severity": "error", "code": "stale_source_hash",
                                  "unit_id": unit_id, "location": location})
            continue
        target = record.get("target", record.get("target_zh"))
        if not isinstance(target, str):
            global_issues.append({"severity": "error", "code": "target_must_be_string",
                                  "unit_id": unit_id, "location": location})
            continue
        target_map[unit_id] = record
    records = []
    all_issues = list(global_issues)
    translate_total = 0
    translate_complete = 0
    review_total = 0
    review_complete = 0
    for unit in units:
        policy = unit["translation_policy"]
        submitted_record = target_map.get(unit["unit_id"])
        review = submitted_record.get("review") if submitted_record is not None else None
        sentence_alignment = submitted_record.get("sentence_alignment", []) if submitted_record is not None else []
        if policy == "preserve" and submitted_record is None:
            target = unit["source"]
            notes = f"Preserved verbatim by policy for role={unit.get('role')}; source hash retained."
        elif submitted_record is not None:
            target = submitted_record["target"]
            notes = submitted_record.get("notes", "")
        else:
            target = ""
            notes = ""
        issues = []
        if policy == "translate":
            translate_total += 1
            checklist = Q.review_checklist(unit)
            review_total += len(checklist)
            review_complete += len(Q.resolved_review_ids(unit, review))
            if submitted_record is not None and target.strip():
                translate_complete += 1
            if submitted_record is None:
                all_issues.append({"severity": "error", "code": "missing_translation_unit",
                                   "unit_id": unit["unit_id"]})
            elif not isinstance(notes, str) or not notes.strip():
                issues.append({"severity": "warning", "code": "translation_basis_missing",
                               "message": "No translation rationale recorded; notes are recommended for auditability but not blocking."})
        issues.extend(Q.qa_unit(unit, target, glossary, scope["target_language"],
                                review=review, sentence_alignment=sentence_alignment)
                      if target or policy == "translate" else [])
        for issue in issues:
            issue["unit_id"] = unit["unit_id"]
        all_issues.extend(issues)
        records.append({"unit": unit, "target": target, "notes": notes, "issues": issues,
                        "review_checklist": Q.review_checklist(unit), "review": review,
                        "sentence_alignment": sentence_alignment,
                        "source_sha256": unit["source_sha256"]})
    errors = [issue for issue in all_issues if issue.get("severity") == "error"]
    warnings = [issue for issue in all_issues if issue.get("severity") == "warning"]

    # Quality metrics (informational, not blocking)
    protected_total = sum(1 for issue in all_issues if issue.get("code") == "protected_token_missing")
    protected_preserved = translate_complete - protected_total
    glossary_applied = sum(1 for issue in all_issues if issue.get("code") == "glossary_term_not_applied")
    glossary_total = sum(1 for unit in units if unit["translation_policy"] == "translate" and Q._source_forms_count(unit.get("source", "")) > 0) if hasattr(Q, '_source_forms_count') else 0

    qa = {
        "schema": Q.SCHEMA, "case_id": case_id, "valid": not errors,
        "n_units": len(units), "translate_total": translate_total,
        "translate_complete": translate_complete,
        "coverage": round(translate_complete / translate_total, 6) if translate_total else 1.0,
        "review_total": review_total, "review_complete": review_complete,
        "review_coverage": round(review_complete / review_total, 6) if review_total else 1.0,
        "error_count": len(errors), "warning_count": len(warnings),
        "errors": errors, "warnings": warnings,
        "quality_metrics": {
            "coverage_rate": round(translate_complete / translate_total, 4) if translate_total else 1.0,
            "review_coverage_rate": round(review_complete / review_total, 4) if review_total else 1.0,
            "protected_token_preservation_rate": round(protected_preserved / max(1, translate_complete), 4),
            "glossary_term_consistency": "n/a" if not terms else (
                "all_applied" if glossary_applied == 0 else f"{glossary_applied} unapplied"),
            "n_glossary_terms": len(terms),
        },
        "scope": ("Mechanical coverage/glossary/token/table/anchor checks plus explicit Agent/human review attestations. "
                  "Quality metrics are informational; neither marker warnings nor completed checklists are automatic semantic-equivalence or quality scores."),
    }
    bilingual = {"schema": BILINGUAL_SCHEMA, "case_id": case_id,
                 "target_language": scope["target_language"], "records": records}
    _atomic_json(os.path.join(output_dir, "bilingual.json"), bilingual)
    _atomic_text(os.path.join(output_dir, "bilingual.md"), Q.bilingual_markdown(records))
    _atomic_json(os.path.join(output_dir, "glossary.json"), glossary)
    _atomic_json(os.path.join(output_dir, "translation_qa.json"), qa)
    result_path = os.path.join(output_dir, "result.json")
    with open(result_path, encoding="utf-8") as handle:
        result = json.load(handle)
    result["sources"] = [{
        "unit_id": unit["unit_id"], "block_id": unit["source_id"] if unit["kind"] == "block" else None,
        "table_id": unit["source_id"] if unit["kind"] == "table" else None,
        "page": unit["page"], "bbox": unit["bbox"], "document_sha256": unit["document_sha256"],
    } for unit in units]
    result["artifacts"] = dict(result.get("artifacts", {}), bilingual="bilingual.md",
                               bilingual_md="bilingual.md", bilingual_json="bilingual.json",
                               source_units="source_units.md", glossary="glossary.json",
                               qa_report="translation_qa.json", progress="progress.json",
                               validation="validation.json")
    uncertainty = [item for item in result.get("uncertainty", [])
                   if not str(item).startswith("Source units are prepared.") and
                   not str(item).startswith("Translation QA passed, but output_contract fields") and
                   str(item) not in previous_issue_keys]
    uncertainty.extend(f"{issue.get('code')}:{issue.get('unit_id', 'global')}" for issue in errors + warnings)
    missing_contract = [field for field in _contract_fields(case) if result.get(field) is None]
    if not errors and missing_contract:
        uncertainty.append("Translation QA passed, but output_contract fields still require the Agent's task-specific answer: " + ",".join(missing_contract))
    result["uncertainty"] = list(dict.fromkeys(uncertainty))
    result["status"] = "partial" if errors or missing_contract else "success"
    result["change_log"] = list(result.get("change_log", [])) + [
        f"finalize wrote {len(records)} aligned units; errors={len(errors)}; warnings={len(warnings)}"]
    _atomic_json(result_path, result)
    progress = _record_progress(case_path, output_dir, work_dir, result=result)
    result["change_log"].append(
        f"resumable progress: translated={progress['n_translated']}/{progress['n_translate']}; next_batch={progress['next_batch']}")
    _atomic_json(result_path, result)
    validation = validate_result(case_path, result_path, work_dir)
    return qa, validation


def main(argv=None):
    parser = argparse.ArgumentParser(description="Evidence-anchored scientific translation workflow")
    subparsers = parser.add_subparsers(dest="command", required=True)
    prepare = subparsers.add_parser("prepare")
    prepare.add_argument("--case", default="/input/case.json")
    prepare.add_argument("--task", default="/input/task.md")
    prepare.add_argument("--out", default="/app/output")
    prepare.add_argument("--work", default="/app/work")
    prepare.add_argument("--pages", help="Inclusive page scope such as 1-3,5")
    prepare.add_argument("--sections", nargs="*", help="Case-insensitive section-title filters")
    prepare.add_argument("--unit-ids", nargs="*", help="Explicit unit or source IDs")
    prepare.add_argument("--batch-size", type=int, default=6)
    prepare.add_argument("--target-language", default="zh-CN")
    prepare.add_argument("--include-references", action="store_true")
    for name in ("finalize", "validate", "status"):
        command = subparsers.add_parser(name)
        command.add_argument("--case", default="/input/case.json")
        command.add_argument("--out", default="/app/output")
        command.add_argument("--work", default="/app/work")
    args = parser.parse_args(argv)
    try:
        if args.command == "prepare":
            result, details = prepare_case(args.case, args.task, args.out, args.work, args.pages,
                                           args.sections, args.unit_ids, args.batch_size,
                                           args.target_language, args.include_references)
            output = {"status": result["status"], "case_id": result["case_id"],
                      "units": details["scope"]["n_units"], "batches": len(details["batches"]),
                      "errors": details["evidence"]["errors"],
                      "next_action": result["translation_progress"]["next_action"]}
            print(json.dumps(output, ensure_ascii=False))
            return 0 if details["scope"]["n_units"] else 2
        if args.command == "status":
            progress = translation_status(args.case, args.out, args.work)
            print(json.dumps(progress, ensure_ascii=False))
            return 0
        if args.command == "finalize":
            qa, validation = finalize_case(args.case, args.out, args.work)
            print(json.dumps({"qa_valid": qa["valid"], "coverage": qa["coverage"],
                              "errors": qa["error_count"], "warnings": qa["warning_count"],
                              "contract_valid": validation["valid"]}, ensure_ascii=False))
            return 0 if qa["valid"] and validation["valid"] else 2
        report = validate_result(args.case, os.path.join(args.out, "result.json"), args.work)
        print(json.dumps(report, ensure_ascii=False))
        return 0 if report["valid"] else 2
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
