---
name: scientific-label-bilingual-layout-corrector
description: >-
  Correct scientific figure labels from an approved mapping and compose exact
  Chinese, English, or bilingual SVG typography. Preserves mathematical symbols,
  units, qualifiers, non-target geometry and relationships; audits every label,
  estimates text collisions, and creates real rendered previews.
---

# Scientific Label Correction and Bilingual Layout

Entry: `/skills/weekly-skill/SKILL.md`.

## Execute

1. Read `/input/case.json`, `/input/task.md`, resources, the original figure, approved corrections/translation table, font requirements, target language, and `output_contract`. Run `prepare` to save an honest partial result:

```bash
python /skills/weekly-skill/scripts/workflow.py prepare --input /input --work /app/work --out /app/output
```

2. Transcribe the supplied corrections into `/app/work/label_map.json` with `language` (`en`, `zh`, or `bilingual`) and `replacements`. Each replacement may use `id` or exact `before`, plus `after`, or both `en` and `zh`; optional `max_width`, `font_size`, `min_font_size`, `x`, and `y` control layout. Use per-label `language: original` for language-independent numbers, units and symbols. **Never invent a translation, shorten a scientific qualifier, or add an unrequested language version.** For raster-only input, use the environment's real image editing tool with the exact text and references; save an actual editable SVG under `/app/work/generated/` when possible.
3. Generate and check the real figure:

```bash
python /skills/weekly-skill/scripts/workflow.py correct --input /input --work /app/work --out /app/output
python /skills/weekly-skill/scripts/workflow.py validate --input /input --out /app/output
```

4. Inspect `corrected.png` and the SVG. Check every character, decimal, sign, subscript/superscript, `μ`/`µ`, `°C`, `±`, line break, arrow target and unchanged non-label color. Resolve reported overflow or overlap by wrapping or moving only target labels, then rerun. Complete `result.json` with all contract fields, real paths, sources, uncertainty and changes.

## Invariants and limits

Only target `<text>` nodes may change. `label_audit.json` records expected and actual lines, all targets found, scientific qualifier retention, non-target text/geometry preservation, font sizes, estimated widths and collisions. Collision boxes are approximate for transformed SVG groups, so visual inspection remains necessary. Missing targets or failed checks produce `partial`; an unavailable renderer is disclosed rather than replaced by a fabricated preview.
