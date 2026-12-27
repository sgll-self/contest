# Multistep Scientific Analysis Report — synthetic-multistep-demo-001

All numbers below are programmatically backfilled from verified step artifacts.

## Step Execution Ledger

| Step | Status | Summary |
|---|---|---|
| 1_ingest | ok | raw_trials.csv: 17 rows, 4 cols |
| 2_clean | ok | 17->16 rows, dedup=1 |
| 3_stats | ok | 1 vars, 1 comparisons |
| 4_visualize | ok | box_jitter (15 obs) |

## 1. Ingestion & Cleaning Summary

- Rows ingested: **17** | Duplicates removed: **1** | Rows retained: **16**
- Consistency check (`rows_in - dedup == rows_out`): **True**

## 2. Statistical Results (Cleaned Data Only)

| Variable | n | Mean | SD | Median | IQR |
|---|---:|---:|---:|---:|---:|
| conversion_pct | 15 | 72.573333 | 8.807989 | 72.4 | 15.35 |

- Group comparison on `conversion_pct`: `one_way_anova` p = **2.70525538107e-12**, effect = `{"eta_squared": 0.9882, "epsilon_squared": 0.8646}`

## 3. Visualization Audit

- Chart type: `box_jitter` | Plotted observations: **15**
- Palette: Okabe-Ito + redundant marker/linestyle | Error bar rule: Box=IQR with median line; black diamond/whisker=mean ± 95% CI (normal approx); points=individual observations
