# Scientific Series Asset and Style Unifier

This Skill combines Agent-led visual/asset interpretation with deterministic SVG editing. The Agent must use the actual case materials and the environment's image tool for any newly requested scientific artwork. The scripts then apply confirmed style rules without altering scientific text or geometry.

## Interface

```bash
python /skills/weekly-skill/scripts/workflow.py prepare --input /input --work /app/work --out /app/output
python /skills/weekly-skill/scripts/workflow.py unify --input /input --work /app/work --out /app/output
python /skills/weekly-skill/scripts/workflow.py validate --input /input --work /app/work --out /app/output
python /app/output/reproduce_series.py --input /input --work /app/work/replay --out /app/work/replayed
```

`unify` additionally accepts `--style <confirmed-style.json>`. Only case-declared `figures` are edited; reference SVGs are not silently added to the output series. Input and generated replacement SVGs are discovered from `/input` and `/app/work/generated`; missing required figures fail rather than disappearing. Replay carries the resolved style and any generated replacement SVGs.

## Reusable configuration

- `font_family`: required for deterministic font normalization.
- `stroke_width`: optional; only elements with a stroke are affected.
- `color_map`: exact source-color to target-color mapping across attributes, inline styles and CSS declarations; 3/4/6/8-digit hex/`rgb()` equivalence and alpha preservation are supported. Equivalent identity mappings are no-ops. Empty by default so semantic colors are not guessed.
- `asset_mapping.json`: source/output figure correspondence, case-declared object/asset mappings, provided asset inventory and reuse rules.
- `series_audit.json`: before/after semantic hashes, exact text/group/geometry/ID/image/connection comparisons, node counts, orientation, style changes, actual preview dimensions/DPI and renderer evidence.
- `series_manifest.json`: source, resolved-style and output hashes; validation independently reparses SVGs and detects tampering.

## Dependencies and limits

The editor uses Python's XML library, CairoSVG, PyMuPDF and Pillow (`requirements.txt`). PNG rendering tries CairoSVG, PyMuPDF, `rsvg-convert`, and Inkscape. CairoSVG scales numeric pixel dimensions and viewBox-only canvases explicitly, avoiding a default 300×150 aspect distortion. Transparent previews are composited on white and written with actual DPI metadata; the SVG background is unchanged. PyMuPDF fallback font/CSS fidelity is explicitly unconfirmed and yields `partial`; an XML `font-family` attribute is not proof of the rendered glyph. Every actual PNG must be opened and inspected for glyphs, clipping, contrast, nodes and orientation. Arbitrary raster scientific editing and new artwork require the environment's real image tool; this package does not infer missing scientific content.

All bundled examples are synthetic and stored as text. Runtime figures and previews are generated artifacts, not prepared official answers.
