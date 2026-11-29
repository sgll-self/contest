#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Reproduce controlled and public-paper evidence for the translation Skill.

No official fixed case, whiteboard answer or benchmark score is embedded. The
public real demo translates only the title/abstract of arXiv:1512.03385 and is
clearly separated from the platform's three hidden cases.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
SUBMISSION = os.path.dirname(HERE)
SCRIPTS = os.path.join(SUBMISSION, "scripts")
sys.path.insert(0, SCRIPTS)

import controlled_tests  # noqa: E402
import real_demo  # noqa: E402


def _save(path, value):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=1)


def _download_real(destination):
    if os.path.isfile(destination):
        with open(destination, "rb") as handle:
            if hashlib.sha256(handle.read()).hexdigest() == real_demo.EXPECTED_SHA256:
                return destination
    temporary = destination + ".download"
    try:
        with urllib.request.urlopen(real_demo.SOURCE_URL, timeout=60) as response, open(temporary, "wb") as handle:
            handle.write(response.read())
        with open(temporary, "rb") as handle:
            digest = hashlib.sha256(handle.read()).hexdigest()
        if digest != real_demo.EXPECTED_SHA256:
            raise ValueError(f"downloaded source hash mismatch: {digest}")
        os.replace(temporary, destination)
    finally:
        if os.path.exists(temporary):
            os.remove(temporary)
    return destination


def main(argv=None):
    parser = argparse.ArgumentParser(description="Reproduce scientific translation Skill evidence")
    parser.add_argument("--work", default=os.path.join(SUBMISSION, "execution", "work"))
    parser.add_argument("--out", default=os.path.join(SUBMISSION, "execution", "results"))
    parser.add_argument("--real-pdf", help="Reviewed arXiv:1512.03385 PDF; downloaded if omitted")
    parser.add_argument("--skip-real", action="store_true", help="Run only controlled checks; real demo is marked skipped")
    args = parser.parse_args(argv)
    os.makedirs(args.work, exist_ok=True)
    os.makedirs(args.out, exist_ok=True)
    run_work = tempfile.mkdtemp(prefix="reproduction-", dir=args.work)
    started = time.perf_counter()

    controlled_started = time.perf_counter()
    controlled = controlled_tests.run_controlled_tests(os.path.join(run_work, "controlled"), args.out)
    controlled_seconds = time.perf_counter() - controlled_started
    print("[A] controlled checks: " + json.dumps({
        "passed": controlled["passed"], "total": controlled["total"],
        "negative_passed": controlled["negative_passed"], "negative_total": controlled["negative_total"],
        "all_passed": controlled["all_passed"], "seconds": round(controlled_seconds, 4),
    }, ensure_ascii=False))

    if args.skip_real:
        real = {"all_passed": True, "status": "skipped_by_request", "checks": {},
                "note": "No real-paper claim is made in this mode."}
    else:
        real_started = time.perf_counter()
        try:
            pdf_path = args.real_pdf or _download_real(os.path.join(args.work, "real_paper.pdf"))
            real = real_demo.run_real_demo(pdf_path, os.path.join(run_work, "real"), args.out)
            real["status"] = "completed"
            real["seconds"] = round(time.perf_counter() - real_started, 4)
        except Exception as exc:
            real = {"all_passed": False, "status": "failed", "error": str(exc), "checks": {}}
        print("[B] public real demo: " + json.dumps(real, ensure_ascii=False))

    controlled_qa_path = os.path.join(args.out, "controlled_translation_qa.json")
    with open(controlled_qa_path, encoding="utf-8") as handle:
        controlled_qa = json.load(handle)
    acceptance = {
        "controlled_checks": controlled["all_passed"],
        "controlled_coverage": controlled_qa["coverage"] == 1.0,
        "real_demo": real["all_passed"],
    }
    wall = time.perf_counter() - started
    metrics = {
        "schema": "sci-literature-translation/demo-metrics/v1",
        "challenge_id": "product-arena-01-5a9928c1",
        "scoring_strategy": "human_review_only",
        "controlled": {
            "checks_passed": controlled["passed"], "checks_total": controlled["total"],
            "negative_controls_passed": controlled["negative_passed"],
            "negative_controls_total": controlled["negative_total"],
            "mutation_detection_rate": round(controlled["negative_passed"] / controlled["negative_total"], 6),
            "seconds": round(controlled_seconds, 4),
            "scope": controlled["translation_quality_scope"],
        },
        "real_demo": real,
        "acceptance": acceptance,
        "wall_time_s": round(wall, 2),
        "limitations": [
            "No official fixed-case answer or score is included.",
            "Mechanical QA detects specified integrity failures; it is not a semantic translation-quality metric.",
            "Negation/discourse warnings require human or Agent review and do not prove an error by themselves.",
            "The public real demo covers only the title and abstract on page 1, not the full paper.",
        ],
    }
    _save(os.path.join(args.out, "metrics.json"), metrics)
    print("DONE wall_time_s=" + str(round(wall, 2)))
    return 0 if all(acceptance.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
