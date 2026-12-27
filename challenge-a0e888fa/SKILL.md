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
- `data_quality_report.json` & `data_quality_report.md` — field-level missing/sentinel/unit/outlier/duplicate counts. Reconcile every field as `pre-dedup classified nulls - nulls removed with duplicate rows = retained classified nulls = actual post-clean CSV nulls`, in addition to row arithmetic.
- `cleaning_changelog.json` & `cleaning_rules.json` — cell-level before/after audit plus the actual dictionary, workorder, sentinel set and rule inventory, not just booleans saying that rules were used.
- `cleaning_manifest.json` & `reproduce_cleaning.py` — input/output hashes, runtime version, resolved source and an executable replay. `--source` selects the data file without excluding auxiliary dictionary/workorder JSON.
- `result.json` — updated with `case_id`, all `output_contract` fields, `sources`, `uncertainty`, and `change_log`

### Step 3 — Inspect, Refine Custom Contract Fields, and Validate

Read `/app/output/data_quality_report.md` and `/app/output/result.json`. If `/input/task.md` or `output_contract` specifies domain-specific interpretations or custom fields, inspect `cleaning_summary.json` in `/app/work` and update `/app/output/result.json` honestly. Then validate:

```bash
python /skills/weekly-skill/scripts/workflow.py validate --input /input --work /app/work --out /app/output
python /app/output/reproduce_cleaning.py --input /input --work /app/work/replay --out /app/work/replayed
```

Validation independently reads the cleaned CSV, checks row/null counts, field reconciliation and manifest hashes, and requires an executable replay. Compare the replayed cleaned-data hash with the manifest before downstream analysis. Save a partial result by 120 seconds, the cleaned table/rules by 300 seconds, replay and quality checks by 600 seconds, and final validation by 840 seconds.

## 3. Failure & Edge-Case Handling

- Empty or unreadable table -> writes `status: "partial"` with explanation in `uncertainty`.
- Repeated measurements of one sample are retained unless the workorder declares a complete unique key. Exact duplicates may be removed; conflicting duplicate keys are retained and flagged by default. A conflicting row is dropped only when `duplicate_conflict_action` explicitly authorizes it.
- Unmapped unit pairs -> preserve the original value **and row-level unit metadata**, mark `unmapped_unit`, never guess conversion factors, and keep `status: "partial"`. A failed conversion must never relabel the value with the target unit. Invalid dates likewise remain unchanged and flagged rather than being replaced by a guessed date.
- Reject duplicate/empty CSV headers and rows wider than the header instead of silently dropping cells. Short rows may be padded only as classified missing values and must be listed in metadata/uncertainty. Structural failures write a contract-compliant `failed` result and no fabricated cleaned table.
- A missing data dictionary, decode replacements or retained conflicting primary keys also preclude unqualified success. Statistical/physical outliers are flagged and retained for domain review; flagging alone is not evidence that a value is erroneous.
- Numeric zero is a valid key/value. Incomplete keys cannot establish duplicate identity. Do not treat `0` as an absent key through truth-value coercion.
