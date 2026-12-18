---
name: paper-to-evidence-mapped-academic-ppt
description: >-
  Convert an actual research paper into an editable academic presentation with
  a claim-led narrative, exact page/figure evidence mapping, non-repetitive
  speaker notes, real template layouts, text-fit and image-aspect audits, and
  honest LibreOffice PDF/PNG rendering.
---

# Paper to Evidence-Mapped Academic PPT

Entry: `/skills/weekly-skill/SKILL.md`.

## Shortest complete workflow

1. Read `/input/case.json`, `/input/task.md`, resources, the actual paper and template. Run:

```bash
python /skills/weekly-skill/scripts/workflow.py prepare --input /input --work /app/work --out /app/output
```

This writes an honest partial result, page-bounded source text, extracted source images, template/layout inventory, and a **fallback extractive** `/app/work/slide_plan.json`. The fallback is a checkpoint, not a finished scientific narrative.
2. Revise `slide_plan.json` before building. Honor the exact audience, language, time and slide count. Give each page one claim-led title and its narrative role (`problem`, `method`, `result`, `limitation`, `conclusion`); condense rather than paste paragraphs. Every slide needs `evidence`: source filename, exact PDF page (and figure/table/section locator), plus a verbatim `quote` from that locator. Preserve numbers, units, signs, sample sizes and attribution. Use only extracted paper images or explicit page clips; never invent a curve, turn a schematic into experimental data, or omit a caption/condition. Notes must explain emphasis, limitations and transitions rather than repeat visible bullets.
3. Build and validate:

```bash
python /skills/weekly-skill/scripts/workflow.py build --input /input --work /app/work --out /app/output
python /skills/weekly-skill/scripts/workflow.py validate --input /input --work /app/work --out /app/output
```

If `layout_audit.json` reports overflow or `evidence_map.json` has an unverified quote, fix the plan—not the audit—and rebuild. If real rendering is unavailable, use the provided office renderer/LibreOffice to create `/app/output/presentation.pdf`, then run `workflow.py render ...`; inspect every `previews/slide_*.png`. Finish `result.json` with all original contract fields and actual paths.

## Outputs and truthfulness

`presentation.pptx` remains editable; `slide_plan.json`, `evidence_map.json`, `layout_audit.json`, `render_report.json`, and real PDF/PNG previews support review. Quote verification establishes only exact source presence, not semantic adequacy. Missing evidence, failed fit, or absent real rendering yields `partial`; never claim a visual/software check that did not run.
