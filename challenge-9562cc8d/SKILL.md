---
name: sci-research-data-viz
description: >-
  Publication-grade scientific data visualization with automatic chart selection
  (distribution box+jitter, OLS scatter, ordered time series, zero-baselined
  bars, pairwise-complete correlation heatmaps), Okabe-Ito colorblind-safe and grayscale-redundant encodings, explicit
  axis units and error-bar definitions, SVG/300-DPI-PNG/PDF exports, and
  data-to-visual consistency audits.
---

# Research Data Visualization

Official entry root: **`/skills/weekly-skill/SKILL.md`**. Uses Python 3 + NumPy + Matplotlib.

## 1. Scope & Visualization Rules

- **Match chart type to data structure and analysis intent**: avoid pie charts for multi-category comparisons and avoid bar-only plots that hide distributions.
- **No fabricated values**: exclude missing/sentinel entries (`-999`, `NA`, `ND`) and annotate exact plotted `N` and per-group `n`.
- **Explicit units, error-bar definitions, and accessible encodings**: use Okabe-Ito colorblind-safe colors plus distinct markers/linestyles for grayscale print.
- **Keep `/app/output/result.json` faithful**: preserve `case_id`, all `output_contract` fields, honest `status`, `sources`, `uncertainty`, and `change_log`. Budget: 64 model requests, 900 s, 16,384 tokens/response.

## 2. Shortest Execution Workflow

### Step 1 — Prepare & Save Honest Partial Checkpoint

Read `/input/case.json` and `/input/task.md`, then initialize `/app/output/result.json`:

```bash
python /skills/weekly-skill/scripts/workflow.py prepare --input /input --work /app/work --out /app/output
```

### Step 2 — Generate Chart, Vector/Raster Exports & Audit

```bash
python /skills/weekly-skill/scripts/workflow.py plot --input /input --work /app/work --out /app/output
```

Optional overrides: `--group-col <col>`, `--x-col <col>`, `--y-col <col>`, `--chart-type box_jitter|scatter_regression|time_series|category_bar|correlation_heatmap`, `--source /input/<file>`.

Outputs under `/app/output`:
- `figure.png` (300 DPI), `figure.svg` (editable vector), `figure.pdf`
- `figure_caption.md` — standalone caption with rationale & rejected chart types
- `chart_audit.json` — plotted observation counts and data-to-visual verification
- `result.json` — updated with `case_id`, `output_contract`, `sources`, `uncertainty`, `change_log`

### Step 3 — Validate Outputs

```bash
python /skills/weekly-skill/scripts/workflow.py validate --input /input --out /app/output
```
