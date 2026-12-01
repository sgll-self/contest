#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Automatic terminology extraction for scientific literature translation.

Extracts candidate domain terms from source text using frequency, POS-pattern
and capitalisation heuristics. The output is a *suggested* glossary that the
Agent reviews and confirms before translation — it is not a final answer.

This gives the Skill a capability the baseline Agent lacks: proactive
terminology discovery rather than reactive glossary enforcement.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter

SCHEMA = "sci-literature-translation/term-extract/v1"

# Common English stopwords and function words to exclude from term candidates.
_STOPWORDS = frozenset({
    "the", "a", "an", "is", "are", "was", "were", "be", "been", "being",
    "have", "has", "had", "do", "does", "did", "will", "would", "shall",
    "should", "may", "might", "must", "can", "could", "of", "in", "on", "at",
    "to", "for", "with", "by", "from", "as", "into", "through", "during",
    "before", "after", "above", "below", "between", "under", "over", "and",
    "but", "or", "nor", "not", "so", "yet", "both", "either", "neither",
    "each", "every", "all", "any", "few", "more", "most", "other", "some",
    "such", "no", "only", "own", "same", "than", "too", "very", "just",
    "also", "now", "then", "here", "there", "when", "where", "why", "how",
    "what", "which", "who", "whom", "this", "that", "these", "those",
    "i", "me", "my", "we", "us", "our", "you", "your", "he", "him", "his",
    "she", "her", "it", "its", "they", "them", "their", "what", "which",
    "who", "whom", "whose", "if", "because", "while", "although", "though",
    "since", "unless", "until", "whereas", "whether", "however", "therefore",
    "thus", "hence", "meanwhile", "moreover", "furthermore", "nevertheless",
    "nonetheless", "consequently", "accordingly", "otherwise",
})

# Common scientific/academic words that are NOT domain terms.
_GENERIC_WORDS = frozenset({
    "paper", "study", "result", "method", "approach", "technique", "model",
    "system", "data", "analysis", "experiment", "research", "work", "use",
    "using", "used", "based", "show", "shown", "shows", "shown", "found",
    "find", "found", "report", "reported", "describe", "described", "present",
    "presented", "propose", "proposed", "introduce", "introduced", "demonstrate",
    "demonstrated", "compare", "compared", "comparison", "evaluate", "evaluated",
    "performance", "significant", "significantly", "important", "importantly",
    "however", "therefore", "thus", "also", "addition", "additionally",
    "previous", "previous", "recent", "recently", "current", "currently",
    "well", "known", "new", "novel", "first", "second", "third", "high",
    "low", "large", "small", "good", "better", "best", "different", "several",
    "many", "much", "number", "case", "cases", "example", "examples",
    "figure", "table", "section", "equation", "ref", "cite", "citation",
    "reference", "references", "abstract", "introduction", "conclusion",
    "method", "result", "discussion", "related", "work", "state", "problem",
    "solution", "general", "specific", "particular", "main", "key", "core",
    "central", "basic", "fundamental", "essential", "critical", "crucial",
    "major", "minor", "overall", "total", "complete", "entire", "whole",
    "partial", "full", "true", "false", "real", "actual", "exact", "approx",
    "approximately", "roughly", "about", "around", "approximately",
})

# Patterns that suggest a term is a multi-word technical phrase.
_TERM_PATTERNS = [
    # Noun phrases: adjective + noun, noun + noun, etc.
    re.compile(r"\b(?:[A-Z][a-z]+(?:\s+[A-Z][a-z]+)*)\b"),
    re.compile(r"\b(?:[a-z]+(?:\s+[a-z]+){0,3})\b"),
    # Acronyms: 2-8 uppercase letters
    re.compile(r"\b[A-Z]{2,8}\b"),
    # Mixed acronym+word: ResNet, BERT, etc.
    re.compile(r"\b[A-Z][a-z]+[A-Z][a-z]+\b"),
]

# Minimum frequency thresholds for term candidates.
_MIN_FREQ_SHORT = 2   # for documents < 2000 words
_MIN_FREQ_MEDIUM = 2  # for documents 2000-10000 words
_MIN_FREQ_LONG = 3    # for documents > 10000 words


def _tokenize(text):
    """Split text into word tokens, preserving original positions."""
    tokens = []
    for match in re.finditer(r"[A-Za-z][A-Za-z\-]*[A-Za-z]|[A-Z]{2,8}", text):
        tokens.append((match.group(0), match.start(), match.end()))
    return tokens


def _is_term_candidate(token, freq, total_words):
    """Heuristic: is this token a plausible domain term?"""
    word = token.lower()
    if len(token) < 3:
        return False
    if word in _STOPWORDS or word in _GENERIC_WORDS:
        return False
    # All-lowercase common words are less likely to be terms
    if token.islower() and word in _GENERIC_WORDS:
        return False
    # Threshold based on document length
    if total_words < 2000:
        min_freq = _MIN_FREQ_SHORT
    elif total_words < 10000:
        min_freq = _MIN_FREQ_MEDIUM
    else:
        min_freq = _MIN_FREQ_LONG
    return freq >= min_freq


def _extract_phrases(tokens, freq_counter, total_words):
    """Extract multi-word phrases from frequent adjacent token pairs."""
    phrases = []
    for i in range(len(tokens) - 1):
        w1, _, _ = tokens[i]
        w2, _, _ = tokens[i + 1]
        phrase = f"{w1} {w2}"
        if phrase.lower() in _STOPWORDS or phrase.lower() in _GENERIC_WORDS:
            continue
        if len(phrase) < 8 or len(phrase) > 40:
            continue
        # Count phrase frequency
        phrase_freq = 0
        for j in range(len(tokens) - 1):
            if tokens[j][0] == w1 and tokens[j + 1][0] == w2:
                phrase_freq += 1
        if phrase_freq >= 2:
            phrases.append((phrase, phrase_freq))
    return phrases


def extract_terms(text, min_freq=None):
    """Extract candidate terms from source text.

    Returns a list of term candidates sorted by frequency, with heuristic
    category tags. The Agent should review and confirm these before
    translation — they are suggestions, not final answers.
    """
    tokens = _tokenize(text)
    total_words = len(tokens)
    if total_words == 0:
        return []

    # Single-token frequency
    freq = Counter(token[0] for token in tokens)

    # Multi-word phrase extraction
    phrases = _extract_phrases(tokens, freq, total_words)

    candidates = []

    # Single tokens
    for token, count in freq.most_common(200):
        if _is_term_candidate(token, count, total_words):
            is_acronym = bool(re.fullmatch(r"[A-Z]{2,8}", token))
            is_proper = bool(re.fullmatch(r"[A-Z][a-z]+(?:\s+[A-Z][a-z]+)*", token))
            category = "acronym" if is_acronym else ("proper_noun" if is_proper else "technical_term")
            candidates.append({
                "source": token,
                "frequency": count,
                "category": category,
                "confidence": "medium" if count >= 3 else "low",
            })

    # Phrases
    for phrase, count in sorted(phrases, key=lambda x: -x[1])[:50]:
        candidates.append({
            "source": phrase,
            "frequency": count,
            "category": "phrase",
            "confidence": "medium" if count >= 3 else "low",
        })

    # Deduplicate: remove single tokens that are substrings of phrases
    phrase_sources = {p.lower() for p, _ in phrases}
    candidates = [c for c in candidates
                  if c["source"].lower() not in phrase_sources or c["category"] == "acronym"]

    # Sort by frequency descending
    candidates.sort(key=lambda c: (-c["frequency"], c["source"]))

    return candidates[:80]


def build_glossary_suggestion(terms):
    """Convert extracted term candidates into a glossary template.

    The Agent reviews each suggested term, fills in the target translation,
    and removes any that are not domain-specific. The resulting glossary
    is then used for terminology consistency checking during translation.
    """
    glossary_terms = []
    for term in terms:
        glossary_terms.append({
            "source": term["source"],
            "target": "",
            "source_aliases": [],
            "target_aliases": [],
            "exceptions": [],
            "notes": f"Auto-extracted (freq={term['frequency']}, category={term['category']}). Agent must confirm target translation.",
        })
    return {
        "schema": "sci-literature-translation/glossary/v1",
        "source_language": "auto",
        "target_language": "zh-CN",
        "terms": glossary_terms,
        "instructions": (
            "Review each auto-extracted term. Fill in the target translation for "
            "domain-specific terms. Remove terms that are not domain-specific. "
            "Add source_aliases for common abbreviations. This glossary is used "
            "for terminology consistency checking during translation."
        ),
        "extraction_metadata": {
            "extracted_at": None,
            "n_candidates": len(terms),
            "n_after_review": len(glossary_terms),
        },
    }


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Extract candidate terminology from scientific text")
    parser.add_argument("--source", required=True,
                        help="Source text file (TXT/MD) or JSON with 'source' field")
    parser.add_argument("--out", default=None,
                        help="Output glossary JSON path")
    parser.add_argument("--min-freq", type=int, default=None,
                        help="Override minimum frequency threshold")
    args = parser.parse_args(argv)

    if os.path.isfile(args.source):
        with open(args.source, encoding="utf-8") as handle:
            data = json.load(handle) if args.source.endswith(".json") else {"source": handle.read()}
    else:
        print(json.dumps({"status": "failed", "error": f"source file not found: {args.source}"}))
        return 2

    text = data.get("source", "") if isinstance(data, dict) else str(data)
    if not text.strip():
        print(json.dumps({"status": "failed", "error": "source text is empty"}))
        return 2

    terms = extract_terms(text, min_freq=args.min_freq)
    glossary = build_glossary_suggestion(terms)

    output = {
        "schema": SCHEMA,
        "status": "ok",
        "n_candidates": len(terms),
        "terms": terms,
        "glossary_suggestion": glossary,
    }

    text_out = json.dumps(output, ensure_ascii=False, indent=1)
    if args.out:
        os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
        with open(args.out, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text_out)
    print(text_out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
