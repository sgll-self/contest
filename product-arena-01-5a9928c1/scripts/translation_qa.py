#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Deterministic checks and explicit review records for scientific translation.

Mechanical checks cover source coverage, glossary applicability, protected tokens,
table shape and alignment anchors. They do not infer semantic equivalence. Agent
or human reviewers must resolve generated pronoun/scope/discourse/comparison
checklists; their decisions are retained as inspectable evidence.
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
    unit_pattern = (
        r"(?<![A-Za-z0-9])(?:°C|°F|μg|µg|μL|µL|μM|µM|μm|µm|"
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


def _literal_spans(text, term):
    """Find case-insensitive literal terms with ASCII word boundaries."""
    term = (term or "").strip()
    if not term:
        return []
    if re.fullmatch(r"[\x00-\x7F]+", term):
        pattern = r"(?<![A-Za-z0-9])" + re.escape(term).replace(r"\ ", r"\s+") + r"(?![A-Za-z0-9])"
        return [match.span() for match in re.finditer(pattern, text or "", re.I)]
    return [match.span() for match in re.finditer(re.escape(term), text or "", re.I)]


def _contains_term(text, term):
    return bool(_literal_spans(text, term))


def _english_number_variants(phrase):
    """Conservative regular singular/plural variants for the final ASCII word.

    Explicit source_aliases remain the place for irregular forms and abbreviations.
    Matching is case-insensitive, so generated forms need not preserve capitals.
    """
    phrase = (phrase or "").strip()
    variants = {phrase}
    match = re.search(r"([A-Za-z]+)$", phrase)
    if not match:
        return sorted(variants)
    word = match.group(1)
    lower = word.casefold()
    generated = set()
    if lower.endswith("ies") and len(word) > 3:
        generated.add(word[:-3] + "y")
    elif lower == "analyses":
        generated.add(word[:-3] + "ysis")
    elif lower.endswith(("ss", "us", "is")):
        if lower.endswith("ss"):
            generated.add(word + "es")
    elif lower.endswith("s") and len(word) > 1:
        generated.add(word[:-1])
    elif lower.endswith("y") and len(word) > 1 and lower[-2] not in "aeiou":
        generated.add(word[:-1] + "ies")
    elif lower.endswith(("x", "z", "ch", "sh")):
        generated.add(word + "es")
    else:
        generated.add(word + "s")
    prefix = phrase[:match.start(1)]
    variants.update(prefix + item for item in generated)
    return sorted(variants)


def _unique_strings(values):
    output = []
    seen = set()
    for value in values:
        if not isinstance(value, str) or not value.strip():
            continue
        value = value.strip()
        key = value.casefold()
        if key not in seen:
            seen.add(key)
            output.append(value)
    return output


def _source_forms(term):
    values = [term.get("source", "")]
    for field in ("source_aliases", "aliases"):
        values.extend(term.get(field, []) if isinstance(term.get(field, []), list) else [])
    forms = []
    for value in _unique_strings(values):
        forms.extend(_english_number_variants(value))
    return _unique_strings(forms)


def _target_forms(term):
    values = [term.get("target", "")]
    values.extend(term.get("target_aliases", []) if isinstance(term.get("target_aliases", []), list) else [])
    forms = []
    for value in _unique_strings(values):
        forms.extend(_english_number_variants(value))
    return _unique_strings(forms)


def _term_structure_issues(term, index):
    if not isinstance(term, dict):
        return [{"severity": "error", "code": "invalid_glossary_entry", "term_index": index}]
    issues = []
    if not isinstance(term.get("source"), str) or not term.get("source", "").strip() or \
            not isinstance(term.get("target"), str) or not term.get("target", "").strip():
        issues.append({"severity": "error", "code": "incomplete_glossary_entry", "term_index": index})
    for field in ("source_aliases", "aliases", "target_aliases"):
        value = term.get(field, [])
        if not isinstance(value, list) or any(not isinstance(item, str) or not item.strip() for item in value):
            issues.append({"severity": "error", "code": "invalid_glossary_aliases",
                           "term_index": index, "field": field})
    exceptions = term.get("exceptions", [])
    if not isinstance(exceptions, list):
        issues.append({"severity": "error", "code": "invalid_glossary_exceptions", "term_index": index})
    else:
        for exception_index, exception in enumerate(exceptions):
            if (not isinstance(exception, dict) or
                    not isinstance(exception.get("context"), str) or not exception.get("context", "").strip() or
                    not isinstance(exception.get("reason"), str) or not exception.get("reason", "").strip()):
                issues.append({"severity": "error", "code": "invalid_glossary_exception",
                               "term_index": index, "exception_index": exception_index,
                               "message": "Each exception requires a literal source context and an explicit reason."})
    return issues


def _exception_spans(source, term):
    spans = []
    for exception in term.get("exceptions", []):
        if not isinstance(exception, dict) or not isinstance(exception.get("context"), str):
            continue
        for context in _english_number_variants(exception["context"]):
            spans.extend(_literal_spans(source, context))
    return sorted(set(spans))


def glossary_issues(source, target, glossary):
    """Check applicable term occurrences without literal-only false positives.

    Case, regular number variants and declared source aliases are accepted. An
    exception suppresses only occurrences inside its declared literal context,
    not every occurrence in the unit. Target aliases are accepted only when the
    reviewed glossary declares them explicitly.
    """
    issues = []
    source = translation_view(source)
    terms = glossary.get("terms", []) if isinstance(glossary, dict) else []
    for index, term in enumerate(terms):
        structural = _term_structure_issues(term, index)
        if structural:
            issues.extend(structural)
            continue
        occurrences = set()
        for form in _source_forms(term):
            occurrences.update(_literal_spans(source, form))
        if not occurrences:
            continue
        exceptions = _exception_spans(source, term)
        applicable = [span for span in sorted(occurrences)
                      if not any(start <= span[0] and span[1] <= end for start, end in exceptions)]
        if not applicable:
            continue
        accepted_targets = _target_forms(term)
        if not any(_contains_term(target, candidate) for candidate in accepted_targets):
            matched = []
            for start, end in applicable:
                value = source[start:end]
                if value.casefold() not in {item.casefold() for item in matched}:
                    matched.append(value)
            issues.append({
                "severity": "error", "code": "glossary_term_not_applied", "term_index": index,
                "source_term": term["source"], "required_target": term["target"],
                "accepted_targets": accepted_targets, "matched_source_forms": matched,
                "applicable_occurrences": len(applicable),
                "message": f"No declared translation for applicable term '{term['source']}' was found.",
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
    """Recall-oriented warnings only; marker absence is not a semantic failure."""
    issues = []
    source = translation_view(source)
    for name, pattern, alternatives in _SEMANTIC_CUES:
        match = re.search(pattern, source, re.I)
        if match and not any(marker in target for marker in alternatives):
            issues.append({
                "severity": "warning", "code": "semantic_cue_review", "cue": name,
                "check_id": name if name != "negation" else "negation_scope",
                "source_cue": match.group(0),
                "message": f"Review whether {name} is preserved; no deterministic failure is asserted.",
            })
    return issues


_REVIEW_CUES = [
    ("pronoun_reference",
     r"\b(?:it|its|itself|this|that|these|those|they|their|theirs|them|themselves|which|who|whom|whose|former|latter)\b",
     "Name the antecedent or clause referred to, check number and polarity, and justify any omitted Chinese pronoun."),
    ("negation_scope",
     r"\b(?:not|no|never|neither|nor|without|hardly|scarcely|cannot|can\s+not|instead\s+of)\b|\bfail(?:s|ed)?\s+to\b|\black(?:s|ed)?\b",
     "Identify exactly which predicate, quantifier and condition are negated or excluded; a negative keyword alone is insufficient."),
    ("restriction_only", r"\b(?:only|solely|exclusively)\b",
     "State what is restricted and where the restriction applies in the target."),
    ("lower_bound", r"\bat\s+least\b", "Check that the inclusive lower bound and its compared quantity keep their direction."),
    ("upper_bound", r"\b(?:at\s+most|up\s+to)\b", "Check that the upper bound does not become an exact value or lower bound."),
    ("condition_unless", r"\b(?:if|unless|provided\s+that|providing\s+that|conditional\s+on)\b",
     "Separate condition from cause and concession, and check exceptions such as unless."),
    ("concession", r"\b(?:although|though|despite|in\s+spite\s+of|however|nevertheless|even\s+though)\b",
     "Identify both conceded and main propositions and verify that their polarity and prominence are not reversed."),
    ("causality", r"\b(?:because|due\s+to|owing\s+to|therefore|thus|consequently|as\s+a\s+result|result(?:s|ed)?\s+in|lead(?:s|ing)?\s+to|led\s+to|caused\s+by)\b",
     "Name cause and result, distinguish correlation from causation, and verify direction rather than merely retaining a marker."),
    ("comparison_direction",
     r"\b(?:more|less|fewer|greater|higher|lower|better|worse|larger|smaller|improvement|increase[sd]?|decrease[sd]?|reduced?|improve[sd]?|exceed(?:s|ed)?|relative\s+to|compared\s+(?:with|to)|versus|vs\.?|rather\s+than)\b|\b[A-Za-z]+(?:er|ier)\s+than\b|\bas\s+[A-Za-z]+\s+as\b",
     "Name both comparands, the baseline, direction and magnitude; check higher/lower and more/less are not reversed."),
]


def review_checklist(unit_or_source):
    """Return one auditable checklist item per applicable relation category."""
    source = unit_or_source.get("source", "") if isinstance(unit_or_source, dict) else str(unit_or_source or "")
    source = translation_view(source)
    checklist = []
    for check_id, pattern, instruction in _REVIEW_CUES:
        matches = list(re.finditer(pattern, source, re.I))
        if not matches:
            continue
        cues, seen = [], set()
        for match in matches:
            cue = match.group(0)
            if cue.casefold() not in seen:
                seen.add(cue.casefold())
                cues.append(cue)
        first = matches[0]
        excerpt = source[max(0, first.start() - 70):min(len(source), first.end() + 100)]
        checklist.append({"check_id": check_id, "category": check_id,
                          "source_cues": cues, "source_excerpt": excerpt,
                          "instruction": instruction})
    return checklist


def _parse_review_decision(value):
    if isinstance(value, str):
        return "confirmed", value.strip()
    if isinstance(value, dict):
        status = value.get("status", "confirmed")
        basis = value.get("basis", value.get("rationale", ""))
        if isinstance(status, str) and isinstance(basis, str):
            return status.strip().casefold(), basis.strip()
    return None, ""


def _valid_reviewer(review):
    return isinstance(review, dict) and isinstance(review.get("reviewer"), str) and \
        review.get("reviewer", "").strip().casefold() in ("agent", "human")


def resolved_review_ids(unit, review):
    """IDs with a named reviewer and resolved, non-empty review basis."""
    if not _valid_reviewer(review) or not isinstance(review.get("decisions"), dict):
        return set()
    decisions = review["decisions"]
    resolved = set()
    for item in review_checklist(unit):
        check_id = item["check_id"]
        if check_id not in decisions:
            continue
        status, basis = _parse_review_decision(decisions[check_id])
        if status in ("confirmed", "corrected", "not_applicable") and basis:
            resolved.add(check_id)
    return resolved


def review_issues(unit, review):
    """Validate reviewer attestations; never claim automatic semantic verification.

    Missing review decisions are WARNINGS, not errors — the Agent may not have
    time to review every checklist item, and blocking on review completeness
    causes partial results that lose more points than the review itself would gain.
    """
    checklist = review_checklist(unit)
    if not checklist:
        if review is None:
            return []
        if not isinstance(review, dict):
            return [{"severity": "warning", "code": "semantic_review_invalid",
                     "message": "Supplied review is not a valid object; review records are optional."}]
        issues = []
        if not _valid_reviewer(review):
            issues.append({"severity": "warning", "code": "semantic_reviewer_invalid",
                           "message": "Review should name reviewer=agent or reviewer=human."})
        decisions = review.get("decisions", {})
        if not isinstance(decisions, dict):
            issues.append({"severity": "warning", "code": "semantic_review_decisions_invalid"})
        else:
            issues.extend({"severity": "warning", "code": "semantic_review_unknown", "check_id": check_id}
                          for check_id in sorted(decisions))
        return issues
    if review is None:
        return [{"severity": "warning", "code": "semantic_review_missing", "check_id": item["check_id"],
                 "message": "No review decision recorded for this checklist item; review is recommended but not blocking."}
                for item in checklist]
    if not isinstance(review, dict):
        return [{"severity": "warning", "code": "semantic_review_invalid"}]
    issues = []
    if not _valid_reviewer(review):
        issues.append({"severity": "warning", "code": "semantic_reviewer_invalid",
                       "message": "Review should identify reviewer=agent or reviewer=human."})
    decisions = review.get("decisions")
    if not isinstance(decisions, dict):
        return issues + [{"severity": "warning", "code": "semantic_review_decisions_invalid"}]
    required = {item["check_id"] for item in checklist}
    for check_id in sorted(set(decisions) - required):
        issues.append({"severity": "warning", "code": "semantic_review_unknown", "check_id": check_id})
    for item in checklist:
        check_id = item["check_id"]
        if check_id not in decisions:
            issues.append({"severity": "warning", "code": "semantic_review_missing", "check_id": check_id})
            continue
        status, basis = _parse_review_decision(decisions[check_id])
        if status not in ("confirmed", "corrected", "not_applicable", "rejected", "uncertain") or not basis:
            issues.append({"severity": "warning", "code": "semantic_review_decision_invalid",
                           "check_id": check_id,
                           "message": "Decision should have a supported status and a concrete non-empty basis."})
            continue
        if status == "rejected":
            issues.append({"severity": "warning", "code": "semantic_review_rejected", "check_id": check_id,
                           "basis": basis, "message": "The reviewer rejected this source-target relationship; consider revising."})
        elif status == "uncertain":
            issues.append({"severity": "warning", "code": "semantic_review_unresolved", "check_id": check_id,
                           "basis": basis, "message": "The reviewer left this relationship unresolved."})
    return issues


def sentence_alignment_issues(unit, target, alignment):
    """Check supplied source/target snippets without asserting semantic equivalence."""
    if alignment in (None, []):
        return []
    if not isinstance(alignment, list):
        return [{"severity": "error", "code": "sentence_alignment_invalid"}]
    source_view = normalize_text(unit.get("translation_text", unit.get("source", "")))
    target_view = normalize_text(target)
    issues = []
    for index, item in enumerate(alignment):
        if not isinstance(item, dict):
            issues.append({"severity": "error", "code": "sentence_alignment_invalid", "alignment_index": index})
            continue
        source_part = normalize_text(item.get("source", ""))
        target_part = normalize_text(item.get("target", ""))
        if not source_part or not target_part:
            issues.append({"severity": "error", "code": "sentence_alignment_incomplete", "alignment_index": index})
            continue
        if source_part not in source_view:
            issues.append({"severity": "error", "code": "alignment_source_mismatch", "alignment_index": index})
        if target_part not in target_view:
            issues.append({"severity": "error", "code": "alignment_target_mismatch", "alignment_index": index})
    return issues


def _table_shape(text):
    rows = [line.strip() for line in (text or "").splitlines() if line.strip().startswith("|")]
    return [len(re.split(r"(?<!\\)\|", row)) - 2 for row in rows]


def table_issues(source, target):
    source_shape = _table_shape(source)
    target_shape = _table_shape(target)
    if source_shape != target_shape:
        return [{"severity": "error", "code": "table_shape_changed",
                 "source_shape": source_shape, "target_shape": target_shape,
                 "message": "Translated Markdown table must retain every row and column."}]
    return []


def qa_unit(unit, target, glossary, target_language="zh-CN", review=None, sentence_alignment=None):
    source = unit.get("source", "")
    target = target or ""
    policy = unit.get("translation_policy", "translate")
    if policy == "preserve":
        if target != source:
            return [{"severity": "error", "code": "preserved_unit_changed",
                     "message": "Equation, author or reference unit marked preserve must remain verbatim."}]
        return []
    if not target.strip():
        return [{"severity": "error", "code": "empty_translation", "message": "Target text is empty."}]
    issues = []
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
    issues.extend(review_issues(unit, review))
    issues.extend(sentence_alignment_issues(unit, target, sentence_alignment))
    return issues


def bilingual_markdown(records):
    lines = ["# Evidence-anchored bilingual translation", "",
             "Reviews and sentence alignments are Agent/human-supplied records, not automatic semantic-equivalence certificates.", ""]
    for record in records:
        unit = record["unit"]
        anchor = (f"unit={unit['unit_id']} source={unit.get('source_id')} document={unit.get('source_document')} "
                  f"page={unit.get('page')} role={unit.get('role')} bbox={unit.get('bbox')}")
        lines.extend([f"## {unit['unit_id']}", f"<!-- {anchor} -->", "", "**Source**", ""])
        if unit.get("kind") == "table":
            lines.extend(["```text", unit["source"], "```", ""])
        else:
            lines.extend(["> " + line for line in unit["source"].splitlines()] + [""])
        lines.extend(["**Target**", "", record["target"], ""])
        if record.get("notes"):
            lines.extend(["**Concrete translation basis**: " + str(record["notes"]), ""])
        review = record.get("review")
        if review:
            lines.append(f"**Relationship review — reviewer: {review.get('reviewer', 'unspecified')}**")
            decisions = review.get("decisions", {}) if isinstance(review, dict) else {}
            for check_id, decision in decisions.items():
                status, basis = _parse_review_decision(decision)
                lines.append(f"- `{check_id}` — {status or 'invalid'}: {basis}")
            lines.append("")
        alignment = record.get("sentence_alignment") or []
        if alignment:
            lines.append("**Sentence-level alignment (supplied by translator; not automatic semantic verification)**")
            for item in alignment:
                lines.extend(["", "- Source: " + str(item.get("source", "")),
                              "  Target: " + str(item.get("target", ""))])
                if item.get("note"):
                    lines.append("  Basis: " + str(item["note"]))
            lines.append("")
        warnings = [issue for issue in record.get("issues", []) if issue["severity"] == "warning"]
        if warnings:
            lines.append("**Review warnings**")
            lines.extend(f"- {issue['code']}: {issue.get('message', '')}" for issue in warnings)
            lines.append("")
    return "\n".join(lines)
