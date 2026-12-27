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

Unmapped units, invalid dates, retained key conflicts, missing dictionaries or decoding replacements produce an honest `partial` status rather than silent success.

## Dependencies

- Python 3.10+ standard library only (`csv`, `json`, `sqlite3`, `re`, `math`, `pathlib`).

## Local Verification

```bash
python src/reproduce.py
python verify_gain.py
```

Synthetic demonstration fixtures live under `examples/` and are explicitly labeled `synthetic_demo: true`. They are not formal test cases or real experimental measurements.
