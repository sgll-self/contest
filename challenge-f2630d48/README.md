# Scientific Label Correction and Bilingual Layout

## Label mapping

```json
{
  "language": "bilingual",
  "font_family": "DejaVu Sans",
  "replacements": [
    {"id": "dose", "before": "Loading", "en": "Catalyst loading", "zh": "催化剂负载量", "max_width": 150},
    {"id": "unit", "before": "umol/L", "after": "µmol L⁻¹", "language": "original"}
  ]
}
```

Use only text and translations explicitly approved by the case. `order: zh-en` reverses bilingual lines. `max_width` is in SVG user units; long content is wrapped without deleting qualifiers. Optional `x`/`y` adjustments apply only to the target label.

## Calls

```bash
python /skills/weekly-skill/scripts/workflow.py prepare --input /input --work /app/work --out /app/output
python /skills/weekly-skill/scripts/workflow.py correct --input /input --work /app/work --out /app/output
python /skills/weekly-skill/scripts/workflow.py validate --input /input --out /app/output
```

`correct` accepts `--labels <mapping.json>`. Outputs are the requested real SVG, `corrected.png` when rendered, `label_audit.json`, and contract-aware `result.json`.

## Method and limits

The XML editor preserves all non-target drawing elements and texts. It handles Unicode scientific symbols directly and uses `<tspan>` for multiline layout. Width and collision checks use estimated untransformed text boxes; they do not replace inspection of the rendered figure. PyMuPDF, CairoSVG, or `rsvg-convert` provides actual raster previews. Raster-only editing requires the environment's image tool and cannot be certified by the SVG audit.

The bundled example is synthetic and stored as text. It is not an official case or a precomputed answer.
