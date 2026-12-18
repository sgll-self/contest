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
python /skills/weekly-skill/scripts/export_artwork.py /input/<requirements.json> /input/<figure_script.py> /app/output
```

3. Open `/app/output/preflight.json`, the exported file, and `preview.png` when present. Inspect the preview for clipping, missing glyphs, and layout errors. If a check fails, correct the export settings and rerun; do not edit measured values manually. Finish `result.json` with real artifact paths, sources, uncertainty, and changes.

## Rules

- TIFF pixels are rendered natively at the requested DPI before color conversion and compression; changing only a DPI header is not accepted.
- PDF/EPS preserve vector artists where the input and format permit. TrueType font embedding is requested with Matplotlib font type 42 and then inspected in the actual output.
- No `bbox_inches='tight'` when it would change the required physical dimensions.
- `all_pass` is the conjunction of measured checks. An unavailable measurement or renderer is reported, never replaced with a guessed pass. Border analysis is a heuristic and does not certify Acrobat, Illustrator, or printer compatibility.
- A failed preflight retains the file and report with `status: partial`; an execution failure records the exception. Never suppress a failed required check merely to complete the run.
