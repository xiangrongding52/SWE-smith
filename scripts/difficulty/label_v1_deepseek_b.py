#!/usr/bin/env python3
"""Label the frozen V1 Annotator-B packet with isolated DeepSeek Flash calls."""

from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path

from swesmith.difficulty.v1 import materialize_annotations
from swesmith.difficulty.v1_deepseek import PROMPT_VERSION, label_row_http
from swesmith.pipeline.paths import PROJECT_ROOT


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--packet",
        type=Path,
        default=PROJECT_ROOT / "data/difficulty/v1/blind_annotator_b.jsonl",
    )
    parser.add_argument(
        "--raw-output",
        type=Path,
        default=PROJECT_ROOT / "data/difficulty/v1/deepseek_b_raw.jsonl",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=PROJECT_ROOT / "data/difficulty/v1/deepseek_annotator_b.completed.jsonl",
    )
    parser.add_argument(
        "--model", default=os.environ.get("DIFFICULTY_B_MODEL", "deepseek/deepseek-v4-flash")
    )
    parser.add_argument(
        "--api-base",
        default=os.environ.get("DEEPSEEK_API_BASE", "https://api.deepseek.com"),
    )
    parser.add_argument(
        "--api-key-file",
        type=Path,
        default=PROJECT_ROOT / "deepseekapi.env",
        help="File containing only the DeepSeek API key; never copied into outputs.",
    )
    parser.add_argument("--limit", type=int)
    parser.add_argument("--retries", type=int, default=3)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    rows = read_jsonl(args.packet)
    existing_rows = read_jsonl(args.raw_output) if args.raw_output.exists() else []
    existing = {row["instance_id"]: row for row in existing_rows if row.get("annotation")}
    pending = [row for row in rows if row["instance_id"] not in existing]
    if args.limit is not None:
        pending = pending[: args.limit]
    args.raw_output.parent.mkdir(parents=True, exist_ok=True)
    key = os.environ.get("DEEPSEEK_API_KEY")
    if not key and args.api_key_file.exists():
        key = args.api_key_file.read_text().strip()
    if not key:
        raise RuntimeError("Set DEEPSEEK_API_KEY or provide --api-key-file")
    with args.raw_output.open("a", encoding="utf-8") as handle:
        for index, row in enumerate(pending, 1):
            last_error = None
            for attempt in range(1, args.retries + 1):
                try:
                    annotation, metadata = label_row_http(
                        row,
                        model=args.model,
                        api_base=args.api_base,
                        api_key=key,
                    )
                    record = {
                        "instance_id": row["instance_id"],
                        "annotation": annotation,
                        "annotator": "deepseek-v4-flash",
                        "requested_model": args.model,
                        "prompt_version": PROMPT_VERSION,
                        "metadata": metadata,
                    }
                    handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
                    handle.flush()
                    existing[row["instance_id"]] = record
                    print(json.dumps({"completed": index, "instance_id": row["instance_id"]}))
                    break
                except Exception as exc:  # noqa: BLE001
                    last_error = exc
                    if attempt < args.retries:
                        time.sleep(attempt * 2)
            else:
                raise RuntimeError(f"Failed {row['instance_id']}: {last_error}") from last_error

    if len(existing) == len(rows):
        annotations = {instance_id: record["annotation"] for instance_id, record in existing.items()}
        completed = materialize_annotations(rows, annotations)
        args.output.write_text(
            "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in completed)
        )
        print(json.dumps({"status": "complete", "rows": len(completed), "output": str(args.output)}))
    else:
        print(json.dumps({"status": "partial", "completed": len(existing), "total": len(rows)}))


if __name__ == "__main__":
    main()
