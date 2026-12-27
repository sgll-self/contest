# sci-multistep-data-pipeline (科研多步骤数据分析 Skill)

End-to-end orchestrated data analysis Skill for Bohrium Playground (`agent-6aefb2fd`).

## CLI Usage

```bash
python /skills/weekly-skill/scripts/workflow.py prepare --input /input --work /app/work --out /app/output
python /skills/weekly-skill/scripts/workflow.py run --input /input --work /app/work --out /app/output
python /skills/weekly-skill/scripts/workflow.py validate --input /input --out /app/output
```

Optional `--group-col`, `--value-col`, `--source`. The statistical stage supports Welch/ANOVA/rank-test selection, statistic/df reporting, effect sizes/CIs, exact or tie-corrected Mann–Whitney tests, and separately declared Holm/BH families for post-hoc pairs, multiple outcomes and pairwise correlations. Automated comparisons are for independent groups; paired/repeated designs must not be silently treated as independent. All numeric variables remain available, with target-focused simple associations when an ungrouped continuous target is explicit.

## Dependencies

- Python 3.10+, `numpy`, `matplotlib` (`scipy` optional).

## Local Verification

```bash
python src/reproduce.py
python verify_gain.py
```

`examples/` contains synthetic fixtures only (`synthetic_demo: true`).
