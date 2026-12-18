# Scientific Series Asset and Style Unifier

This Skill combines Agent-led visual/asset interpretation with deterministic SVG editing. The Agent must use the actual case materials and the environment's image tool for any newly requested scientific artwork. The scripts then apply confirmed style rules without altering scientific text or geometry.

## Interface

```bash
python /skills/weekly-skill/scripts/workflow.py prepare --input /input --work /app/work --out /app/output
python /skills/weekly-skill/scripts/workflow.py unify --input /input --work /app/work --out /app/output
python /skills/weekly-skill/scripts/workflow.py validate --input /input --out /app/output
```

`unify` additionally accepts `--style <confirmed-style.json>`. Input and generated replacement SVGs are discovered from `/input` and `/app/work/generated`; no hidden-case filenames are hard-coded.

## Reusable configuration

- `font_family`: required for deterministic font normalization.
- `stroke_width`: optional; only elements with a stroke are affected.
- `color_map`: exact source-color to target-color mapping. Empty by default so semantic colors are not guessed.
- `asset_mapping.json`: source/output figure correspondence, provided asset inventory and reuse rules.
- `series_audit.json`: before/after semantic hashes, exact text/geometry comparisons, node counts, orientation, style changes, and renderer evidence.

## Dependencies and limits

The editor uses Python's XML library. PNG rendering tries CairoSVG, PyMuPDF, `rsvg-convert`, and Inkscape in that order. If none is available, the SVG and audit remain usable and the result explicitly requests a real renderer. Arbitrary CSS class semantics and raster-only scientific editing require Agent inspection; this package does not infer missing scientific content or certify an unviewed image.

All bundled examples are synthetic and stored as text. Runtime figures and previews are generated artifacts, not prepared official answers.
