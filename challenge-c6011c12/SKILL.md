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

2. Inspect the actual images and case-specified object/asset counts. Only files declared in `case.figures` are target figures; reference SVGs must remain untouched. Write `/app/work/style_config.json` using `font_family`, optional `stroke_width`, and an explicit `color_map` of exact old-to-new colors. The editor applies confirmed colors to attributes, inline styles and CSS `fill`/`stroke` declarations, including hex/`rgb()` equivalence and alpha preservation; it never infers category colors from occurrence rank. Record which asset belongs to each scientific object/stage and preserve case-declared mappings. If a new or replacement figure is required, call the environment's real image-generation/editing tool with the specified reference images and asset mapping; preserve scientific text, layout orientation, nodes and connections. Save its real editable output under `/app/work/generated/` (same filename to replace an input figure). Never substitute a suggestion or an unlisted asset for the figure.
3. Apply the reusable rules and generate outputs:

```bash
python /skills/weekly-skill/scripts/workflow.py unify --input /input --work /app/work --out /app/output
python /skills/weekly-skill/scripts/workflow.py validate --input /input --out /app/output
```

4. Inspect every actual PNG preview. CairoSVG is the preferred CSS-aware renderer; viewBox-only SVGs receive explicit proportional output dimensions instead of a default 300×150 surface. Transparent previews are composited on a white inspection surface and tagged with actual DPI; this does not alter the delivered SVG background. PyMuPDF fallback previews have unconfirmed font/CSS fidelity and yield `partial` until corrected. Check glyphs, clipping, text/background contrast, nodes, connections and orientation; XML font attributes alone do not prove rendered font fidelity. If preview rendering is unavailable, use the case-provided render/image tool. Ensure `/app/output/result.json` has `case_id`, all contract fields, real figure/config paths, sources, honest status, uncertainty, and changes. `series_manifest.json` and `reproduce_series.py` bind source/style/output hashes and execute the resolved workflow; run the replay and compare output SVGs before delivery.

## Scientific invariants

- Text strings, drawing/group geometry (including `tspan`/`textPath` positioning), IDs/classes, embedded-image references, connection markers, node count, canvas orientation, and object-to-asset association are immutable unless the case explicitly requests replacement content.
- Only confirmed color mappings are changed, including equivalent CSS/inline representations and 3/4/6/8-digit hex forms. Equivalent identity mappings are no-ops, not residual-old-color failures. Fonts may be unified; stroke widths require an explicit setting.
- Outputs include real unified SVGs, actual PNG previews, `style_config.json`, `asset_mapping.json`, `series_audit.json`, `series_manifest.json`, and executable replay. Validation reparses source/output SVGs, independently compares semantic signatures, checks requested figure sets, preview aspect ratios and artifact hashes. Missing required figures, failed structure, missing previews or unconfirmed fallback font fidelity yield failure/`partial`, not silent acceptance.
