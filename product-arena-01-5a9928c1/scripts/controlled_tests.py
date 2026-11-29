#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Controlled positive and mutation tests for the translation workflow."""
from __future__ import annotations

import copy
import json
import os
import shutil

from reportlab.lib.pagesizes import letter
from reportlab.lib.utils import simpleSplit
from reportlab.pdfgen import canvas

import parse_pdf as P
import translation_case as W
import translation_qa as Q
import verify as V


SOURCE_PARAGRAPHS = [
    "# Controlled terminology and fidelity fixture",
    "The perovskite solar cell retains 95.0% of its initial efficiency after 1000 h at 25 °C [1].",
    "Although the perovskite solar cell shows only a 2.0% loss, this result is not universal [2].",
    "The equation $E = mc^2$ and Figure 1 remain linked to the same evidence anchor.",
]
TARGET_BY_SOURCE = {
    SOURCE_PARAGRAPHS[0]: "# 受控术语与保真测试",
    SOURCE_PARAGRAPHS[1]: "钙钛矿太阳能电池在25 °C下经过1000 h后仍保持其初始效率的95.0% [1]。",
    SOURCE_PARAGRAPHS[2]: "尽管钙钛矿太阳能电池的损失仅为2.0%，但该结果并非普遍适用 [2]。",
    SOURCE_PARAGRAPHS[3]: "公式 $E = mc^2$ 和图1仍与同一证据锚点关联。",
}
GLOSSARY = {
    "schema": W.GLOSSARY_SCHEMA, "source_language": "en", "target_language": "zh-CN",
    "terms": [
        {"source": "perovskite solar cell", "target": "钙钛矿太阳能电池"},
        {"source": "initial efficiency", "target": "初始效率"},
    ],
}


def _save_json(path, value):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=1)


def _write_translations(case_work, records):
    path = os.path.join(case_work, "translations", "batch_001.jsonl")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def run_workflow_variant(root, name, mutation=None, glossary_override=None):
    case_dir = os.path.join(root, name, "input")
    out_dir = os.path.join(root, name, "output")
    work_dir = os.path.join(root, name, "work")
    os.makedirs(case_dir, exist_ok=True)
    source_path = os.path.join(case_dir, "controlled.txt")
    with open(source_path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write("\n\n".join(SOURCE_PARAGRAPHS))
    case = {"case_id": "controlled-translation", "materials": [{"path": source_path}],
            "output_contract": {"required": ["answer"]}}
    case_path = os.path.join(case_dir, "case.json")
    task_path = os.path.join(case_dir, "task.md")
    _save_json(case_path, case)
    with open(task_path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write("Translate every supplied paragraph into Chinese and preserve evidence anchors.")
    result, details = W.prepare_case(case_path, task_path, out_dir, work_dir, batch_size=6)
    case_work = os.path.join(work_dir, "controlled-translation")
    _save_json(os.path.join(case_work, "glossary.json"), glossary_override or GLOSSARY)
    units = W._read_jsonl(os.path.join(case_work, "units.jsonl"))
    records = [{"unit_id": unit["unit_id"], "source_sha256": unit["source_sha256"],
                "target": TARGET_BY_SOURCE[unit["source"]], "notes": "controlled fixture"}
               for unit in units]
    if mutation:
        records = mutation(records)
    _write_translations(case_work, records)
    result_path = os.path.join(out_dir, "result.json")
    with open(result_path, encoding="utf-8") as handle:
        saved_result = json.load(handle)
    saved_result["answer"] = "Controlled demonstration translation completed from the supplied source."
    _save_json(result_path, saved_result)
    qa, validation = W.finalize_case(case_path, out_dir, work_dir)
    with open(result_path, encoding="utf-8") as handle:
        saved_result = json.load(handle)
    return {"qa": qa, "validation": validation, "result": saved_result,
            "details": details, "out": out_dir, "work": work_dir,
            "case": case_path, "task": task_path}


def build_pdf(path):
    width, height = letter
    c = canvas.Canvas(path, pagesize=letter)
    c.setFont("Helvetica-Bold", 15)
    c.drawString(50, 740, "Controlled Translation of Perovskite Stability")
    c.setFont("Helvetica", 9)
    y = 710
    abstract = ("Abstract—This controlled document tests terminology, numbers, citations, tables and formulas "
                "during evidence-anchored scientific translation.")
    for line in simpleSplit(abstract, "Helvetica", 9, 500):
        c.drawString(50, y, line)
        y -= 12
    c.setFont("Helvetica-Bold", 10)
    c.drawString(50, y - 10, "1. Methods")
    y -= 30
    c.setFont("Helvetica", 9)
    body = ("The perovskite solar cell retains 95.0% of its initial efficiency after 1000 h at 25 °C [1]. "
            "However, the unencapsulated device does not retain stability under humidity.")
    for line in simpleSplit(body, "Helvetica", 9, 500):
        c.drawString(50, y, line)
        y -= 12
    y -= 12
    c.drawString(60, y, "PCE = 18.5% (1)")
    y -= 28
    c.setFont("Helvetica", 8)
    c.drawString(50, y, "Table 1. Controlled parameters for translation.")
    y -= 10
    columns = [50, 230, 390, 520]
    top = y
    row_height = 22
    rows = [["Parameter", "Value", "Unit"], ["Bandgap", "1.55", "eV"], ["Thickness", "500", "nm"]]
    for x in columns:
        c.line(x, top, x, top - row_height * len(rows))
    for row in range(len(rows) + 1):
        c.line(columns[0], top - row * row_height, columns[-1], top - row * row_height)
    for row_index, row in enumerate(rows):
        for col_index, value in enumerate(row):
            c.drawString(columns[col_index] + 4, top - row_index * row_height - 15, value)
    c.setFont("Helvetica", 8)
    c.drawCentredString(width / 2, 25, "1")
    c.showPage()
    c.setFont("Helvetica-Bold", 10)
    c.drawString(50, 730, "2. Results")
    c.setFont("Helvetica", 9)
    result = "Although the perovskite solar cell shows only a 2.0% loss, this result is not universal [2]."
    y = 710
    for line in simpleSplit(result, "Helvetica", 9, 500):
        c.drawString(50, y, line)
        y -= 12
    c.setFont("Helvetica-Bold", 10)
    c.drawString(50, y - 20, "References")
    c.setFont("Helvetica", 8)
    c.drawString(50, y - 40, "[1] Controlled reference one.")
    c.drawString(50, y - 55, "[2] Controlled reference two.")
    c.drawCentredString(width / 2, 25, "2")
    c.showPage()
    c.save()
    return path


def _has_issue(report, code):
    return any(issue.get("code") == code for issue in report["qa"]["errors"] + report["qa"]["warnings"])


def run_controlled_tests(workdir, outdir):
    os.makedirs(workdir, exist_ok=True)
    os.makedirs(outdir, exist_ok=True)
    variants = os.path.join(workdir, "variants")
    valid = run_workflow_variant(variants, "valid")
    checks = {
        "valid_translation_workflow": valid["qa"]["valid"] and valid["validation"]["valid"],
        "complete_aligned_coverage": valid["qa"]["coverage"] == 1.0 and valid["qa"]["n_units"] == 4,
        "contract_and_real_anchors": valid["result"]["status"] == "success" and
            valid["validation"]["known_evidence_anchors"] == 8,
    }

    def wrong_term(records):
        records[1]["target"] = records[1]["target"].replace("钙钛矿太阳能电池", "钙钛矿电池")
        return records

    def drop_citation(records):
        records[1]["target"] = records[1]["target"].replace(" [1]", "")
        return records

    def wrong_number(records):
        records[1]["target"] = records[1]["target"].replace("95.0", "95.1")
        return records

    def missing_unit(records):
        return records[:-1]

    def duplicate_unit(records):
        return records + [copy.deepcopy(records[0])]

    def stale_hash(records):
        records[0]["source_sha256"] = "0" * 64
        return records

    def omitted_negation(records):
        records[2]["target"] = records[2]["target"].replace("并非普遍适用", "普遍适用")
        return records

    def copied_source(records):
        records[1]["target"] = SOURCE_PARAGRAPHS[1]
        return records

    mutations = {
        "wrong_glossary_term_rejected": ("wrong_term", wrong_term, "glossary_term_not_applied"),
        "dropped_citation_rejected": ("drop_citation", drop_citation, "protected_token_missing"),
        "changed_number_rejected": ("wrong_number", wrong_number, "protected_token_missing"),
        "missing_unit_rejected": ("missing_unit", missing_unit, "missing_translation_unit"),
        "duplicate_unit_rejected": ("duplicate_unit", duplicate_unit, "duplicate_translation_unit"),
        "stale_source_hash_rejected": ("stale_hash", stale_hash, "stale_source_hash"),
        "copied_source_rejected": ("copied_source", copied_source, "source_copied_without_translation"),
    }
    negative = {}
    for check_name, (directory, mutation, code) in mutations.items():
        report = run_workflow_variant(variants, directory, mutation)
        negative[check_name] = not report["qa"]["valid"] and _has_issue(report, code)
    empty_glossary = run_workflow_variant(
        variants, "empty_glossary", glossary_override={"schema": W.GLOSSARY_SCHEMA, "terms": []})
    negative["empty_glossary_rejected"] = _has_issue(empty_glossary, "empty_glossary")
    conflicting_glossary = copy.deepcopy(GLOSSARY)
    conflicting_glossary["terms"].append({"source": "perovskite solar cell", "target": "钙钛矿电池"})
    conflict = run_workflow_variant(variants, "conflicting_glossary", glossary_override=conflicting_glossary)
    negative["conflicting_glossary_rejected"] = _has_issue(conflict, "conflicting_glossary_term")
    negation = run_workflow_variant(variants, "negation_warning", omitted_negation)
    checks["omitted_negation_requires_review"] = _has_issue(negation, "semantic_cue_review")
    checks["dehyphenated_translation_view_preserves_words"] = Q.translation_view("learn-\ning difﬁcult") == "learning difficult"

    table_unit = {"kind": "table", "translation_policy": "translate",
                  "source": "| Parameter | Value |\n| --- | --- |\n| Bandgap | 1.55 eV |"}
    table_good = Q.qa_unit(table_unit, "| 参数 | 数值 |\n| --- | --- |\n| 带隙 | 1.55 eV |", {"terms": []})
    checks["table_translation_shape_preserved"] = not table_good
    # A deleted row is rejected by the table-shape check.
    table_bad = Q.qa_unit(table_unit, "| 参数 | 数值 |\n| --- | --- |", {"terms": []})
    negative["table_row_deletion_rejected"] = any(issue["code"] == "table_shape_changed" for issue in table_bad)
    preserved = {"kind": "block", "translation_policy": "preserve", "source": "$E=mc^2$"}
    negative["preserved_formula_mutation_rejected"] = any(
        issue["code"] == "preserved_unit_changed" for issue in Q.qa_unit(preserved, "$E=mc^3$", {"terms": []}))

    try:
        W.prepare_case(valid["case"], valid["task"], valid["out"], valid["work"])
        overwrite_refused = False
    except ValueError as exc:
        overwrite_refused = "refusing to overwrite" in str(exc)
    checks["existing_translation_work_is_protected"] = overwrite_refused

    invalid_result_path = os.path.join(valid["out"], "result.json")
    with open(invalid_result_path, encoding="utf-8") as handle:
        invalid_result = json.load(handle)
    invalid_result["sources"] = [{"unit_id": "d0:not-a-unit", "page": 999}]
    _save_json(invalid_result_path, invalid_result)
    invalid_validation = W.validate_result(valid["case"], invalid_result_path, valid["work"])
    negative["unknown_evidence_anchor_rejected"] = not invalid_validation["valid"]

    missing_dir = os.path.join(variants, "missing_material")
    os.makedirs(missing_dir, exist_ok=True)
    missing_case = {"case_id": "missing-material", "materials": [{"path": "absent.pdf"}],
                    "output_contract": {"required": ["answer"]}}
    missing_case_path = os.path.join(missing_dir, "case.json")
    missing_task = os.path.join(missing_dir, "task.md")
    _save_json(missing_case_path, missing_case)
    with open(missing_task, "w", encoding="utf-8") as handle:
        handle.write("Translate the absent source without inventing content.")
    missing_result, missing_details = W.prepare_case(
        missing_case_path, missing_task, os.path.join(missing_dir, "out"), os.path.join(missing_dir, "work"))
    checks["missing_material_is_honest_failure"] = (
        missing_result["status"] == "failed" and not missing_details["evidence"]["documents"] and
        bool(missing_details["evidence"]["errors"]))

    pdf_path = build_pdf(os.path.join(workdir, "controlled_translation.pdf"))
    parsed, _ = P.parse(pdf_path, case_id="controlled-translation-pdf")
    _, pdf_units = W._pdf_units(pdf_path, 0)
    parsed_path = os.path.join(outdir, "controlled_source_parsed.json")
    _save_json(parsed_path, parsed)
    verify = V.verify(pdf_path, parsed_path)
    _save_json(os.path.join(outdir, "controlled_source_verify.json"), verify)
    block_text = [block["text"] for block in parsed["blocks"]]
    first_position = next((block["reading_order"] for block in parsed["blocks"] if "95.0%" in block["text"]), None)
    second_position = next((block["reading_order"] for block in parsed["blocks"] if "2.0%" in block["text"]), None)
    checks.update({
        "pdf_units_have_evidence_anchors": bool(pdf_units) and all(
            unit["page"] >= 1 and unit["bbox"] is not None for unit in pdf_units),
        "pdf_cross_page_reading_order": first_position is not None and second_position is not None and first_position < second_position,
        "pdf_formula_and_table_detected": bool(parsed["equations"]) and bool(parsed["tables"]),
        "pdf_anchor_coverage": verify["reading_anchor_coverage"] == 1.0 and not verify["reading_anchor_errors"],
        "pdf_title_and_references_present": any("Controlled Translation" in text for text in block_text) and
            sum(block["role"] == "reference" for block in parsed["blocks"]) >= 2,
    })

    # Preserve only the unmodified valid example as public demonstration evidence.
    for filename in ("bilingual.md", "bilingual.json", "translation_qa.json", "glossary.json"):
        shutil.copy2(os.path.join(valid["out"], filename), os.path.join(outdir, "controlled_" + filename))
    all_checks = dict(checks)
    all_checks.update(negative)
    report = {
        "schema": "sci-literature-translation/controlled-checks/v1",
        "checks": checks, "negative_controls": negative,
        "passed": sum(bool(value) for value in checks.values()), "total": len(checks),
        "negative_passed": sum(bool(value) for value in negative.values()),
        "negative_total": len(negative),
        "all_passed": all(all_checks.values()),
        "reference": "Runtime-generated controlled source and deliberately mutated translations; not official cases.",
        "translation_quality_scope": "The valid translation is a controlled fixture. Checks measure mechanical validation, not general semantic quality.",
    }
    _save_json(os.path.join(outdir, "translation_checks.json"), report)
    return report
