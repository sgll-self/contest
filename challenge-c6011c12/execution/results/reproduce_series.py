"""Recreate the scientific SVG series from inputs and the resolved style."""
import argparse
import json
import os
from pathlib import Path
import runpy
import shutil
import sys

TAIL = json.loads(r'["unify"]')
parser = argparse.ArgumentParser()
parser.add_argument("--input", default="/input")
parser.add_argument("--work", default="/app/work")
parser.add_argument("--out", default="/app/output")
args = parser.parse_args()
roots = [Path(os.environ["SKILL_ROOT"]) if os.environ.get("SKILL_ROOT") else None, Path("/skills/weekly-skill"), Path(__file__).resolve().parents[2]]
entry = next((root / "scripts" / "workflow.py" for root in roots if root is not None and (root / "scripts" / "workflow.py").is_file()), None)
if entry is None:
    raise SystemExit("Set SKILL_ROOT to the installed weekly-skill directory.")
source_generated = Path(__file__).resolve().parent / "replay_generated"
if source_generated.is_dir():
    target_generated = Path(args.work) / "generated"
    target_generated.mkdir(parents=True, exist_ok=True)
    for svg in source_generated.glob("*.svg"):
        shutil.copy2(svg, target_generated / svg.name)
sys.argv = [str(entry)] + TAIL + ["--input", args.input, "--work", args.work, "--out", args.out, "--style", str(Path(__file__).resolve().with_name("style_config.json"))]
runpy.run_path(str(entry), run_name="__main__")
