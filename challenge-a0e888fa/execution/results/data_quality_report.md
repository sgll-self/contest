# Data Quality and Cleaning Report — synthetic-cleaning-demo-001

- Source file: `dirty_samples.csv` (encoding: `utf-8-sig`, delimiter: `,`)
- Rows in: **7** | Duplicates removed: **1** | Rows out: **6**
- Consistency check (`rows_in - duplicates_removed == rows_out`): **True** (`7 - 1 == 6`)

## Field-Level Missing / Sentinel Classification (Not Imputed)

| Column | Breakdown | Post-clean Nulls |
|---|---|---:|
| sample_id | none | 0 |
| batch | none | 0 |
| sampled_at | none | 0 |
| conc | {"below_lod": 1, "invalid_sentinel": 1, "missing_entry": 1} | 3 |
| unit | none | 0 |

## Unit Conversions (1)

## Outlier Flags (1)

## Duplicate Groups (1)

All changes are recorded in `cleaning_changelog.json`; missing/LOD/invalid values are preserved as null with QC flags rather than silently imputed.
