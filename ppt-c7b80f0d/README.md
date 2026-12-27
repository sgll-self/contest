# Paper to Evidence-Mapped Academic PPT

## Agent/script division

The Agent reads the real paper and authors the scientific narrative. The script extracts page-bounded text/images, builds editable slides on actual template layouts using their title/body/subtitle placeholders, verifies verbatim evidence quotes at declared pages, preserves image aspect ratios, adds speaker notes and source footers, estimates text fit, and invokes real office rendering when available. Evidence requires a unique source basename and an explicit PDF page or PPT slide number; missing locators and ambiguous sources fail rather than searching the whole document.

## Slide plan essentials

```json
{
  "template": "template.pptx",
  "slide_count": 6,
  "exact_slide_count": true,
  "slides": [{
    "role": "result",
    "title": "Claim supported by this page",
    "bullets": ["Concise source-faithful support"],
    "figure": {"path": "paper_p003_img01.png", "caption": "Original figure number and conditions"},
    "evidence": [{"source": "paper.pdf", "page": 3, "locator": "Fig. 2", "quote": "Verbatim sentence from page 3"}],
    "notes": "Emphasis, limitations, transition and anticipated questions; not a transcript of bullets"
  }]
}
```

A figure may instead specify `source`, `source_page`, and normalized `clip: [x0,y0,x1,y1]`; the script renders that page region without generating scientific content.

## Calls and outputs

Run `prepare → build → validate` with `/input`, `/app/work`, `/app/output`. `build --plan <file>` selects another plan. Every generated slide requires verified evidence; declared and actual slide counts must match, while boolean `exact_slide_count: true` is not interpreted as one slide. Each rebuild stores the prior PPTX under `versions/` and records current/rollback hashes. `render` retries PDF/PNG rendering after an office renderer becomes available. Outputs include PPTX, plan, evidence map, layout audit, version record, render report, and—only after successful rendering—PDF and per-slide PNGs.

## Dependencies and limits

Python 3, python-pptx, PyMuPDF and Pillow are used. LibreOffice/`soffice` is required for authentic PPTX-to-PDF rendering; structural validation without it explicitly leaves rendering incomplete. Text fit is an estimate and visual review remains necessary. Exact quote matching does not certify that the page-level claim is scientifically sufficient.

The bundled example is wholly synthetic. It is not a research finding, official case, or prepared answer.
