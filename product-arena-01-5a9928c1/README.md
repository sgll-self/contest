# sci-literature-translation

**Bohrium Playground · product-arena-01-5a9928c1 · 阅读03｜文献翻译**

面向科研 PDF/TXT/MD 的可核验翻译 Skill。Agent 完成语言转换，确定性程序负责真实材料解析、长文分批、术语锁定、双语段落对齐、数字/单位/公式/引文保护、表格结构检查、证据回锚与输出契约校验。

## 1. 需求与评分对应

本题评分策略为 `human_review_only`，不包含第一题的 LLM 裁判流程。平台用三个固定案例比较基础 Agent 与加载 Skill 后的实际结果，提交者不提供固定案例答案或白板。

| 评分点 | 本作品的对应实现 |
|-|-|
| 实际效果 40 | 逐单元完整翻译、双语对照、术语表、页码/bbox、公式/引文/数字/单位与表头题注保护 |
| 使用增益 25 | 稳定批次、上下文携带、断点保存、自动排版和集中 QA，减少分段整理与逐项复核成本 |
| 创新增益 15 | 可执行术语约束、跨页续段闭合、源哈希防错位、受保护 token 与语义线索复核 |
| 可靠体验 10 | 提前保存部分结果、拒绝覆盖续译状态、原子写入、缺料/扫描件/冲突术语显式失败 |
| 生态贡献 10 | 完整说明、公开示例、受控题集、变异负面对照、一键复现和公开 GitHub 目录 |

## 2. 文件结构

```text
SKILL.md                         触发条件、官方固定案例流程与翻译规则
scripts/translation_case.py      prepare / finalize / validate 安全链路
scripts/translation_qa.py        术语、覆盖、token、表格与语义线索检查
scripts/parse_pdf.py             PDF 阅读顺序与证据锚点前端
scripts/verify.py                PDF 内部覆盖与锚点诊断
scripts/controlled_tests.py      受控翻译、PDF 与变异测试
scripts/real_demo.py             公开 ResNet 标题/摘要演示
scripts/verify_gain.py           复现验收门
scripts/requirements.txt         最小依赖
src/reproduce.py                 一键复现入口
examples/                        明确标注的接口示例
execution/run.txt                实际复现日志
execution/results/               实际指标、QA、术语表与双语结果
characterization.json            能力包络、证据与失败模式
GITHUB_URL.txt                   公开作品链接
```

所有提交资源均为 UTF-8 文本。PDF、缓存和运行期临时文件留在 `execution/work/`，不进入 Skill 资源包。

## 3. 完整调用

```bash
python scripts/translation_case.py prepare \
  --case /input/case.json --task /input/task.md --out /app/output --work /app/work

# 1. 阅读 task.md、source_units.md 和批次文件
# 2. 维护 /app/work/<case_id>/glossary.json
# 3. 将实际译文写入 /app/work/<case_id>/translations/batch_XXX.jsonl
# 4. 按 output_contract 填写 /app/output/result.json

python scripts/translation_case.py finalize \
  --case /input/case.json --out /app/output --work /app/work
python scripts/translation_case.py validate \
  --case /input/case.json --out /app/output --work /app/work
```

翻译记录格式：

```json
{"unit_id":"d0:p1_b3","source_sha256":"从对应批次复制","target":"实际中文译文","notes":"术语依据或待确认项"}
```

范围可用 `--pages`、`--sections`、`--unit-ids` 限定；不指定时处理全部可读单元。默认保留公式、作者和参考文献原文，`--include-references` 仅在任务明确要求时使用。

## 4. 本次实际验证

复现命令：

```bash
python src/reproduce.py
# 已有审阅过的公开论文本地副本时：
python src/reproduce.py --real-pdf /path/to/1512.03385.pdf
# 不执行真实示例：python src/reproduce.py --skip-real
```

### A. 受控翻译与变异测试

- **13/13 项正向/稳健性检查通过**，包括完整双语链路、4/4 单元覆盖、契约与证据锚点、断词规范化、否定复核警告、续译状态防覆盖、缺料失败、PDF 表格/公式/跨页顺序与阅读锚点。
- **12/12 项负面对照全部被拒绝或标记**：错术语、空术语表、冲突术语、漏引文、改数字、漏段、重段、过期源哈希、复制原文、删表格行、改动保留公式、伪造证据锚点。
- 变异检测率 **1.0000** 仅表示这些已知机械错误的检出，不是通用翻译质量或 BLEU 分数。

受控示例见 `execution/results/controlled_bilingual.md`，完整报告见 `translation_checks.json`。

### B. 真实公开论文示例

来源为 arXiv:1512.03385，PDF SHA-256 为 `1e0651b6810ecba34a3dbc5b5b0209226f889004607c1f203540a48d64e5a93a`。仅处理第 1 页标题、“Abstract”标题和两段摘要，共 4 个单元；不声称为全文翻译。

实际结果：4/4 单元覆盖，所有页码/bbox 锚点存在，行末断词规范化生效，QA **0 错误、0 警告**，输出契约校验通过。见 `real_bilingual.md`、`real_glossary.json`、`real_translation_qa.json` 与 `real_demo_checks.json`。

该译文是 Agent 编写的公开展示示例，未经独立人工评分；QA 通过只证明受检机械约束满足。

### C. 性能与验收

最终完整复现耗时 **2.73 秒**，其中受控套件 **0.8976 秒**、真实示例 **1.8271 秒**；这些是本机脚本耗时，不包含平台 Agent 的模型推理时间。`metrics.json` 的三项验收均为 true，`verify_gain.py` 返回 `accepted=true`。

## 5. 适用范围与限制

- 已实测：英文到简体中文、4 单元受控 TXT、两页受控 PDF、4 单元真实论文标题/摘要、Markdown 表格结构、数字/SI 单位/数值引文/公式/URL/DOI 保护。
- 尚未量化：全文人工翻译质量、其他目标语言、无文字层扫描件 OCR、图片公式语义识别、复杂嵌套表格翻译。
- 否定与逻辑关系检查是召回导向的警告，不是正确性证明；最终仍需 Agent 或人工回读。
- 不把题面要求误扩展为参数提取或论文复图；本题交付物是可复用的翻译 Skill 及证据。

修改脚本后必须重新运行 `src/reproduce.py`，确认所有验收项通过，并检查实际双语产物。
