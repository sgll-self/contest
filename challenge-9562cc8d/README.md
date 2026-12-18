# sci-research-data-viz (科研数据可视化)

Publication-grade scientific data visualization Skill for Bohrium Playground (`challenge-9562cc8d`).

## CLI Usage

```bash
python /skills/weekly-skill/scripts/workflow.py prepare --input /input --work /app/work --out /app/output
python /skills/weekly-skill/scripts/workflow.py plot --input /input --work /app/work --out /app/output
python /skills/weekly-skill/scripts/workflow.py validate --input /input --out /app/output
```

Optional flags on `plot`: `--group-col`, `--x-col`, `--y-col`, `--chart-type`, `--source`.

## Dependencies

- Python 3.10+, `numpy`, `matplotlib`.

## Local Verification

```bash
python src/reproduce.py
python verify_gain.py
```

`examples/` contains explicitly synthetic fixtures (`synthetic_demo: true`).
