---
name: sci-statistical-analysis-interpreter
description: >-
  Assumption-checked scientific statistical analysis and interpretation for
  CSV/TSV/JSON/SQLite datasets. Performs descriptive statistics, normality and
  homogeneity-of-variance tests, automatic parametric vs non-parametric test
  selection, design-appropriate effect sizes (Hedges g, Cliff delta, eta squared),
  95% CIs, Holm/BH-FDR multiple-testing corrections, and parity-checked reports.
---

# Statistical Analysis & Result Interpretation

Official entry root: **`/skills/weekly-skill/SKILL.md`**. Uses Python 3 standard library (plus `scipy.stats` if installed).

## 1. Scope & Statistical Guardrails

- **Never coerce missing or sentinel values (`-999`, `NA`, `ND`, blanks) to `0`**. Exclude missing values per variable and report exact `n` and missing counts.
- **Test assumptions before choosing parametric vs non-parametric methods**: run normality and median-centered Levene homogeneity checks.
- **Always report effect sizes and 95% confidence intervals alongside p-values**, plus Holm-Bonferroni and Benjamini-Hochberg FDR adjustments for multi-group post-hoc comparisons.
- **Never claim causation from observational correlation**.
- Preserve `case_id` and every field of `output_contract` in `/app/output/result.json` (`status`, `sources`, `uncertainty`, `change_log`). Budget: 64 model requests, 900 s, 16,384 tokens/response.

## 2. Shortest Execution Workflow

### Step 1 — Prepare & Save Honest Partial Checkpoint

Read `/input/case.json` and `/input/task.md`, then initialize `/app/output/result.json`:

```bash
python /skills/weekly-skill/scripts/workflow.py prepare --input /input --work /app/work --out /app/output
```

### Step 2 — Run Statistical Analysis

```bash
python /skills/weekly-skill/scripts/workflow.py analyze --input /input --work /app/work --out /app/output
```

Optional overrides when auto-detection needs guidance: `--group-col <col>`, `--value-col <col>`, `--source /input/<file>`.

Outputs under `/app/output`:
- `stats_results.json` — descriptives, assumption tests, inferential test results, effect sizes, CIs, post-hoc adjusted p-values
- `statistical_report.md` — narrative & tables backfilled directly from `stats_results.json`
- `reproduce_analysis.py` — reproducible CLI invocation record
- `result.json` — updated with `case_id`, all `output_contract` fields, `sources`, `uncertainty`, `change_log`

### Step 3 — Verify Parity & Validate Contract

```bash
python /skills/weekly-skill/scripts/workflow.py validate --input /input --out /app/output
```

## 3. Edge Cases

- Zero rows / sample size `< 2` per group -> skips invalid tests honestly and marks `status: "partial"` with explanation in `uncertainty`.
- Zero variance -> reports `zero_variance` without dividing by zero.
