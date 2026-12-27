# Statistical Analysis and Interpretation Report — synthetic-stats-demo-001

- Source: `experiment_groups.csv` | Rows: **18** | Grouping column: `treatment`
- Missing/sentinel values are **excluded per analysis** (never coerced to 0).

## 1. Descriptive Statistics

| Variable | n | Missing | Mean | SD | Median | IQR | 95% CI (Mean) |
|---|---:|---:|---:|---:|---:|---:|---|
| yield_mg | 17 | 1 | 52.882353 | 11.223426 | 51.9 | 13.5 | [47.1118, 58.652906] |

## 2. Assumption Checks, Inferential Tests, and Effect Sizes

### Outcome: `yield_mg`
- Selected method: `kruskal_wallis` | statistic: **14.235294** | df: **2** | raw p-value: **0.000810671972273**
- Across-outcome multiplicity (1 outcomes): Holm p=0.000810671972273; BH-FDR p=0.000810671972273.
- Assumptions: normality p-values `{"Control": 0.651298106762, "Catalyst_A": 0.0014289486233, "Catalyst_B": 0.775052640232}`; median-centered Levene p=0.32499978658. These diagnostics do not prove an assumption is true.
- Estimand and interpretation: Kruskal-Wallis compares rank distributions; a significant result does not by itself establish a median shift unless distribution shapes are comparable.
- At alpha=0.05 the primary test rejects the null hypothesis; non-rejection is not proof of equivalence or absence of an effect.
- Effect sizes: `{"eta_squared": 0.6604, "epsilon_squared": 0.8739}`

| Pair | Mean Diff | Hedges g | Cliff delta | p_raw | p_holm | p_fdr_bh |
|---|---:|---:|---:|---:|---:|---:|
| Control vs Catalyst_A | -22.02 | -2.3163 | -1.0 | 0.004329004329 | 0.008658008658 | 0.004329004329 |
| Control vs Catalyst_B | -8.516667 | -6.5313 | -1.0 | 0.0021645021645 | 0.0064935064935 | 0.004329004329 |
| Catalyst_A vs Catalyst_B | 13.503333 | 1.4262 | 1.0 | 0.004329004329 | 0.008658008658 | 0.004329004329 |

## 4. Interpretation Limits

- Statistical significance does not imply practical importance; inspect effect sizes and 95% CI width.
- Observational correlations do not establish causality.
