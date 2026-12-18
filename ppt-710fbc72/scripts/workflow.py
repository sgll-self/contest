"""Academic PPT template and batch-format adaptation workflow."""
from __future__ import annotations

import argparse
from pathlib import Path

from deck_core import dispatch


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Real master/layout academic PPT template adaptation")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("prepare", "build", "render", "validate"):
        p = sub.add_parser(name)
        p.add_argument("--input", type=Path, default=Path("/input"))
        p.add_argument("--work", type=Path, default=Path("/app/work"))
        p.add_argument("--out", type=Path, default=Path("/app/output"))
        if name == "build":
            p.add_argument("--plan", type=Path, default=None)
    return dispatch("template", parser.parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())
