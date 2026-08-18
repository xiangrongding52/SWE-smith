"""Verify the restored artifact and print its dataset inventory."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def main() -> None:
    dataset = ROOT / "workspace" / "migration" / "data" / "valid_harness_bugs.jsonl"
    rows = [json.loads(line) for line in dataset.read_text().splitlines()]
    assert len(rows) == 1007, f"expected 1007 valid tasks, got {len(rows)}"
    assert len({row["instance_id"] for row in rows}) == len(rows)
    required = {
        "instance_id",
        "repo",
        "image_name",
        "patch",
        "FAIL_TO_PASS",
        "PASS_TO_PASS",
        "hook_category",
    }
    for row in rows:
        assert required <= row.keys(), row["instance_id"]
        assert row["patch"] and row["FAIL_TO_PASS"]
    by_repo = Counter(row["repo"] for row in rows)
    by_hook = Counter(row["hook_category"] for row in rows)
    print(f"valid_tasks={len(rows)} repos={len(by_repo)}")
    print("by_repo:")
    for key, value in sorted(by_repo.items()):
        print(f"  {key}: {value}")
    print("by_hook:")
    for key, value in sorted(by_hook.items(), key=lambda pair: str(pair[0])):
        print(f"  {key}: {value}")


if __name__ == "__main__":
    main()
