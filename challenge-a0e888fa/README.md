# sci-data-cleaning-qc (科研数据清洗与处理)

Deterministic, reversible scientific table cleaning and quality reporting Skill for Bohrium Playground (`challenge-a0e888fa`).

## CLI Usage

```bash
python /skills/weekly-skill/scripts/workflow.py prepare --input /input --work /app/work --out /app/output
python /skills/weekly-skill/scripts/workflow.py clean --input /input --work /app/work --out /app/output
python /skills/weekly-skill/scripts/workflow.py validate --input /input --out /app/output
```

Optional `--source <path>` can be repeated to restrict input tables while retaining auxiliary dictionary/workorder JSON. Reports reconcile classified missing values through duplicate removal for every field and independently against the cleaned CSV. Actual rules, cell changes, source/output hashes and runtime versions are retained in `cleaning_rules.json`, `cleaning_changelog.json` and `cleaning_manifest.json`.

Replay the exact cleaning operation with:

```bash
python /app/output/reproduce_cleaning.py --input /input --work /app/work/replay --out /app/work/replayed
```

Unmapped units preserve both the original value and original row-level unit metadata, and produce `partial`; invalid dates, retained key conflicts, missing dictionaries or decoding replacements are likewise disclosed. Duplicate/empty CSV headers and rows wider than the header produce a contract-compliant `failed` result rather than silently discarding scientific cells. Short rows are explicitly reported when padded as missing.

## Dependencies

- Python 3.10+ standard library only (`csv`, `json`, `sqlite3`, `re`, `math`, `pathlib`).

## Local Verification

```bash
python src/reproduce.py
python verify_gain.py
```

Synthetic demonstration fixtures live under `examples/` and are explicitly labeled `synthetic_demo: true`. They are not formal test cases or real experimental measurements.
