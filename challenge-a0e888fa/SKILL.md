---
name: sci-data-cleaning-qc
description: >-
  Deterministic, reversible scientific data cleaning and quality auditing for
  published aggregate tables, CSV/TSV/JSON/SQLite datasets, data dictionaries,
  and cleaning workorders. Classifies missing/below-LOD/sentinel entries without
  fabricating imputations, normalizes units/dates/numbers reversibly, resolves
  primary-key near-duplicates, flags physical/statistical outliers, and produces
  count-verified data quality reports.
---

# Scientific Data Cleaning & Quality Audit

Official entry root: **`/skills/weekly-skill/SKILL.md`**. Uses Python 3 standard library only.

## 1. Scope & Hard Rules

Use this Skill for cleaning scientific aggregate tables or experimental spreadsheets according to a data dictionary, QC rules, and cleaning workorder.

- **Never fabricate or impute missing/invalid values** unless the explicit workorder commands it. Distinguish `missing_entry`, `invalid_sentinel` (e.g., `-999`), `below_lod` (`ND`, `<LOD`), and `true_zero` (`0`).
- **Never overwrite `/input`**. Write intermediate artifacts under `/app/work` and final outputs under `/app/output`.
- Preserve `case_id` and every field from `output_contract` in `/app/output/result.json`, with honest `status` (`success` / `partial` / `failed`), `sources`, `uncertainty`, and `change_log`.
- Budget: 64 model requests, 900 seconds, 16,384 tokens per response.

## 2. Shortest Execution Workflow

### Step 1 — Prepare & Save Honest Partial Checkpoint

Read `/input/case.json`, `/input/task.md`, and inspect discovered tables/dictionaries:

```bash
python /skills/weekly-skill/scripts/workflow.py prepare --input /input --work /app/work --out /app/output
```

If `/input` contains multiple files and you need to select specific file(s), pass `--source /input/<filename>`.

### Step 2 — Run Deterministic Cleaning & QC Audit

```bash
python /skills/weekly-skill/scripts/workflow.py clean --input /input --work /app/work --out /app/output
```

This generates under `/app/output`:
- `cleaned_data.csv` — cleaned table with `_source_row` provenance and `_qc_flags`
- `data_quality_report.json` & `data_quality_report.md` — field-level missing/sentinel/unit/outlier/duplicate counts verified against `cleaned_data.csv`
- `cleaning_changelog.json` & `cleaning_rules.json` — cell-level audit trail and applied rules
- `result.json` — updated with `case_id`, all `output_contract` fields, `sources`, `uncertainty`, and `change_log`

### Step 3 — Inspect, Refine Custom Contract Fields, and Validate

Read `/app/output/data_quality_report.md` and `/app/output/result.json`. If `/input/task.md` or `output_contract` specifies domain-specific interpretations or custom fields, inspect `cleaning_summary.json` in `/app/work` and update `/app/output/result.json` honestly. Then validate:

```bash
python /skills/weekly-skill/scripts/workflow.py validate --input /input --out /app/output
```

## 3. Failure & Edge-Case Handling

- Empty or unreadable table -> writes `status: "partial"` with explanation in `uncertainty`.
- Repeated measurements of one sample are retained unless the workorder declares a complete unique key. Exact duplicates may be removed; conflicting duplicate keys are retained and flagged by default. A conflicting row is dropped only when `duplicate_conflict_action` explicitly authorizes it.
- Unmapped unit pairs -> preserves original value, marks `unmapped_unit` flag, never guesses conversion factors.
