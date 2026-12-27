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

1. Read `/input/case.json`, `/input/task.md`, the actual source deck/paper, target template, required page types/count, fonts and every original `output_contract` field. Preserve `case_id` and all contract fields in `/app/output/result.json`. Run:

```bash
python /skills/weekly-skill/scripts/workflow.py prepare --input /input --work /app/work --out /app/output
```

Inspect `source_index.json`: it contains real template masters/layouts/placeholders and source slide text. The generated plan is a review checkpoint.
2. Revise `/app/work/slide_plan.json` while preserving source facts. When both a paper and starting deck exist, derive the research question–methods–results–limitations mainline from the paper and retain the starting deck as an adaptation input with its hash. Set `template` to the actual target PPTX. For every slide choose a suitable `layout_index` or narrative role, one concise claim, readable bullets, real figure and caption, exact evidence quote/locator, and non-repetitive notes. Every slide, including title and conclusion, requires verified evidence. Cover all required page types and the exact authorized slide count. Long content must be condensed or repaginated, not hidden with unreadably small text. Figures are contained, never stretched or silently cropped. For a PDF raster/vector figure use `{"path":"paper.pdf","page":3,"bbox_normalized":[0.08,0.22,0.92,0.68],"caption":"exact source caption"}`; the builder renders the actual page clip rather than treating the PDF as an image.
3. Build and validate:

```bash
python /skills/weekly-skill/scripts/workflow.py build --input /input --work /app/work --out /app/output
python /skills/weekly-skill/scripts/workflow.py validate --input /input --work /app/work --out /app/output
```

Check `layout_audit.json`: every slide must reference the target template master, requested layouts must be preserved, the actual slide count must satisfy the plan/case contract, every slide must have verified evidence, text estimates must fit, body/figure regions must be disjoint, page numbers must be present, and placed/source image aspect ratios must match. Narrow containers switch from side-by-side to stacked layout rather than overlapping. Review `slide_diff.json` for the whole deck, not only the cover. `version_record.json` binds source/plan/output hashes; repeated builds preserve the prior PPTX under `versions/` for rollback. Create real `presentation.pdf` with the office renderer, then run:

```bash
python /skills/weekly-skill/scripts/workflow.py render --input /input --work /app/work --out /app/output
```

Inspect every preview and `render_report.json`: rendered page count must match the PPTX and every visible text shape must have at least 98% source-text coverage without out-of-page spans. This detects missing or truncated text, not aesthetic quality. Finish all `result.json` contract fields honestly.

## Runtime checkpoints

Within the 900-second case budget, save initial `result.json` and source index by 120 seconds, an editable first deck by 300 seconds, complete rendering by 600 seconds, and final validation by 840 seconds. Keep the remaining time for honest result finalization; do not start another redesign after the final checkpoint.

## Limits

The builder creates slides directly from the target template file and records its SHA256. Placeholder mapping and text-fit estimates still require rendered visual review. Missing target layouts, fonts, evidence or rendering produce explicit uncertainty/partial status; structural PPTX validity alone is not certified presentation quality.
