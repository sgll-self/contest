---
name: sci-literature-translation
description: "Evidence-anchored scientific literature translation for requests such as '翻译这篇论文/PDF', '文献翻译', 'translate this paper with terminology control', '长文分段续译', and '双语对照'. Enforces source-unit coverage, a reviewed glossary, citations/numbers/formulas/units, table shape and page/bbox provenance. Use for scientific PDF/TXT/MD translation; do not trigger for extraction-only PDF parsing, general conversation, or requests to summarize instead of translate."
---

# sci-literature-translation — 科研文献翻译与可核验双语对照

将真实论文或指定段落译为**逐段对齐、术语受控、证据可回锚**的双语结果。Agent 负责语言翻译；脚本负责材料读取、分段、状态保存与机械核验，不调用未声明的机器翻译服务，也不把 QA 通过率当作语义质量分。

## 1. 适用边界

适用于有文字层的科研 PDF，以及 UTF-8 TXT/MD 材料。默认目标语言为 `zh-CN`，但必须先读取 `task.md`；若任务指定其他语言或明确段落区间，以任务为准。纯 PDF 提取而非翻译不是本 Skill 的触发场景。

原始 `source`、源哈希、页码和 bbox 永不改写。`translation_text` 仅是供翻译使用的视图：展开 Unicode 连字、合并英文行末断词并折叠换行；不得用它替换证据原文。

## 2. 官方案例固定工作流

脚本路径均相对于本 `SKILL.md` 所在目录，不依赖当前工作目录。

### 第一步：读取任务并准备真实材料

```bash
python "$SKILL_DIR/scripts/translation_case.py" prepare \
  --case /input/case.json --task /input/task.md --out /app/output --work /app/work
```

该命令尽早写出 `/app/output/result.json`，再解析实际材料，不根据文件名猜论文内容。默认覆盖全部可读单元；任务限定范围时使用 `--pages 1-3,5`、`--sections Abstract Conclusion` 或 `--unit-ids ...`。跨页续段会自动纳入完整链路。仅当任务明确要求翻译参考文献时使用 `--include-references`。

准备后读取：

- `/app/output/result.json`：契约形状的诚实部分结果；
- `/app/output/source_units.md`：带定位的可读源文；
- `/app/work/<case_id>/batches/batch_XXX.jsonl`：分批输入及上下文；
- `/app/work/<case_id>/scope.json`：实际翻译范围；
- `/app/work/<case_id>/glossary.json`：必须先维护的术语表。

`prepare` 拒绝覆盖已有 `units.jsonl`，防止中断恢复时清空续译成果。若确需更改范围，应使用新的 `--work` 目录并保留旧结果。

### 第二步：先锁定术语，再按批翻译

在 `glossary.json` 的 `terms[]` 中写入实际使用的 `source`、`target` 对。同一源术语不得配置冲突译名；有翻译单元却提交空术语表会被拒绝。术语应根据原文语境确定，无法确定时在 `notes` 和 `uncertainty` 中说明。

按 `batch_XXX` 顺序翻译 `translation_text`，利用 `context_before/context_after` 保持指代与段落衔接。每个需要翻译的单元必须在 `/app/work/<case_id>/translations/batch_XXX.jsonl` 中恰好出现一次：

```json
{"unit_id":"从批次复制","source_sha256":"从批次复制","target":"实际译文","notes":"必要的译法依据或不确定性"}
```

要求如下：

- 不得漏段、重段、合并 ID、摘要化代替翻译或自行扩大任务范围。
- 数字、SI 单位、公式、数值型引文、公式编号、URL 与 DOI 必须保留；图、表、公式引用可译为“图 1”等自然形式，但编号不得改变。
- 表格保持 Markdown 行数和列数；公式、作者及默认参考文献单元使用 `preserve` 策略时无需提交记录，系统自动原文保留。
- 准确表达否定、仅/至少/至多、条件、因果与让步；多义词和无法确认处不得含混跳过。
- 每批保存后再继续下一批。翻译记录中的源哈希用于拒绝过期或错位译文。

### 第三步：回答原任务并生成双语成品

根据 `task.md` 和 `output_contract` 填写 `result.json` 的全部字段；关键结论回到真实 `unit_id/source_id/page/bbox`。然后运行：

```bash
python "$SKILL_DIR/scripts/translation_case.py" finalize \
  --case /input/case.json --out /app/output --work /app/work
```

若存在错误，修复对应译文、术语表或结果字段后重复 `finalize`；该命令不会清空翻译工作。最后运行：

```bash
python "$SKILL_DIR/scripts/translation_case.py" validate \
  --case /input/case.json --out /app/output --work /app/work
```

## 3. 输出与证据

- `bilingual.md`：逐单元原文、译文、译者说明、复核警告及页码/bbox 锚点。
- `bilingual.json`：同一内容的结构化版本，保留原始来源和源哈希。
- `glossary.json`：实际执行的全篇术语口径。
- `translation_qa.json`：覆盖率、错误和警告清单。
- `result.json`：任务要求的字段、状态、来源、不确定性与变更记录。
- `validation.json`：契约字段、证据 ID 和页码校验。

## 4. 核验口径

**硬性错误**：漏译、未知或重复单元、缺失/过期源哈希、空译文、空术语表、冲突术语、适用术语未采用、受保护 token 丢失、表格形状改变、需中文译文却完全无汉字，以及直接复制可翻译原文。

**人工复核警告**：源文出现否定、限定、条件、因果或让步信号，而译文中未检测到相应标记。警告不等于翻译错误，也不能据此计算语义准确率；Agent 必须逐条回看原文后决定是否修改。

## 5. 异常处理

- 无文字层扫描页、模糊图片公式或图片表格：标为不可读/需 OCR 或人工处理，不编造译文。
- 材料缺失、损坏或加密失败：`result.json` 保持 `failed/partial` 并给出原因，不翻译 `task.md` 冒充论文。
- 语言混杂、参考文献无法解析：保留可见原文并列出限制。
- 原文残缺或任务范围不明：输出已完成部分及待确认单元，不自行补齐。

## 6. 依赖与复现

核心依赖为 `pymupdf>=1.24`、`pdfplumber>=0.11`；复现受控 PDF 还需 `reportlab>=4`。运行 `python src/reproduce.py` 重建受控正反测试和公开论文标题/摘要示例。`--skip-real` 仅运行受控测试并明确标记真实示例未执行。实测结果见 `execution/results/metrics.json`、`translation_checks.json`、`real_demo_checks.json` 和双语产物。
