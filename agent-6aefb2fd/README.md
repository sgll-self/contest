# sci-multistep-data-pipeline (科研多步骤数据分析 Skill)

End-to-end orchestrated data analysis Skill for Bohrium Playground (`agent-6aefb2fd`).

## CLI Usage

```bash
python /skills/weekly-skill/scripts/workflow.py prepare --input /input --work /app/work --out /app/output
python /skills/weekly-skill/scripts/workflow.py run --input /input --work /app/work --out /app/output
python /skills/weekly-skill/scripts/workflow.py validate --input /input --out /app/output
```

Optional `--group-col`, `--value-col`, `--source`.

## Dependencies

- Python 3.10+, `numpy`, `matplotlib` (`scipy` optional).

## Local Verification

```bash
python src/reproduce.py
python verify_gain.py
```

`examples/` contains synthetic fixtures only (`synthetic_demo: true`).
