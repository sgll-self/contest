---
name: scientific-artwork-export-preflight
description: >-
  Export existing matplotlib scientific figures to specification-controlled
  TIFF, PDF, or EPS and verify the actual files. Measures physical dimensions,
  raster DPI, color mode, compression, font embedding, vector content, line
  widths, file size, and rendered edge clearance with explicit evidence sources.
---

# Scientific Artwork Export and Preflight

Entry: `/skills/weekly-skill/SKILL.md`. This Skill starts from the supplied `make_figure()` script; it does not redesign scientific content.

## Required workflow

1. Read `/input/case.json`, `/input/task.md`, `environment/resources.yaml`, the requirement JSON, and the supplied plotting script. Identify the exact `file_name`, format, dimensions, DPI, color, compression, font, line-width, transparency, and size constraints. Work in `/app/work`; final files belong in `/app/output`.
2. Save an honest partial `/app/output/result.json` with `case_id` and every `output_contract` field, then run:

```bash
python /skills/weekly-skill/export_artwork.py /input/<requirements.json> /input/<figure_script.py> /app/output
```

3. Open `/app/output/preflight.json`, the exported file, and `preview.png` when present. Inspect the preview for clipping, missing glyphs, and layout errors. If a check fails, correct the export settings and rerun; do not edit measured values manually. Finish `result.json` with real artifact paths, sources, uncertainty, and changes.

## Rules

- The evaluator invokes the root `export_artwork.py` directly; each case must finish within 120 seconds using only Matplotlib, NumPy, Pillow and PyMuPDF. Do not require network access, Ghostscript, Inkscape or runtime script invention.
- Honor the official 12-field schema. `width_mm` is exact within ±0.5 mm; absent `height_mm` is derived from source aspect ratio and capped by `max_height_mm`. TIFF color is `RGB`, `CMYK`, or `Grayscale`, and compression is `LZW` or null.
- TIFF pixels are rendered natively at the requested DPI before color conversion and compression; changing only a DPI header is not accepted. PDF/EPS vector artists are preserved, while rasterized artists receive real output rendering at the requested DPI with a small quantization margin. PDF embedded-image DPI is measured from actual pixel dimensions and page placement; native source DPI is also measured separately so renderer upsampling is not misreported as recovered detail.
- PDF/EPS preserve vector artists. `fonts: embed` requires embedded, extractable non-Type-3 text; `fonts: outline` converts each laid-out text line, including math text and rotation, to vector paths and verifies that no font or extractable text remains. Compare embedded and outlined previews for visual consistency.
- When transparency is forbidden, translucent colors and supported RGBA/colormapped images are composited over white before export. Vector artists with `rasterized=True` are kept vector to avoid renderer-generated soft masks; actual alpha, ExtGState, soft-mask and transparency-group evidence is checked afterward. Unsupported image alpha is not silently discarded.
- Minimum line width explicitly covers axis tick marks, data lines, Collections and patches, then is measured from actual PDF drawings or EPS `setlinewidth` operators, not only from Matplotlib artist settings.
- `checks` uses the official keys and units: `format`, `width_mm`, `height_mm`, `file_size_mb`, plus format-specific `dpi`, `color_mode`, `compression`, `fonts`, `min_line_width_pt` and `transparency` as required. `all_pass` is their conjunction with any additional integrity checks.
- No `bbox_inches='tight'` when it would change required physical dimensions. Reserve space when Figure-level footnotes/titles collide with axis decorators; if bounded adjustment cannot resolve the overlap, `figure_text_clearance` must fail. An unavailable measurement or renderer is reported, never replaced with a guessed pass. Border analysis is a heuristic and does not certify external viewer compatibility.
- A failed preflight retains the file and report with `status: partial`; an execution failure records the exception. Never suppress a failed required check merely to complete the run.
