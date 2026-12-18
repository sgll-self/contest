# Academic PPT Template and Format Adapter

## Real template inheritance

The script opens the specified target PPTX, removes only its instantiated slides while retaining masters/layouts/theme parts, and creates every output slide from those target layouts. `layout_audit.json` records the target template path and SHA256, each slide's layout/master part, text-fit estimate, notes status and figure aspect ratio. `slide_diff.json` compares all source and output page texts/layouts.

## Plan controls

- `template`: target PPTX filename or absolute runtime path.
- `slides`: complete deck plan; `layout_index` optionally selects an actual target layout.
- `min_body_font_pt`: readable lower bound, default 16.
- `bullets`: concise source-faithful content; fit is estimated at several sizes without dropping text.
- `figure`: real image path or PDF page/clip; `add_picture_contain` preserves aspect ratio.
- `evidence`: exact source quote and page/slide locator for every page.
- `notes`: speaker guidance distinct from visible page text.

## Calls and limits

Run `prepare → build → validate` with `/input`, `/app/work`, `/app/output`; `render` retries office conversion. Dependencies are python-pptx, PyMuPDF and Pillow; LibreOffice is required for authentic PPTX-to-PDF rendering. Text-fit and border checks do not replace viewing every rendered slide. Font availability and complex existing animations require case-specific review.

The bundled example is synthetic and tests whole-deck template migration, not a scientific claim.
