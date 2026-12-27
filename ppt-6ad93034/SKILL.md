---
name: academic-ppt-generator-non-destructive-editor
description: >-
  Generate evidence-mapped academic decks or apply precise local edits to an
  existing PPTX. Preserves masters and non-target pages/shapes, inserts real
  source figures without distortion, records per-slide diffs and rollback hashes,
  separates speaker notes, and audits actual PDF/PNG rendering.
---

# Academic PPT Generation and Non-Destructive Editing

Entry: `/skills/weekly-skill/SKILL.md`.

## 1. Inspect and checkpoint

Read `/input/case.json`, `/input/task.md`, the actual paper/materials, starting deck, template, requested audience/exact slide count and every original `output_contract` field. Preserve `case_id` and contract fields in `/app/output/result.json`. Run:

```bash
python /skills/weekly-skill/scripts/workflow.py prepare --input /input --work /app/work --out /app/output
```

## 2A. Edit an existing deck

Revise `/app/work/slide_plan.json` with `source_deck` and an `edits` list. Address only authorized slides/shapes by `slide` plus `shape_id`, `shape_name`, exact `before`, or `target: title`. Multiple selectors are conjunctive; ambiguous or unmatched explicit selectors fail and **never fall back to the body placeholder**. Supported actions: `replace_title`, `replace_text`, `replace_bullets`, `insert_picture`, `replace_picture`, `update_notes`. Include `reason` and exact source `evidence` (`source`, `page` or `slide`, `locator`, verbatim `quote`) for every content edit, and explicit non-repetitive notes for each edited slide. Preserve scientific values and attribution; do not redraw source data unless explicitly requested. Source figures are inserted with aspect-ratio preservation. Non-target slide shapes and notes are not changed or implicitly created. The original deck is never overwritten and its SHA256 is the rollback anchor.

## 2B. Generate a new deck

When no starting deck is supplied, replace the plan with a `slides` array covering research problem, methods, results, limitations and conclusion within the exact authorized count. Use one claim per page, source-faithful bullets, exact evidence quotes and non-repetitive notes; every slide requires verified evidence, including the title and conclusion. Do not insert decorative placeholders or automatically treat the first PDF image as a scientific figure. For a raster or vector source figure on a PDF page, use for example `{"path":"paper.pdf","page":3,"bbox_normalized":[0.08,0.22,0.92,0.68],"caption":"Source figure and exact number"}`; normalized clips must satisfy `0 <= x0 < x1 <= 1` and `0 <= y0 < y1 <= 1`. The builder renders the actual clip, not the PDF as an image, and preserves aspect ratio.

## 3. Build, inspect and finalize

```bash
python /skills/weekly-skill/scripts/workflow.py build --input /input --work /app/work --out /app/output
python /skills/weekly-skill/scripts/workflow.py validate --input /input --work /app/work --out /app/output
```

Review `slide_diff.json`: non-target text, shape XML and notes must remain unchanged and every changed page must be intended. Validation rejects any non-target shape modification/removal/unexpected addition or non-target note change. `result.mode` distinguishes actual edit and paper-generation workflows so edit-only rules never suppress generation evidence checks. Check `layout_audit.json` for exact slide count, per-slide verified evidence, readable fit, template inheritance and disjoint body/figure regions. `version_record.json` binds source/plan/output SHA256 values; repeated builds retain the previous presentation under `versions/` as a rollback artifact. Fix any failed item in the plan and rebuild. Use the real office renderer to create `presentation.pdf`, then run:

```bash
python /skills/weekly-skill/scripts/workflow.py render --input /input --work /app/work --out /app/output
```

Inspect all slide PNGs and `render_report.json`: rendered pages must match the PPTX and every visible text shape must have at least 98% source-text coverage without out-of-page spans. Complete every contract field in `result.json` with actual artifacts, status, sources, uncertainty and change records.

## Runtime checkpoints

Within the 900-second case budget, save initial results/source index by 120 seconds, an editable first deck by 300 seconds, real rendering by 600 seconds, and final validation by 840 seconds. Do not start another redesign after the final checkpoint.

Never claim semantic fidelity from a text diff alone, and never claim rendering when only the PPTX structure was checked.
