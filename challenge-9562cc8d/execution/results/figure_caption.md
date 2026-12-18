# Figure Caption & Design Rationale — synthetic-viz-demo-001

- **Source Data**: `viz_groups.csv` (N=17 plotted observations; missing/sentinel values excluded).
- **Selected Chart**: `box_jitter` — Grouped comparison (`treatment` vs `yield_mg`); boxplot + individual jittered points + mean/95% CI exposes spread and sample size.
- **Encoding & Accessibility**: Okabe-Ito + redundant marker/linestyle.
- **Error Bars / Summary**: Box=IQR with median line; black diamond/whisker=mean ± 95% CI (normal approx); points=individual observations.

## Rejected Chart Alternatives

- `pie_chart`: Angle/area decoding is inaccurate and unsuited for distribution comparison.
- `dynamite_bar`: Bar-only plots hide sample distribution, skew, and outliers.

## Data-to-Visual Verification

```json
{
  "Control": {
    "n": 6,
    "median": 43.3,
    "mean": 43.4,
    "ci95_half": 1.1305,
    "min": 41.7,
    "max": 45.2
  },
  "Catalyst_A": {
    "n": 5,
    "median": 60.1,
    "mean": 60.62,
    "ci95_half": 2.0958,
    "min": 58.3,
    "max": 64.5
  },
  "Catalyst_B": {
    "n": 6,
    "median": 52.0,
    "mean": 51.9167,
    "ci95_half": 0.7598,
    "min": 50.5,
    "max": 53.0
  }
}
```
