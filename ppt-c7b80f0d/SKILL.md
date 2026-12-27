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
2. Revise `slide_plan.json` before building. Honor the exact audience, language, time and slide count. Give each page one claim-led title and its narrative role (`problem`, `method`, `result`, `limitation`, `conclusion`); condense rather than paste paragraphs. Every slide needs verified `evidence`: source filename, exact PDF page (and figure/table/section locator), plus a verbatim `quote` from that locator. Missing page/slide numbers, empty sources and ambiguous duplicate source basenames fail verification; a quote found somewhere else in the document is not sufficient. Preserve numbers, units, signs, sample sizes and attribution. Use only extracted paper images or explicit page clips (`path`/`source`, `page`/`source_page`, normalized `clip`); never invent a curve, turn a schematic into experimental data, or omit a caption/condition. Notes must explain emphasis, limitations and transitions rather than repeat visible bullets.
3. Build and validate:

```bash
python /skills/weekly-skill/scripts/workflow.py build --input /input --work /app/work --out /app/output
python /skills/weekly-skill/scripts/workflow.py validate --input /input --work /app/work --out /app/output
```

If `layout_audit.json` reports overflow or `evidence_map.json` has an unverified quote, fix the plan—not the audit—and rebuild. Standard title/body/subtitle template placeholders must be inherited; `body_placeholder_inherited=false` on a layout that supplies one is a defect, not a cosmetic fallback. The builder rejects count mismatches, preserves the prior PPTX under `versions/`, and binds the current/rollback hashes in `version_record.json`. If real rendering is unavailable, use the provided office renderer/LibreOffice to create `/app/output/presentation.pdf`, then run `workflow.py render ...`; inspect every `previews/slide_*.png`. A blank/truncated synthetic PDF fixture may test the audit path but is not Office rendering proof. Finish `result.json` with all original contract fields and actual paths. Save an authored plan by 120 s, first PPTX/evidence/layout artifacts by 300 s, real rendering by 600 s, and final validation by 840 s.

## Outputs and truthfulness

Honor every case `output_contract` key and preserve the original `result.json` fields. Its `status` is `success` only when structural contracts and real rendering are complete; otherwise use `partial` with actionable uncertainty. `presentation.pptx` remains editable; `slide_plan.json`, `evidence_map.json`, `layout_audit.json`, `render_report.json`, `version_record.json`, rollback PPTX, and real PDF/PNG previews support review. Quote verification establishes only exact source presence, not semantic adequacy. Missing evidence, count mismatch, failed fit, absent rollback record, output-hash mismatch, or absent real rendering yields validation failure or `partial` as applicable; never claim a visual/software check that did not run.
