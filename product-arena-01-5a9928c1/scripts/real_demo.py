#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Public-paper title/abstract demonstration; never an official-case answer."""
from __future__ import annotations

import json
import os
import shutil
import tempfile

import translation_case as W


SOURCE_URL = "https://arxiv.org/pdf/1512.03385"
EXPECTED_SHA256 = "1e0651b6810ecba34a3dbc5b5b0209226f889004607c1f203540a48d64e5a93a"
SELECTED_IDS = ["d0:p1_b0", "d0:p1_b2", "d0:p1_b3", "d0:p1_b4"]
TRANSLATIONS = {
    "p1_b0": "用于图像识别的深度残差学习",
    "p1_b2": "摘要",
    "p1_b3": (
        "更深的神经网络更难训练。本文提出一种残差学习框架，以降低训练比以往所用网络深得多的网络的难度。"
        "本文将各层显式重构为参照层输入来学习残差函数，而不是学习无参照的函数。全面的实证证据表明，"
        "这些残差网络更易于优化，并且能够通过显著增加深度来提高精度。在 ImageNet 数据集上，本文评估了"
        "深度最高达 152 层的残差网络；其深度是 VGG 网络的 8 倍 [41]，但复杂度仍更低。这些残差网络的"
        "集成模型在 ImageNet 测试集上取得了 3.57% 的错误率。该结果在 ILSVRC 2015 分类任务中获得第 1 名。"
        "本文还给出了在 CIFAR-10 上使用 100 层和 1000 层网络的分析。"
    ),
    "p1_b4": (
        "表示的深度对于许多视觉识别任务至关重要。仅仅由于本文采用的极深表示，便在 COCO 目标检测数据集上"
        "取得了 28% 的相对提升。深度残差网络是本文提交给 ILSVRC 和 COCO 2015 竞赛的成果之基础（见脚注 1），"
        "并在 ImageNet 检测、ImageNet 定位、COCO 检测和 COCO 分割任务中均获得第 1 名。"
    ),
}
GLOSSARY = {
    "schema": W.GLOSSARY_SCHEMA, "source_language": "en", "target_language": "zh-CN",
    "terms": [
        {"source": "residual learning", "target": "残差学习"},
        {"source": "residual functions", "target": "残差函数"},
        {"source": "residual networks", "target": "残差网络"},
        {"source": "residual nets", "target": "残差网络"},
        {"source": "ImageNet", "target": "ImageNet"},
        {"source": "COCO", "target": "COCO"},
    ],
}


def _save(path, value):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=1)


def run_real_demo(pdf_path, workdir, outdir):
    os.makedirs(workdir, exist_ok=True)
    os.makedirs(outdir, exist_ok=True)
    actual_hash = W._sha256_file(pdf_path)
    if actual_hash != EXPECTED_SHA256:
        raise ValueError("real demo PDF SHA-256 does not match the reviewed arXiv source")
    root = tempfile.mkdtemp(prefix="real-translation-", dir=workdir)
    case_dir = os.path.join(root, "input")
    out = os.path.join(root, "output")
    work = os.path.join(root, "work")
    os.makedirs(case_dir, exist_ok=True)
    case = {"case_id": "public-resnet-abstract", "materials": [{"path": pdf_path}],
            "output_contract": {"required": ["answer"]}}
    case_path = os.path.join(case_dir, "case.json")
    task_path = os.path.join(case_dir, "task.md")
    _save(case_path, case)
    with open(task_path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write("Demonstration only: translate the title and abstract into Chinese with source anchors.")
    W.prepare_case(case_path, task_path, out, work, unit_ids=SELECTED_IDS, batch_size=4)
    case_work = os.path.join(work, "public-resnet-abstract")
    _save(os.path.join(case_work, "glossary.json"), GLOSSARY)
    units = W._read_jsonl(os.path.join(case_work, "units.jsonl"))
    if [unit["unit_id"] for unit in units] != SELECTED_IDS:
        raise ValueError("real demo source anchors changed; reviewed translation was not applied")
    records = [{"unit_id": unit["unit_id"], "source_sha256": unit["source_sha256"],
                "target": TRANSLATIONS[unit["source_id"]],
                "notes": "Public abstract demonstration; not an official test case."} for unit in units]
    W._write_jsonl(os.path.join(case_work, "translations", "batch_001.jsonl"), records)
    result_path = os.path.join(out, "result.json")
    with open(result_path, encoding="utf-8") as handle:
        result = json.load(handle)
    result["answer"] = "标题与摘要的逐段中英对照见 bilingual.md；术语表和核验结果分别见 glossary.json 与 translation_qa.json。"
    _save(result_path, result)
    qa, validation = W.finalize_case(case_path, out, work)
    for filename in ("bilingual.md", "bilingual.json", "translation_qa.json", "glossary.json", "result.json"):
        shutil.copy2(os.path.join(out, filename), os.path.join(outdir, "real_" + filename))
    with open(os.path.join(case_work, "evidence.json"), encoding="utf-8") as handle:
        public_evidence = json.load(handle)
    for document in public_evidence.get("documents", []):
        document["input_path"] = SOURCE_URL
        document.pop("parsed_path", None)
    _save(os.path.join(outdir, "real_evidence.json"), public_evidence)
    checks = {
        "real_demo_qa_and_contract": qa["valid"] and validation["valid"],
        "real_demo_full_scope": qa["coverage"] == 1.0 and qa["n_units"] == 4,
        "real_demo_anchors": all(unit["page"] == 1 and unit["bbox"] for unit in units),
        "real_demo_dehyphenation": "learning residual functions" in units[2]["translation_text"],
    }
    report = {"schema": "sci-literature-translation/real-demo/v1", "source_url": SOURCE_URL,
              "sha256": actual_hash, "scope": "title and two abstract text blocks on page 1 only",
              "checks": checks, "all_passed": all(checks.values()),
              "qa_errors": qa["error_count"], "qa_warnings": qa["warning_count"],
              "note": "Agent-authored public demonstration; no independent human translation score is claimed."}
    _save(os.path.join(outdir, "real_demo_checks.json"), report)
    return report
