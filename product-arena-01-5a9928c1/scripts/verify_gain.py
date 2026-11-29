#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Return success only when every measured reproduction acceptance gate passes."""
import json
import os
import sys


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(os.path.dirname(here), "execution", "results", "metrics.json")
    with open(path, encoding="utf-8") as handle:
        metrics = json.load(handle)
    accepted = all(metrics["acceptance"].values())
    print(json.dumps({"accepted": accepted, "acceptance": metrics["acceptance"],
                      "controlled": metrics["controlled"]["checks_passed"],
                      "controlled_total": metrics["controlled"]["checks_total"],
                      "negative_controls": metrics["controlled"]["negative_controls_passed"],
                      "negative_total": metrics["controlled"]["negative_controls_total"]}, ensure_ascii=False))
    return 0 if accepted else 1


if __name__ == "__main__":
    sys.exit(main())
