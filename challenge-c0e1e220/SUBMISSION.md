# 统计分析与结果解读 · 提交说明

## 好任务

科研数据分析常把缺失值当 0 计算、在未做正态性与方差齐性检验时盲用参数 t/ANOVA、忽略多重比较校正、只报 p 值而不给效应量与 95% 置信区间，甚至把相关误写成因果。

## 好作品

本作品以 `/skills/weekly-skill/SKILL.md` 为入口，提供 `scripts/workflow.py` 与 `scripts/stats_core.py`：
1. **数据口径与只读 SQLite 支持**：自动排除空白/`NA`/`-999`/`ND` 等缺失项（绝不折算为 0），支持 CSV/TSV/JSON/SQLite。
2. **前提检验驱动选型**：先做 Shapiro/JB 正态性与中位数 Levene 方差齐性检验，自动在 Welch t / ANOVA 与 Mann-Whitney U / Kruskal-Wallis 之间选择主检验，并同步输出敏感性对照。
3. **效应量、区间与多重校正**：提供 Hedges' g、Cohen's d、Cliff's delta、$\eta^2$、$\epsilon^2$、Pearson 相关的 Fisher 95% CI、Spearman 相关及其 p 值，以及 Holm-Bonferroni 与 BH-FDR 校正 p 值。四分位数统一采用线性插值的 type 7 口径；秩检验为主时，Welch 均值差区间明确标为敏感性估计。
4. **纯标准库数学兜底与一致校验**：即使缺少 `scipy`，内建 `betainc`/`gammaincc` 也能计算 t/F/$\chi^2$ p 值，并校验报告中的描述统计均值与 `stats_results.json` 同源。

## 好效果

在本地三组非正态含缺失合成数据与 SQLite 夹具（`src/reproduce.py`、`verify_gain.py`）中：
- 与“将 `-999/NA` 当 0 且不做前提检验”的错误基线相比，避免了均值拉偏与假阳性推断；
- `validate` 验证报告中的描述统计均值与 JSON 一致；
- 空表、零方差与缺失输入负面对照均安全处理，重复运行完全确定。
（注：以上为本地合成夹具验证结果，不代表平台正式评测分数。）
