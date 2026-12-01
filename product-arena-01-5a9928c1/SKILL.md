---
name: sci-literature-translation
description: "Evidence-anchored scientific literature translation with automatic terminology extraction, bilingual alignment, and quality metrics. Use for '翻译这篇论文/PDF', '文献翻译', 'translate this paper with terminology control'. Do not trigger for extraction-only PDF parsing, general conversation, or summarize-only requests."
---

# sci-literature-translation — 科研文献翻译与可核验双语对照

将真实论文译为**逐段对齐、术语受控、证据可回锚**的双语成品。Agent 负责语言翻译；脚本负责材料读取、自动术语抽取、分批、断点状态、机械核验和质量度量。

## 1. 适用边界

适用于有文字层的科研 PDF 及 UTF-8 TXT/MD。默认目标语言 `zh-CN`，但先读 `/input/task.md` 和 `case.json`；指定语言、页码、章节优先。纯 PDF 提取而非翻译不触发本 Skill。

## 2. 工作流（三步）

### 第一步：准备材料 + 自动抽取术语

```bash
python "/skills/weekly-skill/scripts/translation_case.py" prepare \
  --case /input/case.json --task /input/task.md --out /app/output --work /app/work
```

准备后读取 `/app/work/<case_id>/batches/batch_XXX.jsonl`，每个单元含 `unit_id/source_id/source/page/bbox/source_sha256`、上下文、保护 token、复核清单。

**自动术语抽取**（创新能力，基线 Agent 不具备）：

```bash
python "/skills/weekly-skill/scripts/term_extract.py" \
  --source /app/work/<case_id>/source_text.txt --out /app/work/<case_id>/glossary_suggestion.json
```

脚本从原文自动抽取候选术语（频率 + 词性模式 + 大小写启发式），生成带 `source/target/source_aliases/target_aliases/exceptions` 模板的术语表建议。Agent 审阅后填入 `target` 译名，删除非术语条目，写入 `/app/work/<case_id>/glossary.json`。

### 第二步：逐批翻译

按 `batch_XXX` 顺序翻译 `translation_text`，利用 `context_before/context_after` 判断指代与衔接。每个需译单元在 `/app/work/<case_id>/translations/batch_XXX.jsonl` 恰好出现一次：

```json
{
  "unit_id": "从批次复制",
  "source_sha256": "从批次复制",
  "target": "当前单元的完整实际译文",
  "notes": "关键译法依据（推荐填写，不阻断完成）",
  "review": null,
  "sentence_alignment": []
}
```

翻译要求：
- 不漏段、不重段、不摘要化；图表题注、表头、脚注按任务范围处理
- 数字、SI 单位、公式、数值型引文、公式编号、URL 与 DOI 保留
- 准确处理代词指代、否定范围、条件、因果/让步及比较方向
- 关键长句可选填 `sentence_alignment`（原文句片段 ↔ 译文句片段）

每批保存后运行 `status` 检查进度：

```bash
python "/skills/weekly-skill/scripts/translation_case.py" status \
  --case /input/case.json --out /app/output --work /app/work
```

### 第三步：生成成品

```bash
python "/skills/weekly-skill/scripts/translation_case.py" finalize \
  --case /input/case.json --out /app/output --work /app/work
python "/skills/weekly-skill/scripts/translation_case.py" validate \
  --case /input/case.json --out /app/output --work /app/work
```

`finalize` 生成 `bilingual.md`、`bilingual.json`、`glossary.json`、`translation_qa.json`（含质量度量）、`progress.json`，并填齐 `result.json`。

## 3. 输出产物

| 文件 | 内容 |
|------|------|
| `bilingual.md` | 逐段双语对照：原文、译文、译法依据、复核决定、警告 |
| `bilingual.json` | 结构化版本，保留原始来源和源哈希 |
| `glossary.json` | 实际执行的术语、别名和例外 |
| `translation_qa.json` | 覆盖率、复核覆盖率、错误/警告、质量度量 |
| `progress.json` | 每批完成/待译/修复状态 |
| `result.json` | 全部原契约字段、case_id/status/sources/uncertainty/change_log |
| `validation.json` | 契约字段、证据 ID、页码检查 |

## 4. 核验口径

**硬性错误**（阻断完成）：漏译、未知/重复单元、空译文、复制原文未翻译、保留单元被改写、表格变形、目标语言缺失。

**警告**（不阻断，推荐修复）：术语表为空、缺少译法依据、复核决定缺失、否定/话语线索未检测到标记、保护 token 缺失。

质量度量（信息性，不自动判定语义等价）：
- 覆盖率 = 已译单元 / 需译单元
- 复核覆盖率 = 已复核清单项 / 总清单项
- 保护 token 保留率 = 无缺失 token 的单元 / 已译单元
- 术语一致性 = 已应用术语 / 术语总数

## 5. 异常处理

- 无文字层扫描页、模糊图片公式：标为不可读/需 OCR，不编造译文
- 材料缺失/损坏/加密：保持 `failed/partial` 并给原因
- 语言混杂、参考文献无法解析：保留可见原文并列出限制
- 原文残缺或范围不明：输出已完成部分和待确认单元

## 6. 依赖

核心依赖 `pymupdf>=1.24`、`pdfplumber>=0.11`。运行 `python src/reproduce.py --real-pdf /path/to/cached.pdf` 重建回归和公开示例。
