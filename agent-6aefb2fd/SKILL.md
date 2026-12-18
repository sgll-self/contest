---
name: sci-multistep-data-pipeline
description: >-
  Orchestrated multistep scientific data analysis pipeline: ingest (CSV/TSV/
  JSON/SQLite), reversible cleaning without silent imputation, assumption-checked
  statistics with effect sizes and FDR, Okabe-Ito publication charts, and
  programmatically backfilled reports with cross-step consistency verification.
---

# Multistep Scientific Data Analysis Skill

Official entry root: **`/skills/weekly-skill/SKILL.md`**. Uses Python 3 + NumPy + Matplotlib.

## 1. Scope & Pipeline Guarantees

- **Single connected pipeline**: `ingest -> clean -> stats -> visualize -> backfill report`. Each step saves checkpoints under `/app/work/steps/`.
- **Zero drift between raw data, tables, charts, and report**: numbers in `analysis_report.md` are backfilled directly from step outputs and verified in `pipeline_audit.json`.
- **No silent imputation or zero coercion**: missing/sentinel values (`-999`, `NA`, `ND`) remain excluded and flagged.
- Preserve `case_id` and all `output_contract` fields in `/app/output/result.json` (`status`, `sources`, `uncertainty`, `change_log`). Budget: 64 model requests, 900 s, 16,384 tokens/response.
- A statistics or visualization failure is checkpointed and reported; the pipeline still writes the cleaned table, available analysis artifacts, backfilled report, and `partial` cross-step audit instead of aborting the whole deliverable.

## 2. Shortest Execution Workflow

### Step 1 — Prepare & Save Honest Partial Checkpoint

Read `/input/case.json` and `/input/task.md`, then initialize `/app/output/result.json`:

```bash
python /skills/weekly-skill/scripts/workflow.py prepare --input /input --work /app/work --out /app/output
```

### Step 2 — Run Complete 5-Step Pipeline

```bash
python /skills/weekly-skill/scripts/workflow.py run --input /input --work /app/work --out /app/output
```

Optional overrides: `--group-col <col>`, `--value-col <col>`, `--source /input/<file>`.

Outputs under `/app/output`:
- `cleaned_data.csv`, `stats_results.json`, `figure.png`, `figure.svg`, `figure.pdf`
- `analysis_report.md` — numbers backfilled from step checkpoints
- `pipeline_audit.json` — cross-step consistency verification
- `result.json` — contract-compliant metadata

### Step 3 — Validate End-to-End Consistency

```bash
python /skills/weekly-skill/scripts/workflow.py validate --input /input --out /app/output
```
