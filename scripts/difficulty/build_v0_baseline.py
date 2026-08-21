#!/usr/bin/env python3
"""Build the approved V0 difficulty-audit facts; do not assign difficulty labels."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from swesmith.difficulty.v0 import build_v0_artifacts
from swesmith.pipeline.paths import PROJECT_ROOT


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--historical",
        type=Path,
        default=PROJECT_ROOT / "logs/task_insts/scale_all.json",
    )
    parser.add_argument(
        "--current",
        type=Path,
        default=PROJECT_ROOT / "logs/task_insts/current_valid_tasks.json",
    )
    parser.add_argument(
        "--output-root",
        type=Path,
        default=PROJECT_ROOT / "logs/difficulty",
    )
    parser.add_argument("--language", default="python")
    parser.add_argument("--sample-limit", type=int, default=60)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.sample_limit < 1:
        raise SystemExit("--sample-limit must be positive")
    manifest = build_v0_artifacts(
        {
            "historical_1007": (args.historical, args.language),
            "current_valid_1272": (args.current, args.language),
        },
        args.output_root,
        sample_limit=args.sample_limit,
    )
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
