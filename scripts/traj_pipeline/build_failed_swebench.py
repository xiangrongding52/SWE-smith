#!/usr/bin/env python3
"""Build a SWE-bench-style dataset from trajectory-unresolved instances.

The trajectory pipeline records the instances solved by the repair agent in
``logs/traj_pipeline/progress.json``.  The remaining instances are still
valid synthetic bugs; this script packages those failures for subsequent
benchmarking or training.

This is intentionally SWE-bench *style* data.  SWE-smith uses pre-existing
tests as FAIL_TO_PASS/PASS_TO_PASS rather than a pull-request test patch, so
``test_patch`` is an empty string and the custom evaluator remains the source
of truth for validation.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from swesmith.profiles import registry


ROOT = Path(__file__).resolve().parents[2]


def read_jsonl(path: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    if not path.exists():
        return result
    for line in path.read_text().splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if row.get("instance_id") and row.get("problem_statement"):
            result[row["instance_id"]] = row["problem_statement"]
    return result


def build(progress_path: Path, task_dir: Path, issues_path: Path) -> list[dict]:
    progress = json.loads(progress_path.read_text())
    issues = read_jsonl(issues_path)
    output: list[dict] = []
    missing_issues: list[str] = []

    for repo_name, state in progress.items():
        if not state.get("done"):
            continue
        task_path = task_dir / f"{repo_name}.json"
        if not task_path.exists():
            raise FileNotFoundError(f"missing task file: {task_path}")
        tasks = json.loads(task_path.read_text())
        resolved = set(state.get("resolved_ids", []))
        for task in tasks:
            instance_id = task["instance_id"]
            if instance_id in resolved:
                continue
            problem = issues.get(instance_id, "")
            if not problem:
                missing_issues.append(instance_id)
                continue
            profile = registry.get_from_inst(task)
            row = dict(task)
            row.update(
                {
                    "base_commit": profile.commit,
                    "version": profile.commit,
                    "test_patch": "",
                    "problem_statement": problem,
                    "swebench_format": "swesmith_swebench_style",
                    "trajectory_status": "unresolved",
                }
            )
            output.append(row)

    if missing_issues:
        sample = ", ".join(missing_issues[:5])
        raise RuntimeError(
            f"{len(missing_issues)} unresolved instances have no issue statement; "
            f"examples: {sample}"
        )
    output.sort(key=lambda row: row["instance_id"])
    return output


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--progress",
        type=Path,
        default=ROOT / "logs/traj_pipeline/progress.json",
    )
    parser.add_argument(
        "--task-dir", type=Path, default=ROOT / "logs/task_insts"
    )
    parser.add_argument(
        "--issues",
        type=Path,
        default=ROOT / "logs/task_insts/current_valid_issues.jsonl",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=ROOT / "logs/task_insts/failed_trajectory_swebench.json",
    )
    parser.add_argument(
        "--out-jsonl",
        type=Path,
        default=ROOT / "logs/task_insts/failed_trajectory_swebench.jsonl",
    )
    args = parser.parse_args()
    rows = build(args.progress, args.task_dir, args.issues)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n")
    args.out_jsonl.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    )
    print(f"wrote {len(rows)} unresolved instances")
    print(f"json={args.out}")
    print(f"jsonl={args.out_jsonl}")


if __name__ == "__main__":
    main()
