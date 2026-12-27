# Figure Caption & Design Rationale — synthetic-viz-demo-001

- **Source Data**: `viz_groups.csv` (N=17 plotted observations; missing/sentinel values excluded).
- **Selected Chart**: `box_jitter` — Grouped comparison (`treatment` vs `yield_mg`); boxplot + individual jittered points + mean/95% CI exposes spread and sample size.
- **Encoding & Accessibility**: Okabe-Ito + redundant marker/linestyle.
- **Error Bars / Summary**: Box=IQR with median line; black diamond/whisker=mean ± Student-t 95% CI (n-1 df; CI undefined for n=1); points=individual observations.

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
    "ci95_half": 1.4826,
    "ci95_df": 5,
    "ci95_method": "Student t quantile (SciPy)",
    "min": 41.7,
    "max": 45.2
  },
  "Catalyst_A": {
    "n": 5,
    "median": 60.1,
    "mean": 60.62,
    "ci95_half": 2.9688,
    "ci95_df": 4,
    "ci95_method": "Student t quantile (SciPy)",
    "min": 58.3,
    "max": 64.5
  },
  "Catalyst_B": {
    "n": 6,
    "median": 52.0,
    "mean": 51.9167,
    "ci95_half": 0.9965,
    "ci95_df": 5,
    "ci95_method": "Student t quantile (SciPy)",
    "min": 50.5,
    "max": 53.0
  }
}
```

- Consistency checks: `{"group_point_counts": true, "student_t_ci_metadata": true}`
- Export checks: `{"png_300_dpi": true, "svg_vector_content": true, "pdf_header": true}`
- Export metadata: `{"png": {"width_px": 2010, "height_px": 1290, "dpi": [299.9994, 299.9994]}}`
- Limitations: none recorded by these mechanical checks; scientific interpretation still requires review
