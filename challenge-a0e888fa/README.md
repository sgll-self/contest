# sci-data-cleaning-qc (科研数据清洗与处理)

Deterministic, reversible scientific table cleaning and quality reporting Skill for Bohrium Playground (`challenge-a0e888fa`).

## CLI Usage

```bash
python /skills/weekly-skill/scripts/workflow.py prepare --input /input --work /app/work --out /app/output
python /skills/weekly-skill/scripts/workflow.py clean --input /input --work /app/work --out /app/output
python /skills/weekly-skill/scripts/workflow.py validate --input /input --out /app/output
```

Optional `--source <path>` can be repeated to restrict input table discovery.

## Dependencies

- Python 3.10+ standard library only (`csv`, `json`, `sqlite3`, `re`, `math`, `pathlib`).

## Local Verification

```bash
python src/reproduce.py
python verify_gain.py
```

Synthetic demonstration fixtures live under `examples/` and are explicitly labeled `synthetic_demo: true`. They are not formal test cases or real experimental measurements.
