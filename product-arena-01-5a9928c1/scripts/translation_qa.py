#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Deterministic quality checks for evidence-anchored scientific translation.

The checks never estimate semantic translation quality. They enforce exact source
coverage, glossary compliance, protected-token retention and table shape, while
negation/discourse cues produce review warnings rather than automatic failure.
"""
from __future__ import annotations

from collections import Counter
import hashlib
import re
import unicodedata


SCHEMA = "sci-literature-translation/qa/v1"


def normalize_text(value):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", value or "")).strip()


def source_digest(value):
    return hashlib.sha256((value or "").encode("utf-8")).hexdigest()


def translation_view(value):
    """Normalize presentation-only line breaks without changing source evidence."""
    text = unicodedata.normalize("NFKC", value or "")
    text = re.sub(r"(?<=[A-Za-z])[-\u00ad][ \t]*\n[ \t]*(?=[a-z])", "", text)
    return re.sub(r"\s+", " ", text).strip()


def _add_spans(spans, pattern, text, kind, flags=0):
    for match in re.finditer(pattern, text, flags):
        token = match.group(0)
        if token:
            spans.append({"kind": kind, "token": token, "start": match.start(), "end": match.end()})


def extract_protected(text):
    """Extract exact tokens and numeric values, avoiding duplicate nested matches."""
    text = text or ""
    spans = []
    _add_spans(spans, r"https?://[^\s<>\]]+", text, "url")
    _add_spans(spans, r"\b10\.\d{4,9}/[-._;()/:A-Z0-9]+", text, "doi", re.I)
    _add_spans(spans, r"\$[^$\n]+\$|\\\([^\n]+?\\\)|\\\[[^\n]+?\\\]", text, "math")
    _add_spans(spans, r"\[\d+(?:\s*[-–—,]\s*\d+)*\]", text, "citation")
    _add_spans(spans, r"\((?:\d+|[sS]\d+)(?:[.-]\d+)?\)", text, "equation_number")
    protected_intervals = [(item["start"], item["end"]) for item in spans]

    def unprotected(match):
        return not any(start < match.end() and match.start() < end for start, end in protected_intervals)

    number_pattern = r"(?<![A-Za-z0-9])[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?%?"
    for match in re.finditer(number_pattern, text):
        if unprotected(match):
            spans.append({"kind": "number", "token": match.group(0),
                          "start": match.start(), "end": match.end()})
    # SI/physical unit symbols must survive; numbers are checked independently.
    unit_pattern = (
        r"(?<![A-Za-z0-9])(?:°C|°F|μg|µg|μg|μL|µL|μM|µM|μm|µm|"
        r"GHz|MHz|kHz|kDa|Da|GeV|MeV|keV|eV|kPa|MPa|GPa|mM|nM|"
        r"mmol|mol|mg|kg|nm|mm|cm|km|ms|min|Hz|kW|MW|mL|L|Pa|"
        r"rad|deg|wt%|vol%|V|A|W|J|K|s|h|g|m)(?![A-Za-z])"
    )
    for match in re.finditer(unit_pattern, text):
        if unprotected(match):
            spans.append({"kind": "unit", "token": match.group(0),
                          "start": match.start(), "end": match.end()})
    return sorted(spans, key=lambda item: (item["start"], item["end"], item["kind"]))


def _protected_key(item):
    token = unicodedata.normalize("NFKC", item["token"])
    token = re.sub(r"\s+", "", token)
    if item["kind"] in ("url", "doi", "math"):
        token = token.rstrip(".,;")
    return item["kind"], token


def compare_protected(source, target):
    expected = Counter(_protected_key(item) for item in extract_protected(source))
    observed = Counter(_protected_key(item) for item in extract_protected(target))
    issues = []
    for (kind, token), count in sorted(expected.items()):
        actual = observed.get((kind, token), 0)
        if actual < count:
            issues.append({
                "severity": "error", "code": "protected_token_missing", "kind": kind,
                "token": token, "expected_at_least": count, "observed": actual,
                "message": f"Protected {kind} token is missing or altered: {token}",
            })
    return issues


def _contains_term(text, term):
    if not term:
        return False
    if re.fullmatch(r"[\x00-\x7F]+", term):
        pattern = r"(?<![A-Za-z0-9])" + re.escape(term).replace(r"\ ", r"\s+") + r"(?![A-Za-z0-9])"
        return re.search(pattern, text, re.I) is not None
    return term.casefold() in (text or "").casefold()


def glossary_issues(source, target, glossary):
    issues = []
    source = translation_view(source)
    terms = glossary.get("terms", []) if isinstance(glossary, dict) else []
    for index, term in enumerate(terms):
        if not isinstance(term, dict):
            issues.append({"severity": "error", "code": "invalid_glossary_entry", "term_index": index})
            continue
        source_term = str(term.get("source", "")).strip()
        target_term = str(term.get("target", "")).strip()
        if not source_term or not target_term:
            issues.append({"severity": "error", "code": "incomplete_glossary_entry", "term_index": index})
            continue
        if _contains_term(source, source_term) and not _contains_term(target, target_term):
            issues.append({
                "severity": "error", "code": "glossary_term_not_applied",
                "source_term": source_term, "required_target": target_term,
                "message": f"Required translation for '{source_term}' is absent: {target_term}",
            })
    return issues


_SEMANTIC_CUES = [
    ("negation", r"\b(?:not|no|never|neither|nor|without|hardly|scarcely)\b",
     ["不", "无", "未", "没", "非", "并非", "没有", "避免", "禁止"]),
    ("restriction_only", r"\b(?:only|solely|exclusively)\b", ["仅", "只", "唯一", "仅仅"]),
    ("lower_bound", r"\bat\s+least\b", ["至少", "不少于", "不低于", "最低"]),
    ("upper_bound", r"\b(?:at\s+most|up\s+to)\b", ["至多", "最多", "不超过", "上限", "高达"]),
    ("condition_unless", r"\bunless\b", ["除非", "若不", "如果不"]),
    ("concession", r"\b(?:although|though|despite|in\s+spite\s+of|however|nevertheless)\b",
     ["尽管", "虽然", "然而", "但", "即使", "纵然", "不过"]),
    ("causality", r"\b(?:because|due\s+to|therefore|thus|consequently)\b",
     ["因为", "由于", "因此", "所以", "故", "源于", "归因", "从而"]),
]


def semantic_cue_issues(source, target):
    issues = []
    source = translation_view(source)
    for name, pattern, alternatives in _SEMANTIC_CUES:
        match = re.search(pattern, source, re.I)
        if match and not any(marker in target for marker in alternatives):
            issues.append({
                "severity": "warning", "code": "semantic_cue_review", "cue": name,
                "source_cue": match.group(0),
                "message": f"Review whether {name} is preserved; no deterministic failure is asserted.",
            })
    return issues


def _table_shape(text):
    rows = [line.strip() for line in (text or "").splitlines() if line.strip().startswith("|")]
    return [len(re.split(r"(?<!\\)\|", row)) - 2 for row in rows]


def table_issues(source, target):
    source_shape = _table_shape(source)
    target_shape = _table_shape(target)
    if source_shape != target_shape:
        return [{
            "severity": "error", "code": "table_shape_changed",
            "source_shape": source_shape, "target_shape": target_shape,
            "message": "Translated Markdown table must retain every row and column.",
        }]
    return []


def qa_unit(unit, target, glossary, target_language="zh-CN"):
    source = unit.get("source", "")
    target = target or ""
    issues = []
    policy = unit.get("translation_policy", "translate")
    if policy == "preserve":
        if target != source:
            issues.append({"severity": "error", "code": "preserved_unit_changed",
                           "message": "Equation, author or reference unit marked preserve must remain verbatim."})
        return issues
    if not target.strip():
        return [{"severity": "error", "code": "empty_translation", "message": "Target text is empty."}]
    issues.extend(compare_protected(source, target))
    issues.extend(glossary_issues(source, target, glossary))
    if unit.get("kind") == "table":
        issues.extend(table_issues(source, target))
    if target_language.lower().startswith("zh"):
        latin_words = re.findall(r"[A-Za-z]{2,}", source)
        if latin_words and len(source) >= 20 and not re.search(r"[\u3400-\u9fff]", target):
            issues.append({"severity": "error", "code": "target_language_missing",
                           "message": "A Chinese translation was requested but the target contains no Han characters."})
        if normalize_text(source) == normalize_text(target) and len(latin_words) >= 4:
            issues.append({"severity": "error", "code": "source_copied_without_translation",
                           "message": "The target copies a translatable source unit unchanged."})
    issues.extend(semantic_cue_issues(source, target))
    return issues


def bilingual_markdown(records):
    lines = ["# Evidence-anchored bilingual translation", ""]
    for record in records:
        unit = record["unit"]
        anchor = f"{unit['unit_id']} | page {unit.get('page')} | {unit.get('role')} | bbox={unit.get('bbox')}"
        lines.extend([f"## {unit['unit_id']}", f"<!-- {anchor} -->", "", "**Source**", ""])
        if unit.get("kind") == "table":
            lines.extend(["```text", unit["source"], "```", ""])
        else:
            lines.extend(["> " + line for line in unit["source"].splitlines()] + [""])
        lines.extend(["**Target**", "", record["target"], ""])
        if record.get("notes"):
            lines.extend(["**Translator note**: " + str(record["notes"]), ""])
        warnings = [issue for issue in record.get("issues", []) if issue["severity"] == "warning"]
        if warnings:
            lines.append("**Review warnings**")
            lines.extend(f"- {issue['code']}: {issue.get('message', '')}" for issue in warnings)
            lines.append("")
    return "\n".join(lines)
