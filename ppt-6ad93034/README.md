# Academic PPT Generator and Non-Destructive Editor

## Existing-deck edits

The plan contains `source_deck` and `edits`. Each edit identifies one slide and, where applicable, one shape. `replace_text` can match exact `before` text; `replace_title` uses the title placeholder; `replace_bullets` selects a body placeholder or named shape; `insert_picture` and `replace_picture` use real images and contain rather than stretch them; `update_notes` changes speaker notes only.

Every content edit requires a verbatim source quote and locator. Outputs include the editable `presentation.pptx`, `slide_diff.json`, evidence and layout audits, and a render report. The source deck remains unchanged. Its hash plus the recorded action/reason supports rollback; the diff is semantic text/shape evidence, not a claim that the visual result was inspected.

## New decks

Omit `edits` and supply `slides` with claim-led titles, concise bullets, real figures, evidence and notes. The builder uses the specified template or a default master and applies the same evidence, fit and rendering checks.

## Calls

```bash
python /skills/weekly-skill/scripts/workflow.py prepare --input /input --work /app/work --out /app/output
python /skills/weekly-skill/scripts/workflow.py build --input /input --work /app/work --out /app/output
python /skills/weekly-skill/scripts/workflow.py validate --input /input --work /app/work --out /app/output
```

`build --plan` selects a plan; `render` retries actual office rendering. python-pptx, PyMuPDF and Pillow are required; LibreOffice is required for PPTX-to-PDF conversion. Structural tests do not certify scientific meaning or visual layout.

All examples and numerical observations are synthetic and used only to test editing behavior.
