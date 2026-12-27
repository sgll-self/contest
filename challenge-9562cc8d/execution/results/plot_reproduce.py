"""Re-run the recorded figure specification against the original data."""
import argparse
import json
import os
from pathlib import Path
import runpy
import sys

TAIL = json.loads(r'["--source", "viz_groups.csv", "--chart-type", "box_jitter", "--group-col", "treatment", "--y-col", "yield_mg"]')
parser = argparse.ArgumentParser()
parser.add_argument("--input", default="/input")
parser.add_argument("--work", default="/app/work")
parser.add_argument("--out", default="/app/output")
args = parser.parse_args()
roots = [Path(os.environ["SKILL_ROOT"]) if os.environ.get("SKILL_ROOT") else None, Path("/skills/weekly-skill"), Path(__file__).resolve().parents[2]]
entry = next((root / "scripts" / "workflow.py" for root in roots if root is not None and (root / "scripts" / "workflow.py").is_file()), None)
if entry is None:
    raise SystemExit("Set SKILL_ROOT to the installed weekly-skill directory.")
sys.argv = [str(entry), "plot", "--input", args.input, "--work", args.work, "--out", args.out] + TAIL
runpy.run_path(str(entry), run_name="__main__")
