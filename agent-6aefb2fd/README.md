# sci-multistep-data-pipeline (科研多步骤数据分析 Skill)

End-to-end orchestrated data analysis Skill for Bohrium Playground (`agent-6aefb2fd`).

## CLI Usage

```bash
python /skills/weekly-skill/scripts/workflow.py prepare --input /input --work /app/work --out /app/output
python /skills/weekly-skill/scripts/workflow.py run --input /input --work /app/work --out /app/output
python /skills/weekly-skill/scripts/workflow.py validate --input /input --work /app/work --out /app/output
python /app/output/reproduce_pipeline.py --input /input --work /app/work/replay --out /app/work/replayed
```

Optional `--group-col`, `--value-col`, `--source`. The statistical stage supports Welch/ANOVA/rank-test selection, statistic/df reporting, test-specific effect sizes/CIs, exact or tie-corrected Mann–Whitney tests, and separately declared Holm/BH families. Ordinary ANOVA reports $\eta^2/\omega^2$, Welch labels ordinary $\eta^2$ as sensitivity-only, and Kruskal–Wallis reports rank $\epsilon^2$. Automated comparisons are for independent groups; paired/repeated designs must not be silently treated as independent. All numeric variables remain available, with target-focused simple associations when an ungrouped continuous target is explicit.

Cleaning reconciles classified missing cells through deduplication for every field and propagates unresolved units/dates/key conflicts to `partial`. Figures use Student-t intervals, real numeric/ISO time axes and explicit export/mapping audits. `analysis_manifest.json` binds source/argument/artifact hashes; validation independently rereads the cleaned CSV and checks the complete chain. Replay must reproduce the cleaned table, statistics, report and audit before delivery.

## Dependencies

- Python 3.10+, `numpy`, `matplotlib`, `Pillow` (`scipy` optional).

## Local Verification

```bash
python src/reproduce.py
python verify_gain.py
```

`examples/` contains synthetic fixtures only (`synthetic_demo: true`).
