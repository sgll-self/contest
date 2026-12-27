# Multistep Scientific Analysis Report — synthetic-multistep-demo-001

All numbers below are programmatically backfilled from verified step artifacts.

## Step Execution Ledger

| Step | Status | Summary |
|---|---|---|
| 1_ingest | ok | raw_trials.csv: 17 rows, 4 cols |
| 2_clean | ok | 17->16 rows, dedup=1, unresolved={} |
| 3_stats | ok | 1 vars, 1 comparisons |
| 4_visualize | ok | box_jitter (15 obs), limitations=[] |

## 1. Ingestion & Cleaning Summary

- Rows ingested: **17** | Duplicates removed: **1** | Rows retained: **16**
- Row and every-field missing reconciliation: **True** (row arithmetic=True; field reconciliation=True)
- Unresolved QC issues: `{}`

## 2. Statistical Results (Cleaned Data Only)

| Variable | n | Mean | SD | Median | IQR |
|---|---:|---:|---:|---:|---:|
| conversion_pct | 15 | 72.573333 | 8.807989 | 72.4 | 15.35 |

- Group comparison on `conversion_pct`: `one_way_anova` statistic=502.295821, df=[2, 12], raw p=2.70525538107e-12, Holm=2.70525538107e-12, BH=2.70525538107e-12, effect/CI=`{"eta_squared": 0.9882, "omega_squared": 0.9853}`

## 3. Visualization Audit

- Chart type: `box_jitter` | Plotted observations: **15**
- Palette: Okabe-Ito + redundant marker/linestyle | Error bar rule: Box=IQR with median line; black diamond/whisker=mean ± Student-t 95% CI (n-1 df; CI undefined for n=1); points=individual observations
- Mapping/export checks: `{"group_point_counts": true, "student_t_ci_metadata": true}` / `{"png_300_dpi": true, "svg_vector_content": true, "pdf_header": true}`
- Visualization limitations: none recorded by mechanical checks
