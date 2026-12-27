# Scientific Artwork Export and Preflight

## Input and entrypoint

The evaluator directly invokes the root script; no runtime code generation is needed:

```bash
python /skills/weekly-skill/export_artwork.py requirements.json figure_script.py output_directory
```

Inputs are the official 12-field JSON (`file_name`, `format`, `width_mm`, `max_height_mm`, `dpi`, `color_mode`, `compression`, `transparency_allowed`, `fonts`, `min_line_width_pt`, `max_file_size_mb`, and journal metadata) and a Python file defining `make_figure() -> matplotlib.figure.Figure`. Each case is bounded to 120 seconds and requires no network or external renderer.

## Method

- Resolve exact width and aspect-derived height under the maximum-height constraint.
- Render TIFF natively at the requested DPI before RGB/CMYK/Grayscale conversion and LZW compression.
- Preserve PDF/EPS vector content. For `fonts: embed`, request and verify embedded non-Type-3 TrueType text. For `fonts: outline`, convert each laid-out text line with its math mode, rotation and position to paths, then verify that no font or extractable text remains.
- Composite translucent colors and supported RGBA/colormapped images over white when transparency is forbidden. Disable rasterization of vector artists in this mode so anti-alias soft masks are not introduced; inspect actual PDF resources or EPS operators afterward.
- Enforce minimum widths on ticks, lines, Collections and patches. Reopen the real file and measure page/pixel dimensions, effective embedded-image DPI, actual stroked-line widths, fonts, transparency and byte size. Measure native source DPI separately so renderer upsampling cannot create a false claim of restored detail.
- Detect Figure-level footnote/title collisions with axis decorators and make bounded subplot adjustments. Unresolved collisions produce a failed `figure_text_clearance` check.

`preflight.json` uses the official `checks` keys. Every item has `required`, `measured`, boolean `pass` and a measurement source; `all_pass` is computed from those checks. `result.json` preserves `case_id` and adjacent output-contract fields when supplied, with real sources, artifact paths, status, uncertainty and changes. `preview.png` is emitted for TIFF/PDF and whenever an EPS renderer is actually available.

## Dependencies and limits

Python 3, NumPy, Matplotlib, Pillow and PyMuPDF are the only runtime dependencies. EPS without a renderer receives structural inspection only; no visual compatibility is claimed. Border-pixel analysis is a clipping diagnostic, not certification for Acrobat, Illustrator or a printer. Unsupported image alpha and unresolved text collisions remain preflight failures rather than being silently discarded. Native bitmap detail and renderer-resampled output DPI are reported separately.

`examples/` contains synthetic inputs only. `src/reproduce.py` runs five baseline exports plus eight stress cases through the root entrypoint with a 120-second per-case timeout: CMYK and 1200-dpi grayscale TIFF, raster/alpha PDF, transparent PDF, embedded/outlined EPS, multiline math text, and a 35-mm-height infeasible-layout control. Missing-entry and 16×16-native-bitmap controls are also retained. `verify_gain.py` independently checks official field names, units, measured outcomes and expected negative controls. Official cases and scores come only from the platform.
