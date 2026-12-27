# Data Quality and Cleaning Report — synthetic-cleaning-demo-001

- Source file: `dirty_samples.csv` (encoding: `utf-8-sig`, delimiter: `,`)
- Rows in: **7** | Duplicates removed: **1** | Rows out: **6**
- Consistency check: **True**; row arithmetic: **True** (`7 - 1 == 6`); field-level missing reconciliation: **True**

## Field-Level Missing / Sentinel Classification (Not Imputed)

| Column | Pre-dedup classification | Removed with duplicates | Retained classification | Post-clean Nulls | Reconciled |
|---|---|---:|---|---:|---|
| sample_id | none | 0 | none | 0 | True |
| batch | none | 0 | none | 0 | True |
| sampled_at | none | 0 | none | 0 | True |
| conc | {"below_lod": 1, "invalid_sentinel": 1, "missing_entry": 1} | 0 | {"below_lod": 1, "invalid_sentinel": 1, "missing_entry": 1} | 3 | True |
| unit | none | 0 | none | 0 | True |

## Unit Conversions (1)

## Outlier Flags (1)

## Duplicate Groups (1)

## Unresolved QC Issues (0)

`{}`. Unmapped units, invalid dates and retained key conflicts require review and preclude an unqualified success status.

All changes are recorded in `cleaning_changelog.json`; missing/LOD/invalid values are preserved as null with QC flags rather than silently imputed.
