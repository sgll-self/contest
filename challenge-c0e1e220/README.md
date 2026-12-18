# sci-statistical-analysis-interpreter (统计分析与结果解读)

Assumption-checked statistical analysis Skill for Bohrium Playground (`challenge-c0e1e220`).

## CLI Usage

```bash
python /skills/weekly-skill/scripts/workflow.py prepare --input /input --work /app/work --out /app/output
python /skills/weekly-skill/scripts/workflow.py analyze --input /input --work /app/work --out /app/output
python /skills/weekly-skill/scripts/workflow.py validate --input /input --out /app/output
```

Optional flags on `analyze`: `--group-col <name>`, `--value-col <name>`, `--source <path>`.

## Dependencies

- Python 3.10+ standard library (`math`, `sqlite3`, `csv`, `json`). Uses `scipy` if installed; includes verified pure-Python special-function fallbacks (`betainc`, `gammaincc`).

## Local Verification

```bash
python src/reproduce.py
python verify_gain.py
```

Files under `examples/` are explicitly synthetic (`synthetic_demo: true`).
