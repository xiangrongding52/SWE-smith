#!/usr/bin/env python3
"""Build trajectory task instances from the currently validated harness bugs.

Only candidates with non-empty FAIL_TO_PASS and PASS_TO_PASS reports are
included. The output paths are intentionally separate from the historical
1007-instance dataset.
"""

from __future__ import annotations

import json
from pathlib import Path

from swesmith.profiles import registry

ROOT = Path(__file__).resolve().parents[2]
BUG_DIR = ROOT / "logs/bug_gen"
VALIDATION_DIR = ROOT / "logs/run_validation"
OUT_JSONL = ROOT / "logs/task_insts/current_valid_bugs.jsonl"
OUT_TASKS = ROOT / "logs/task_insts/current_valid_tasks.json"
ISSUES = ROOT / "logs/task_insts/current_valid_issues.jsonl"


def main() -> None:
    issues = {}
    if ISSUES.exists():
        for line in ISSUES.read_text().splitlines():
            if line.strip():
                row = json.loads(line)
                issues[row["instance_id"]] = row.get("problem_statement", "")
    metadata = {}
    for patch_file in sorted(BUG_DIR.glob("*_lm_hook_patches.json")):
        try:
            items = json.loads(patch_file.read_text())
        except (OSError, json.JSONDecodeError):
            continue
        for item in items:
            if item.get("instance_id"):
                metadata[item["instance_id"]] = item

    rows = []
    for repo_dir in sorted(VALIDATION_DIR.iterdir()):
        if not repo_dir.is_dir() or "__" not in repo_dir.name:
            continue
        for report_path in sorted(repo_dir.glob("*/report.json")):
            report = json.loads(report_path.read_text())
            fail_to_pass = report.get("FAIL_TO_PASS", [])
            pass_to_pass = report.get("PASS_TO_PASS", [])
            if not fail_to_pass or not pass_to_pass:
                continue
            instance_id = report_path.parent.name
            item = metadata.get(instance_id)
            if not item:
                continue
            patch_path = report_path.parent / "patch.diff"
            patch = patch_path.read_text() if patch_path.exists() else item.get("patch", "")
            profile = registry.get(repo_dir.name)
            rows.append(
                {
                    "instance_id": instance_id,
                    "repo": f"xiangrongding52/{repo_dir.name}",
                    "image_name": profile.image_name,
                    "patch": patch,
                    "FAIL_TO_PASS": fail_to_pass,
                    "PASS_TO_PASS": pass_to_pass,
                    "hook_category": item.get("hook_category"),
                    "hook_semantics": item.get("hook_semantics"),
                    "strategy": item.get("strategy"),
                    "candidate": item.get("candidate"),
                    "bug_explanation": item.get("explanation", ""),
                    "generation_cost": item.get("cost"),
                    "problem_statement": issues.get(instance_id, ""),
                }
            )

    rows.sort(key=lambda row: row["instance_id"])
    OUT_JSONL.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSONL.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows))
    OUT_TASKS.write_text(json.dumps(rows, ensure_ascii=False, indent=2))
    print(f"wrote {len(rows)} valid tasks -> {OUT_TASKS}")


if __name__ == "__main__":
    main()
