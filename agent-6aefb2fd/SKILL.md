---
name: sci-multistep-data-pipeline
description: >-
  Orchestrated multistep scientific data analysis pipeline: ingest (CSV/TSV/
  JSON/SQLite), reversible cleaning without silent imputation, assumption-checked
  statistics with effect sizes and FDR, Okabe-Ito publication charts, and
  programmatically backfilled reports with cross-step consistency verification.
---

# Multistep Scientific Data Analysis Skill

Official entry root: **`/skills/weekly-skill/SKILL.md`**. Uses Python 3 + NumPy + Matplotlib + Pillow; SciPy is optional.

## 1. Scope & Pipeline Guarantees

- **Single connected pipeline**: `ingest -> clean -> stats -> visualize -> backfill report`. Each step saves checkpoints under `/app/work/steps/`.
- **Design-matched independent-group statistics**: use Welch t/Mann–Whitney for two groups and ordinary ANOVA/Welch ANOVA/Kruskal–Wallis for multiple groups. Report statistic/df, effect sizes and 95% intervals. Ordinary ANOVA uses $\eta^2/\omega^2$, Welch labels ordinary $\eta^2$ as sensitivity-only, and Kruskal–Wallis uses rank $\epsilon^2$; never mix them as one estimand. Mann–Whitney/Kruskal–Wallis are not universal median tests. Do not treat paired/repeated observations as independent; request the design field.
- **Declared multiplicity families**: correct post-hoc pairs within outcomes, primary tests across outcomes and pairwise correlations separately using Holm and BH-FDR. Retain every numeric variable; an explicit ungrouped continuous target restricts associations to target–predictor pairs rather than silently truncating columns.
- **Zero drift between raw data, tables, charts, and report**: numbers in `analysis_report.md` are backfilled directly from step outputs and verified in `pipeline_audit.json`.
- **No silent imputation or zero coercion**: missing/sentinel values (`-999`, `NA`, `ND`) remain excluded and flagged. Reconcile every field as `pre-dedup classified nulls - removed with duplicate rows = retained classified nulls = observed cleaned-CSV nulls`; numeric key `0` remains valid. Unmapped units, invalid dates and retained key conflicts propagate to `partial`.
- **Publication charts with real axes**: Student-t mean/slope intervals, actual numeric/ISO time axes, no row-index substitution, explicit zero-variance OLS handling and native 300-DPI/export checks. Visualization limitations propagate to the connected result instead of being discarded.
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
- `pipeline_audit.json` — cross-step consistency, unresolved QC and figure/export verification
- `analysis_manifest.json`, `reproduce_pipeline.py` — source/argument/artifact hashes and executable full-pipeline replay
- `result.json` — contract-compliant metadata

### Step 3 — Validate End-to-End Consistency

```bash
python /skills/weekly-skill/scripts/workflow.py validate --input /input --work /app/work --out /app/output
python /app/output/reproduce_pipeline.py --input /input --work /app/work/replay --out /app/work/replayed
```

Validation independently rereads the cleaned CSV and checks row counts, every post-clean null count, statistics rows, native PNG DPI, PDF, report parity and source/artifact hashes. Compare replayed cleaned/statistical/report/audit artifacts with the originals and inspect the actual figure. Do not overwrite a verified result to conceal a mismatch.

Save an honest partial checkpoint by 120 seconds, the connected cleaned/statistical artifacts by 300 seconds, figures/report by 600 seconds, and final cross-step validation by 840 seconds. If the design or units are ambiguous, preserve the completed mechanical stages but state the inferential limitation rather than inventing a causal conclusion.
