# sci-statistical-analysis-interpreter (统计分析与结果解读)

Assumption-checked statistical analysis Skill for Bohrium Playground (`challenge-c0e1e220`).

## CLI Usage

```bash
python /skills/weekly-skill/scripts/workflow.py prepare --input /input --work /app/work --out /app/output
python /skills/weekly-skill/scripts/workflow.py analyze --input /input --work /app/work --out /app/output
python /skills/weekly-skill/scripts/workflow.py validate --input /input --out /app/output
```

Optional flags on `analyze`: `--group-col <name>`, `--value-col <name>`, `--source <path>`. Independent-group selection supports Welch t/Mann–Whitney and ordinary ANOVA/Welch ANOVA/Kruskal–Wallis. Reports include statistics/df, effect sizes and intervals, within-outcome post-hoc correction, across-outcome correction, and pairwise-correlation correction. Primary multi-group effects are test-specific: ANOVA $\eta^2/\omega^2$, Welch sensitivity-only ordinary $\eta^2$, and Kruskal–Wallis $\epsilon^2$. All numeric columns are retained; an explicit continuous target without a group column produces target-focused simple associations. Paired/repeated designs require design information and must not be treated as independent.

`reproduce_analysis.py` is executable, not only an invocation comment. `analysis_manifest.json` records source/result hashes, resolved parameters and runtime versions. Replay with:

```bash
python /app/output/reproduce_analysis.py --input /input --work /app/work/replay --out /app/work/replayed
```

## Dependencies

- Python 3.10+ standard library (`math`, `sqlite3`, `csv`, `json`). Uses `scipy` if installed; includes verified pure-Python special-function fallbacks (`betainc`, `gammaincc`).

## Local Verification

```bash
python src/reproduce.py
python verify_gain.py
```

Files under `examples/` are explicitly synthetic (`synthetic_demo: true`).
