# Statistical Analysis and Interpretation Report — synthetic-stats-demo-001

- Source: `experiment_groups.csv` | Rows: **18** | Grouping column: `treatment`
- Missing/sentinel values are **excluded per analysis** (never coerced to 0).

## 1. Descriptive Statistics

| Variable | n | Missing | Mean | SD | Median | IQR | 95% CI (Mean) |
|---|---:|---:|---:|---:|---:|---:|---|
| yield_mg | 17 | 1 | 52.882353 | 11.223426 | 51.9 | 13.5 | [47.1118, 58.652906] |

## 2. Assumption Checks, Inferential Tests, and Effect Sizes

### Outcome: `yield_mg`
- Selected method: `kruskal_wallis` | p-value: **0.000811**
- Effect sizes: `{"eta_squared": 0.6604, "epsilon_squared": 0.8739}`

| Pair | Mean Diff | Hedges g | Cliff delta | p_raw | p_holm | p_fdr_bh |
|---|---:|---:|---:|---:|---:|---:|
| Control vs Catalyst_A | -22.02 | -2.3163 | -1.0 | 0.00617 | 0.01234 | 0.00617 |
| Control vs Catalyst_B | -8.516667 | -6.5313 | -1.0 | 0.003948 | 0.011844 | 0.00617 |
| Catalyst_A vs Catalyst_B | 13.503333 | 1.4262 | 1.0 | 0.00617 | 0.01234 | 0.00617 |

## 4. Interpretation Limits

- Statistical significance does not imply practical importance; inspect effect sizes and 95% CI width.
- Observational correlations do not establish causality.
