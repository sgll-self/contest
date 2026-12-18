---
name: academic-ppt-template-format-adapter
description: >-
  Migrate academic content into a real target PPTX master/layout system. Maps
  evidence-bound slide plans to template placeholders, enforces readable font
  and fit estimates, preserves figure aspect ratios, audits every master
  relationship and slide difference, and renders actual PDF/PNG previews.
---

# Academic PPT Template and Format Adaptation

Entry: `/skills/weekly-skill/SKILL.md`.

## Workflow

1. Read the case, actual source deck/paper, target template, required page types/count, fonts and output contract. Run:

```bash
python /skills/weekly-skill/scripts/workflow.py prepare --input /input --work /app/work --out /app/output
```

Inspect `source_index.json`: it contains real template masters/layouts/placeholders and source slide text. The generated plan is a review checkpoint.
2. Revise `/app/work/slide_plan.json` while preserving source facts. Set `template` to the actual target PPTX. For every slide choose a suitable `layout_index` or narrative role, one concise claim, readable bullets, real figure and caption, exact evidence quote/locator, and non-repetitive notes. Cover all required page types; do not repair only the first slides. Long content must be condensed or repaginated within the authorized slide count, not hidden with unreadably small text. Figures are contained, never stretched or silently cropped.
3. Build and validate:

```bash
python /skills/weekly-skill/scripts/workflow.py build --input /input --work /app/work --out /app/output
python /skills/weekly-skill/scripts/workflow.py validate --input /input --work /app/work --out /app/output
```

Check `layout_audit.json`: every slide must reference the target template master, text estimates must fit, and placed/source image aspect ratios must match. Review `slide_diff.json` for the whole deck, not only the cover. Create real `presentation.pdf` with the office renderer, run `workflow.py render ...`, inspect every preview, and finish all `result.json` contract fields honestly.

## Limits

The builder creates slides directly from the target template file and records its SHA256. Placeholder mapping and text-fit estimates still require rendered visual review. Missing target layouts, fonts, evidence or rendering produce explicit uncertainty/partial status; structural PPTX validity alone is not certified presentation quality.
