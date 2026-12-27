# sci-research-data-viz (科研数据可视化)

Publication-grade scientific data visualization Skill for Bohrium Playground (`challenge-9562cc8d`).

## CLI Usage

```bash
python /skills/weekly-skill/scripts/workflow.py prepare --input /input --work /app/work --out /app/output
python /skills/weekly-skill/scripts/workflow.py plot --input /input --work /app/work --out /app/output
python /skills/weekly-skill/scripts/workflow.py validate --input /input --out /app/output
```

Optional flags on `plot`: `--group-col`, `--x-col`, `--y-col`, `--chart-type`, `--source`. Figures use Student-t mean/slope intervals, actual numeric/ISO time axes and explicit zero-variance fit handling. Missing/sentinel group labels are excluded and counted, not drawn as groups. Unsupported/incomplete chart specifications and structurally ambiguous delimited input fail without substituting another figure. Scatter plots with $N>200$ reduce marker size/opacity while retaining every pair and recording the style. `chart_audit.json` verifies data mappings and real export properties; `figure_manifest.json` binds source/specification/artifact hashes, and validation rechecks the source hash. `plot_reproduce.py` executes the resolved chart specification:

```bash
python /app/output/plot_reproduce.py --input /input --work /app/work/replay --out /app/work/replayed
```

Inspect the actual PNG/PDF for text contrast, boundaries and overplotting in addition to mechanical checks. Invalid time values, missing group labels, zero-variance OLS or omitted heatmap variables are disclosed and keep the result `partial`.

## Dependencies

- Python 3.10+, `numpy`, `matplotlib`, `Pillow`; `scipy` is optional for Student-t quantiles, with embedded reference-table fallbacks.

## Local Verification

```bash
python src/reproduce.py
python verify_gain.py
```

`examples/` contains explicitly synthetic fixtures (`synthetic_demo: true`).
