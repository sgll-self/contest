---
name: sci-statistical-analysis-interpreter
description: >-
  Assumption-checked scientific statistical analysis and interpretation for
  CSV/TSV/JSON/SQLite datasets. Performs descriptive statistics, normality and
  homogeneity-of-variance diagnostics, independent-group Welch/ANOVA or rank tests,
  design-appropriate effect sizes (Hedges g, Cliff delta, eta/omega squared,
  or Kruskal–Wallis epsilon squared matched to the selected test), 95% CIs,
  Holm/BH-FDR multiple-testing corrections, and parity-checked executable reports.
---

# Statistical Analysis & Result Interpretation

Official entry root: **`/skills/weekly-skill/SKILL.md`**. Python 3 standard library is sufficient; `scipy.stats` is used for Shapiro/Levene and distribution functions when installed, with tested mathematical fallbacks otherwise.

## 1. Scope and statistical guardrails

- Read the data dictionary, `/input/case.json`, `/input/task.md`, units, study design and requested outcome before computing. Never infer a causal or paired design from column names. The automated group comparisons are for **independent groups**. If observations are paired/repeated, a treatment has a time-varying structure, or the unit of analysis is unclear, state that the automated independent-group test is not applicable and request the pairing/design field rather than silently using it.
- Never coerce missing or sentinel values (`-999`, `NA`, `ND`, blanks) to `0`. Exclude them per analysis and report exact `n`, missing counts and pairwise-complete correlation `n`. Repeated measurements are not automatic duplicates.
- For two independent groups, report Welch's mean-difference estimate when approximately normal sampling is supported; otherwise use Mann–Whitney with Hodges–Lehmann shift and Cliff's delta. Mann–Whitney tests stochastic ordering/rank distributions, not universally equal medians. For three or more groups, use ordinary one-way ANOVA under estimated normality and homogeneous variances, **Welch ANOVA under heteroscedasticity**, and Kruskal–Wallis when the mean-based model is unsupported. Report diagnostics without claiming that a non-significant assumption test proves the assumption. Match the primary effect to the selected test: ordinary ANOVA reports $\eta^2$ and $\omega^2$; Welch retains ordinary $\eta^2$ only as a labelled sensitivity description; Kruskal–Wallis reports rank-based $\epsilon^2$, never raw-value ANOVA $\eta^2$ as if it were the same estimand.
- Report the primary statistic, degrees of freedom where defined, raw p-value, effect size and 95% interval. Small p-values retain 12 significant digits rather than being rounded to a literal zero. Non-rejection is not proof of equivalence; observational association is not causation.
- Correct post-hoc pairs within each outcome using both Holm and BH-FDR; correct primary tests across multiple outcomes and all pairwise correlations as separately declared families. State the family size. Do not select whichever method gives the smallest p-value.
- Preserve `case_id` and every `output_contract` field in `/app/output/result.json`, including honest `status`, `sources`, `uncertainty` and `change_log`. Budget: 64 model requests, 900 seconds and 16,384 tokens per response.

## 2. Execution workflow

### Step 1 — Prepare and save a partial checkpoint

Read `/input/case.json` and `/input/task.md`, inspect the actual data dictionary and fields, then initialize the result:

```bash
python /skills/weekly-skill/scripts/workflow.py prepare --input /input --work /app/work --out /app/output
```

### Step 2 — Run the analysis

```bash
python /skills/weekly-skill/scripts/workflow.py analyze --input /input --work /app/work --out /app/output
```

Use explicit overrides when the task/data dictionary specifies them:

```bash
python /skills/weekly-skill/scripts/workflow.py analyze --input /input --work /app/work --out /app/output --source data.csv --group-col treatment --value-col yield_mg
```

`--group-col` identifies independent groups. `--value-col` restricts group comparisons to that outcome. Without a grouping column, an explicit continuous `--value-col` defines the target for simple associations with every other numeric variable; slopes remain unadjusted OLS associations, not multivariable causal effects. Without an explicit target, all numeric variables are retained for descriptive statistics and all pairwise associations are analyzed; the engine does not silently truncate to the first six columns. Do not run every exploratory analysis when the task specifies a single confirmatory hypothesis.

Outputs under `/app/output`:

- `stats_results.json`: source metadata, missing counts, descriptives, diagnostics, primary and sensitivity tests, effect sizes/CIs, declared multiplicity families and correlations.
- `statistical_report.md`: narrative and tables generated from the same result object, including test statistic/df, estimand, intervals, adjusted p-values and interpretation limits.
- `reproduce_analysis.py`: executable replay with the resolved source/group/target arguments; run with `--input /input --work /app/work --out /app/output`. `SKILL_ROOT` may point to the installed Skill outside the official path.
- `analysis_manifest.json`: source and result SHA256, row count, resolved arguments, Python and SciPy versions.
- `result.json`: original case/contract fields plus actual artifacts, sources, uncertainty and changes.

### Step 3 — Verify report parity and replay

```bash
python /skills/weekly-skill/scripts/workflow.py validate --input /input --work /app/work --out /app/output
python /app/output/reproduce_analysis.py --input /input --work /app/work/replay --out /app/work/replayed
```

`validate` checks means, primary and adjusted p-values, Welch-result consistency, the result hash and executable replay presence. Compare the replayed `stats_results.json` hash with `analysis_manifest.json`; investigate any difference rather than replacing the original result. Inspect residual/linearity and practical significance for scientific interpretation; these checks do not establish causation or clinical/engineering importance.

## 3. Numerical definitions and failure handling

- Quartiles use Hyndman–Fan type 7. Hedges g includes a small-sample correction and an approximate normal 95% CI. Hodges–Lehmann is the median pairwise $x-y$ shift; its deterministic percentile-bootstrap CI uses 1000 resamples for small pair sets and records its seed. This bootstrap interval is not an exact Mann–Whitney inversion interval.
- Mann–Whitney uses an exact two-sided enumeration for untied samples with at most 16 total observations; otherwise it uses a tie-corrected normal approximation with 0.5 continuity correction. The reported statistic is $U_1$, with direction consistent with $x-y$ and Cliff's delta; $U_2$ and $\min(U_1,U_2)$ are also retained.
- Empty input, sample size below two per group, undefined zero-variance diagnostics and unreadable/missing tables are explicit. Do not divide by zero, convert undefined tests to significant results, or hide dropped groups. Zero-variance Levene tests are marked undefined.
- Repeated runs with the same input and environment must produce identical statistics/report hashes. Runtime checkpoints: save a partial result by 120 seconds, a complete analysis by 300 seconds, replay and numerical checks by 600 seconds, and final contract validation by 840 seconds.
