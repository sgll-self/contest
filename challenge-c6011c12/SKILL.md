---
name: scientific-series-asset-style-unifier
description: >-
  Reuse specified scientific figure assets and unify editable SVG series while
  preserving every label, geometric node, connection, and canvas orientation.
  Applies explicit reusable color/style mappings, renders real previews when a
  renderer is available, and audits structure plus asset-to-figure reuse.
---

# Scientific Figure Series: Assets and Style

Entry: `/skills/weekly-skill/SKILL.md`. Use for existing, added, or replaced figures in one scientific series.

## Execute

1. Read `/input/case.json`, `/input/task.md`, `environment/resources.yaml`, every supplied figure, reference, asset list, and required `output_contract`. Initialize the inventory and an honest partial result:

```bash
python /skills/weekly-skill/scripts/workflow.py prepare --input /input --work /app/work --out /app/output
```

2. Inspect the actual images and case-specified object/asset counts. Write `/app/work/style_config.json` using `font_family`, optional `stroke_width`, and an explicit `color_map` of exact old-to-new colors. Record which asset belongs to each scientific object/stage. **Do not recolor semantic categories by occurrence rank.** If a new or replacement figure is required, call the environment's real image-generation/editing tool with the specified reference images and asset mapping; preserve scientific text, layout orientation, nodes and connections. Save its real editable output under `/app/work/generated/` (same filename to replace an input figure). Never substitute a suggestion or an unlisted asset for the figure.
3. Apply the reusable rules and generate outputs:

```bash
python /skills/weekly-skill/scripts/workflow.py unify --input /input --work /app/work --out /app/output
python /skills/weekly-skill/scripts/workflow.py validate --input /input --out /app/output
```

4. Inspect every actual PNG preview. If preview rendering is unavailable, use the case-provided render/image tool; do not claim visual inspection. Ensure `/app/output/result.json` has `case_id`, all contract fields, real figure/config paths, sources, honest status, uncertainty, and changes.

## Scientific invariants

- Text strings, drawing geometry, node count, canvas orientation, and object-to-asset association are immutable unless the case explicitly requests replacement content.
- Only confirmed color mappings are changed. Fonts may be unified; stroke widths require an explicit setting.
- Outputs include real unified SVGs, PNG previews when rendered, `style_config.json`, `asset_mapping.json`, and `series_audit.json`. A failed structure check yields `partial`, not a silently accepted figure.
