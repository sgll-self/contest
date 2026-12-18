# Scientific Artwork Export and Preflight

## Input

- A JSON specification containing at least `file_name`; recognized settings include `format`, `width_mm`, `height_mm`, `dpi`, `color_mode`, `compression`, `embed_fonts`, `min_line_width_pt`, and file-size limits. Common nested spellings are normalized.
- A Python file defining `make_figure() -> matplotlib.figure.Figure`.

## Call

```bash
python /skills/weekly-skill/scripts/export_artwork.py requirements.json figure_script.py output_directory
```

The three positional arguments are the stable interface. No credentials, network service, personal path, or author-side manual step is required.

## Output

- The requested TIFF, PDF, or EPS under its configured name.
- `preflight.json`: each check has `required`, `measured`, `pass`, and `measurement_source`; `all_pass` aggregates them.
- `preview.png` when a real renderer is available.
- `result.json`: `case_id`, original output-contract fields when `case.json` is adjacent to the requirements, honest status, source files, uncertainties, changes, and artifact paths.

## Dependencies and limits

Python 3, NumPy, Matplotlib, and Pillow are required. PyMuPDF is used for PDF inspection and preview. EPS structural inspection uses the Document Structuring Conventions; EPS preview additionally requires a renderer supported by PyMuPDF. Font inspection establishes what the file contains, not compatibility with untested external software. Edge clearance uses non-white border pixels as a diagnostic and must be paired with visual inspection.

`examples/` contains synthetic demonstration inputs only. `src/reproduce.py` executes all three formats and a failure case; `verify_gain.py` independently checks those test records. Official cases and scores are produced only by the platform.
