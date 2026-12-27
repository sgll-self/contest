"""Reproduce synthetic two-figure SVG unification and structure controls."""
from __future__ import annotations

import json
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from common_case import read_json, write_json, write_text  # noqa: E402
from workflow import main as workflow  # noqa: E402
from series_core import semantic_signature  # noqa: E402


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

        css_in, css_work, css_out = base / "css_input", base / "css_work", base / "css_output"
        css_in.mkdir()
        write_json(css_in / "case.json", {"case_id": "css-generated-replacement", "synthetic_demo": True, "figures": ["target.svg"], "assets": {"molecule": "asset-7", "stage": "baseline"}})
        write_json(css_in / "style_config.json", {"font_family": "DejaVu Sans", "color_map": {"#0072B2": "#009E73", "rgb(34, 34, 34)": "#000000", "#fff": "#111111"}})
        target_svg = '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 180" width="320" height="180"><style>.stage{fill:#0072B2;stroke:rgb(34, 34, 34);} .note{fill:#fff;}</style><g id="panel" transform="translate(0 0)"><rect id="stage" class="stage" x="30" y="35" width="100" height="70"/><line id="relation" x1="130" y1="70" x2="186" y2="70" stroke="rgb(34, 34, 34)" marker-end="url(#arrow)"/><text id="label" class="note" x="80" y="75">Control</text></g></svg>'''
        (css_in / "target.svg").write_text(target_svg, encoding="utf-8")
        reference_text = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><text x="1" y="5">DO NOT EDIT</text></svg>'
        (css_in / "reference.svg").write_text(reference_text, encoding="utf-8")
        workflow(["prepare", "--input", str(css_in), "--work", str(css_work), "--out", str(css_out)])
        generated = css_work / "generated"
        generated.mkdir(parents=True)
        (generated / "target.svg").write_text(target_svg, encoding="utf-8")
        css_rc = workflow(["unify", "--input", str(css_in), "--work", str(css_work), "--out", str(css_out)])
        css_validate = workflow(["validate", "--input", str(css_in), "--work", str(css_work), "--out", str(css_out)])
        css_audit = read_json(css_out / "series_audit.json")
        css_text = (css_out / "target.svg").read_text(encoding="utf-8")
        css_mapping = read_json(css_out / "asset_mapping.json")
        css_checks = {
            "build_and_validate": css_rc == 0 and css_validate == 0,
            "reference_not_modified_or_output": (css_in / "reference.svg").read_text(encoding="utf-8") == reference_text and not (css_out / "reference.svg").exists(),
            "css_and_rgb_colors_mapped": "#009E73" in css_text and "#000000" in css_text and "#111111" in css_text,
            "geometry_group_id_connection_preserved": semantic_signature(ET.fromstring(target_svg)) == semantic_signature(ET.parse(css_out / "target.svg").getroot()),
            "case_asset_mapping_preserved": css_mapping.get("case_declared_mapping") == {"molecule": "asset-7", "stage": "baseline"},
            "preview_aspect_verified": css_audit["all_previews_rendered"] and all(r["render"].get("aspect_preserved") for r in css_audit["figures"]),
        }
        replay_env = os.environ.copy()
        replay_env["SKILL_ROOT"] = str(ROOT)
        replay_dir = base / "replay_output"
        replay = subprocess.run([sys.executable, str(css_out / "reproduce_series.py"), "--input", str(css_in), "--work", str(base / "replay_work"), "--out", str(replay_dir)], env=replay_env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=120)
        replay_ok = replay.returncode == 0 and hashlib.sha256((replay_dir / "target.svg").read_bytes()).hexdigest() == hashlib.sha256((css_out / "target.svg").read_bytes()).hexdigest()
        replay_ok = replay_ok and workflow(["validate", "--input", str(css_in), "--work", str(base / "replay_work"), "--out", str(replay_dir)]) == 0
        tampered = base / "tampered"
        shutil.copytree(css_out, tampered)
        with (tampered / "target.svg").open("a", encoding="utf-8") as fh:
            fh.write("<!--tampered-->")
        tamper_rc = workflow(["validate", "--input", str(css_in), "--work", str(css_work), "--out", str(tampered)])
        css_checks["generated_replacement_replay_identical"] = replay_ok
        css_checks["tampered_svg_rejected"] = tamper_rc == 2 and any("hash mismatch" in error for error in read_json(tampered / "validation.json")["errors"])

        missing_in = base / "missing_required_input"
        missing_in.mkdir()
        write_json(missing_in / "case.json", {"case_id": "missing-required", "synthetic_demo": True, "figures": ["target.svg", "missing.svg"]})
        (missing_in / "target.svg").write_text(target_svg, encoding="utf-8")
        missing_rc = workflow(["unify", "--input", str(missing_in), "--work", str(base / "missing_work"), "--out", str(base / "missing_output")])
        css_checks["missing_required_figure_fails"] = missing_rc == 2 and read_json(base / "missing_output" / "result.json")["status"] == "failed"

        viewbox_in, viewbox_work, viewbox_out = base / "viewbox_input", base / "viewbox_work", base / "viewbox_output"
        viewbox_in.mkdir()
        write_json(viewbox_in / "case.json", {"case_id": "viewbox-only-canvas", "synthetic_demo": True, "figures": ["viewbox.svg"]})
        write_json(viewbox_in / "style_config.json", {"font_family": "DejaVu Sans", "color_map": {"#fff": "#ffffff", "#000": "#000"}})
        viewbox_svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 360"><rect width="640" height="360" fill="#fff"/><text x="40" y="80" fill="#000">Series<tspan x="48" y="120">Stable label</tspan></text></svg>'
        (viewbox_in / "viewbox.svg").write_text(viewbox_svg, encoding="utf-8")
        viewbox_build = workflow(["unify", "--input", str(viewbox_in), "--work", str(viewbox_work), "--out", str(viewbox_out)])
        viewbox_validate = workflow(["validate", "--input", str(viewbox_in), "--out", str(viewbox_out)])
        from PIL import Image
        with Image.open(viewbox_out / "viewbox.png") as preview:
            viewbox_size = preview.size
            viewbox_dpi = preview.info.get("dpi")
        viewbox_record = read_json(viewbox_out / "series_audit.json")["figures"][0]
        css_checks["viewbox_only_preview_preserves_canvas"] = viewbox_build == 0 and viewbox_validate == 0 and viewbox_size == (1067, 600) and viewbox_record["render"]["aspect_preserved"] and bool(viewbox_dpi) and all(abs(value - 160) < 0.1 for value in viewbox_dpi)
        css_checks["equivalent_identity_color_maps_are_noops"] = viewbox_record["audit"]["all_declared_color_mappings_applied"] and not viewbox_record["audit"]["remaining_mapped_old_colors"]
        viewbox_tampered = base / "viewbox_tampered"
        shutil.copytree(viewbox_out, viewbox_tampered)
        tampered_text = (viewbox_tampered / "viewbox.svg").read_text(encoding="utf-8").replace('x="48"', 'x="49"')
        (viewbox_tampered / "viewbox.svg").write_text(tampered_text, encoding="utf-8")
        tspan_tamper_rc = workflow(["validate", "--input", str(viewbox_in), "--out", str(viewbox_tampered)])
        tspan_errors = read_json(viewbox_tampered / "validation.json")["errors"]
        css_checks["tspan_position_tamper_detected"] = tspan_tamper_rc == 2 and any("signature mismatch" in error for error in tspan_errors)
        metrics = {
            "synthetic_demo": True, "figures_generated": len(audit["figures"]),
            "structure_pass": audit["all_structure_checks_pass"], "validation_exit": valid_rc,
            "fonts_unified": fonts == [{"DejaVu Sans"}, {"DejaVu Sans"}],
            "scientific_text_preserved": texts == [["Control", "Catalyst A"], ["Control", "Catalyst A"]],
            "previews_rendered": all(r["render"]["rendered"] for r in audit["figures"]),
            "renderers": [r["render"].get("renderer") for r in audit["figures"]],
            "no_svg_negative_exit": negative_rc,
            "no_svg_honestly_failed": negative_rc == 2 and negative_result["status"] == "failed",
            "css_scope_replay_and_tamper_checks": all(css_checks.values()),
        }
        metrics["passed"] = all(metrics[k] for k in ("structure_pass", "fonts_unified", "scientific_text_preserved", "previews_rendered", "no_svg_honestly_failed", "css_scope_replay_and_tamper_checks")) and valid_rc == 0
        for name in ("result.json", "style_config.json", "asset_mapping.json", "validation.json", "series_manifest.json", "reproduce_series.py"):
            shutil.copyfile(out / name, results / name)
        write_json(results / "series_audit.json", audit)
        write_json(results / "metrics.json", metrics)
        write_json(results / "negative_controls.json", {"passed": metrics["no_svg_honestly_failed"] and css_checks["tampered_svg_rejected"] and css_checks["missing_required_figure_fails"] and css_checks["tspan_position_tamper_detected"], "missing_svg_exit": negative_rc, "missing_required_exit": missing_rc, "tampered_validate_exit": tamper_rc, "tspan_tamper_validate_exit": tspan_tamper_rc})
        write_json(results / "edge_case_checks.json", {"passed": all(css_checks.values()), "checks": css_checks})
    write_text(ROOT / "execution" / "run.txt", "Two synthetic SVGs were actually rewritten, rendered when available, and checked for exact text/geometry preservation.\n")
    print(json.dumps({"metrics": metrics, "edge_case_checks": css_checks}, ensure_ascii=False))
    return 0 if metrics["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
