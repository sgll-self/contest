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

- **Match chart type to data structure and analysis intent**: avoid pie charts for multi-category comparisons and avoid bar-only plots that hide distributions. Numeric `class`/`group` fields with few levels can be grouping variables, but must never become their own numeric outcome.
- **No fabricated values, groups or axes**: exclude missing/sentinel entries (`-999`, `NA`, `ND`) and annotate exact plotted `N` and per-group `n`. Missing/sentinel group labels are excluded and counted in `excluded_missing_group_rows`, never drawn as `NA` scientific groups; these exclusions produce `partial`. Time series accept actual numeric or ISO datetime values; invalid times are excluded and counted, never replaced by row indices. Mixed date/numeric time encodings require explicit normalization. Unsupported/incomplete chart specifications and duplicate headers or over-wide delimited rows fail rather than silently substituting another chart or discarding cells.
- **Explicit units, uncertainty and accessible encodings**: use Okabe-Ito colors plus distinct markers/linestyles. Group mean 95% CIs use Student $t$ with $n-1$ df (undefined for $n=1$), not a universal 1.96 multiplier. OLS is fitted only when $x$ varies; its slope 95% CI uses residual df and is labelled pooled/unadjusted. For scatter $N>200$, reduce marker size and opacity by $\sqrt{200/N}$ (bounded for legibility) and record the actual style; retain every valid pair. Zero-variance fits, excluded times/groups and omitted variables are limitations and produce `partial` status.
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
- `figure.png` (native 300-DPI pixels), `figure.svg` (editable text/vector), `figure.pdf` (embedded TrueType)
- `figure_caption.md` — standalone caption with rationale, rejected chart types, limitations and export metadata
- `chart_audit.json` — plotted counts, reconstructed statistics, group-count/matrix/fit checks, actual PNG DPI/pixel checks and limitations; `plotted_n > 0` alone is not consistency evidence
- `figure_manifest.json` & `plot_reproduce.py` — source/specification/artifact hashes, runtime versions and an executable replay
- `result.json` — updated with `case_id`, `output_contract`, `sources`, `uncertainty`, `change_log`

### Step 3 — Validate Outputs

```bash
python /skills/weekly-skill/scripts/workflow.py validate --input /input --work /app/work --out /app/output
python /app/output/plot_reproduce.py --input /input --work /app/work/replay --out /app/work/replayed
```

Independently inspect the rendered PNG/PDF, not only the audit JSON: check title/axis/legend boundaries, text contrast, overplotting and whether the selected encoding answers the task. Validation verifies both artifact hashes and the original source-data hash. Compare the replayed `audit` object with the original; explicit replay records the resolved chart type, so selection-rationale wording may differ while data and exports must remain equivalent. Heatmaps display up to 20 variables with any omission explicitly listed; cell annotations switch between black/white for contrast and do not use a dotted major grid.

Save a partial result by 120 seconds, first figure/audit by 300 seconds, replay and all exports by 600 seconds, and visual/final contract validation by 840 seconds. Mechanical consistency and a visually legible figure do not establish scientific causality or practical importance.
