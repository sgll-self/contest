"""Reproduce synthetic two-figure SVG unification and structure controls."""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from common_case import read_json, write_json, write_text  # noqa: E402
from workflow import main as workflow  # noqa: E402


def main() -> int:
    examples = ROOT / "examples"
    results = ROOT / "execution" / "results"
    results.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="series_repro_") as tmp:
        base = Path(tmp)
        inp, work, out = base / "input", base / "work", base / "output"
        inp.mkdir()
        for name in ("case.json", "style_config.json"):
            shutil.copyfile(examples / name, inp / name)
        for name in ("figure_a", "figure_b"):
            shutil.copyfile(examples / f"{name}.svg.txt", inp / f"{name}.svg")
        if workflow(["prepare", "--input", str(inp), "--work", str(work), "--out", str(out)]) != 0:
            return 1
        if workflow(["unify", "--input", str(inp), "--work", str(work), "--out", str(out)]) != 0:
            return 1
        valid_rc = workflow(["validate", "--input", str(inp), "--out", str(out)])
        audit = read_json(out / "series_audit.json")
        roots = [ET.parse(out / f"figure_{letter}.svg").getroot() for letter in ("a", "b")]
        fonts = [{el.attrib.get("font-family") for el in root.iter() if el.tag.endswith("text")} for root in roots]
        texts = [["".join(el.itertext()) for el in root.iter() if el.tag.endswith("text")] for root in roots]
        negative_in = base / "negative_input"
        negative_in.mkdir()
        write_json(negative_in / "case.json", {"case_id": "no-svg-negative", "synthetic_demo": True})
        negative_rc = workflow(["unify", "--input", str(negative_in), "--work", str(base / "nw"), "--out", str(base / "no")])
        negative_result = read_json(base / "no" / "result.json")
        metrics = {
            "synthetic_demo": True, "figures_generated": len(audit["figures"]),
            "structure_pass": audit["all_structure_checks_pass"], "validation_exit": valid_rc,
            "fonts_unified": fonts == [{"DejaVu Sans"}, {"DejaVu Sans"}],
            "scientific_text_preserved": texts == [["Control", "Catalyst A"], ["Control", "Catalyst A"]],
            "previews_rendered": all(r["render"]["rendered"] for r in audit["figures"]),
            "renderers": [r["render"].get("renderer") for r in audit["figures"]],
            "no_svg_negative_exit": negative_rc,
            "no_svg_honestly_failed": negative_rc == 2 and negative_result["status"] == "failed",
        }
        metrics["passed"] = all(metrics[k] for k in ("structure_pass", "fonts_unified", "scientific_text_preserved", "previews_rendered", "no_svg_honestly_failed")) and valid_rc == 0
        for name in ("result.json", "style_config.json", "asset_mapping.json", "validation.json"):
            shutil.copyfile(out / name, results / name)
        write_json(results / "series_audit.json", audit)
        write_json(results / "metrics.json", metrics)
        write_json(results / "negative_controls.json", {"passed": metrics["no_svg_honestly_failed"], "missing_svg_exit": negative_rc})
    write_text(ROOT / "execution" / "run.txt", "Two synthetic SVGs were actually rewritten, rendered when available, and checked for exact text/geometry preservation.\n")
    print(json.dumps(metrics, ensure_ascii=False))
    return 0 if metrics["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
