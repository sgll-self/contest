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

Read the actual case, paper/materials, starting deck, template, requested audience/slide count and output contract. Run:

```bash
python /skills/weekly-skill/scripts/workflow.py prepare --input /input --work /app/work --out /app/output
```

## 2A. Edit an existing deck

Revise `/app/work/slide_plan.json` with `source_deck` and an `edits` list. Address only authorized slides/shapes by `slide` plus `shape_id`, `shape_name`, exact `before`, or `target: title`. Supported actions: `replace_title`, `replace_text`, `replace_bullets`, `insert_picture`, `replace_picture`, `update_notes`. Include `reason` and exact source `evidence` (`source`, `page` or `slide`, `locator`, verbatim `quote`) for every content edit. Preserve scientific values and attribution; do not redraw source data unless explicitly requested. Source figures are inserted with aspect-ratio preservation. The original deck is never overwritten and its SHA256 is the rollback anchor.

## 2B. Generate a new deck

When no starting deck is supplied, replace the plan with a `slides` array as in an evidence-mapped paper presentation: one claim per page, source-faithful bullets, real figure path/page clip, exact evidence quote, and non-repetitive notes. The same builder supports an actual template.

## 3. Build, inspect and finalize

```bash
python /skills/weekly-skill/scripts/workflow.py build --input /input --work /app/work --out /app/output
python /skills/weekly-skill/scripts/workflow.py validate --input /input --work /app/work --out /app/output
```

Review `slide_diff.json`: non-target text must remain unchanged and every changed page must be intended. Fix any failed evidence or fit item in the plan and rebuild. Use the real office renderer to create `presentation.pdf`; run `workflow.py render ...` and inspect all slide PNGs. Complete every contract field in `result.json` with actual artifacts, status, sources, uncertainty and change records.

Never claim semantic fidelity from a text diff alone, and never claim rendering when only the PPTX structure was checked.
