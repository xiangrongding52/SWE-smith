#!/usr/bin/env python3
"""Build the approved V1 human-judgability pilot without assigning labels."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from swesmith.difficulty.v1 import build_v1_pilot
from swesmith.pipeline.paths import PROJECT_ROOT


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--current", type=Path, default=PROJECT_ROOT / "logs/task_insts/current_valid_tasks.json"
    )
    parser.add_argument(
        "--historical", type=Path, default=PROJECT_ROOT / "logs/task_insts/scale_all.json"
    )
    parser.add_argument(
        "--output-dir", type=Path, default=PROJECT_ROOT / "data/difficulty/v1"
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    print(
        json.dumps(
            build_v1_pilot(args.current, args.historical, args.output_dir),
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
