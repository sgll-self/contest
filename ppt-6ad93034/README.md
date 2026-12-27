# Academic PPT Generator and Non-Destructive Editor

## Existing-deck edits

The plan contains `source_deck` and `edits`. Each edit identifies one slide and, where applicable, one shape. `replace_text` can match exact `before` text; `replace_title` uses the title placeholder; `replace_bullets` selects a body placeholder or named shape; `insert_picture` and `replace_picture` use real images and contain rather than stretch them; `update_notes` changes speaker notes only. Explicit `shape_id`/`shape_name`/`before` selectors are conjunctive and must match exactly one shape; an unmatched selector fails instead of editing the body fallback. Non-target notes are neither written nor implicitly created.

Every content edit requires a verbatim source quote and locator; every edited slide requires explicit non-repetitive notes. Outputs include the editable `presentation.pptx`, `slide_diff.json`, evidence and layout audits, and a render report. The source deck remains unchanged. `version_record.json` binds source, plan and output hashes; repeated builds retain the prior PPTX under `versions/` for rollback. The diff checks non-target shape XML and notes as well as visible text; validation rejects any non-target drift. Actual `result.mode` separates edit and generation contracts. These are structural fidelity checks, not a claim that the visual result was inspected.

## New decks

Omit `edits` and supply `slides` with claim-led titles, concise bullets, real figures, evidence and notes. Cover problem, methods, results, limitations and conclusion within the exact authorized slide count; every page requires verified evidence. A PDF figure reference uses `path`, `page` and an optional normalized clip, so vector-only figures can be rendered from the actual source page. The builder uses the specified template or a default master and enforces slide-count, evidence, fit, disjoint-region and rendering checks.

## Calls

```bash
python /skills/weekly-skill/scripts/workflow.py prepare --input /input --work /app/work --out /app/output
python /skills/weekly-skill/scripts/workflow.py build --input /input --work /app/work --out /app/output
python /skills/weekly-skill/scripts/workflow.py validate --input /input --work /app/work --out /app/output
```

`build --plan` selects a plan; `render --input /input --work /app/work --out /app/output` retries actual office rendering. python-pptx, PyMuPDF and Pillow are required; LibreOffice is required for PPTX-to-PDF conversion. Rendered page count, visible-text coverage and out-of-page spans are audited in addition to PPTX structure. Structural tests do not certify scientific meaning or visual layout. Runtime checkpoints are 120/300/600/840 seconds within the 900-second budget.

All examples and numerical observations are synthetic and used only to test editing behavior.
