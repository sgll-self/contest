# Academic PPT Template and Format Adapter

## Real template inheritance

The script opens the specified target PPTX, removes only its instantiated slides while retaining masters/layouts/theme parts, and creates every output slide from those target layouts. When both paper and starting deck are supplied, the plan uses the paper for the scientific mainline and records the starting deck hash. `layout_audit.json` records template SHA256, requested/actual layouts, master parts, placeholder inheritance, page numbers, exact slide-count and per-slide-evidence checks, text fit, disjoint body/figure regions, notes and figure aspect ratios. `slide_diff.json` compares all source and output page texts/layouts. `version_record.json` binds source/plan/output hashes, and repeated builds preserve the prior PPTX under `versions/`.

## Plan controls

- `template`: target PPTX filename or absolute runtime path.
- `slides`: complete deck plan; `layout_index` optionally selects an actual target layout.
- `min_body_font_pt`: readable lower bound, default 16.
- `bullets`: concise source-faithful content; fit is estimated at several sizes without dropping text.
- `figure`: real image path or PDF `path` + `page` + optional normalized clip; vector-only source figures are rendered from the actual PDF page and contained without distortion.
- `evidence`: exact source quote and page/slide locator for every page.
- `notes`: speaker guidance distinct from visible page text.

## Calls and limits

Run `prepare → build → validate` with `/input`, `/app/work`, `/app/output`; `render` retries office conversion. Wide containers use side-by-side content and figures; narrow containers stack them without overlap. Dependencies are python-pptx, PyMuPDF and Pillow; LibreOffice is required for authentic PPTX-to-PDF rendering. After rendering, each PPTX text shape is compared with its PDF page (minimum 98% coverage), with page-count and out-of-page-span checks. Text-fit and text-coverage checks do not replace viewing every slide. Font availability and complex animations require case-specific review. Checkpoints at 120/300/600/840 seconds keep finalization within the 900-second case budget.

The bundled example is synthetic and tests whole-deck template migration, not a scientific claim.
