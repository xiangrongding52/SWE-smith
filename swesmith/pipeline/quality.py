"""Final task and SFT quality reporting."""

import json
from collections import Counter
from pathlib import Path


def build_quality_report(tasks: list[dict], sft_dir: Path, language: str) -> dict:
    task_ids = [task["instance_id"] for task in tasks]
    task_id_set = set(task_ids)
    task_repos = {task["repo"].split("/")[-1] for task in tasks}
    sft_files = sorted(
        path
        for path in sft_dir.glob("*/*.jsonl")
        if path.parent.name.split("__roll", 1)[0] in task_repos
    )
    total = resolved = invalid_messages = duplicate_traj_ids = 0
    empty_sft_files = trajectories_without_instance_id = 0
    trajectories_without_traj_id = trajectories_for_unknown_tasks = 0
    invalid_resolved_labels = 0
    seen_traj_ids: set[str] = set()
    seen_instance_ids: set[str] = set()
    resolved_instance_ids: set[str] = set()
    by_repo: Counter[str] = Counter()

    for path in sft_files:
        lines = [line for line in path.read_text().splitlines() if line.strip()]
        empty_sft_files += not lines
        for line in lines:
            sample = json.loads(line)
            total += 1
            resolved_label = sample.get("resolved")
            invalid_resolved_labels += not isinstance(resolved_label, bool)
            resolved += resolved_label is True
            if instance_id := sample.get("instance_id"):
                seen_instance_ids.add(instance_id)
                trajectories_for_unknown_tasks += instance_id not in task_id_set
                if resolved_label is True:
                    resolved_instance_ids.add(instance_id)
            else:
                trajectories_without_instance_id += 1
            messages = sample.get("messages")
            if not isinstance(messages, list) or not messages or any(
                not isinstance(message, dict) or not message for message in messages
            ):
                invalid_messages += 1
            trajectory_id = sample.get("traj_id")
            if trajectory_id:
                duplicate_traj_ids += trajectory_id in seen_traj_ids
                seen_traj_ids.add(trajectory_id)
            else:
                trajectories_without_traj_id += 1
            by_repo[path.parent.name.split("__roll", 1)[0]] += 1

    return {
        "language": language,
        "tasks": len(tasks),
        "duplicate_task_ids": len(task_ids) - len(set(task_ids)),
        "tasks_without_problem_statement": sum(
            not bool(task.get("problem_statement")) for task in tasks
        ),
        "tasks_without_fail_to_pass": sum(
            not bool(task.get("FAIL_TO_PASS")) for task in tasks
        ),
        "tasks_without_pass_to_pass": sum(
            not bool(task.get("PASS_TO_PASS")) for task in tasks
        ),
        "sft_files": len(sft_files),
        "empty_sft_files": empty_sft_files,
        "trajectories": total,
        "resolved_trajectories": resolved,
        "unresolved_trajectories": total - resolved,
        "unique_trajectory_tasks": len(seen_instance_ids),
        "unique_resolved_tasks": len(resolved_instance_ids),
        "tasks_without_trajectory": len(task_id_set - seen_instance_ids),
        "trajectories_without_instance_id": trajectories_without_instance_id,
        "trajectories_without_traj_id": trajectories_without_traj_id,
        "trajectories_for_unknown_tasks": trajectories_for_unknown_tasks,
        "invalid_resolved_labels": invalid_resolved_labels,
        "invalid_messages": invalid_messages,
        "duplicate_trajectory_ids": duplicate_traj_ids,
        "trajectories_by_repo": dict(sorted(by_repo.items())),
    }


def assert_quality(report: dict, report_path: Path) -> None:
    failures = (
        report["duplicate_task_ids"],
        report["tasks_without_problem_statement"],
        report["tasks_without_fail_to_pass"],
        report["tasks_without_pass_to_pass"],
        report["empty_sft_files"],
        report["tasks_without_trajectory"],
        report["trajectories_without_instance_id"],
        report["trajectories_without_traj_id"],
        report["trajectories_for_unknown_tasks"],
        report["invalid_resolved_labels"],
        report["invalid_messages"],
        report["duplicate_trajectory_ids"],
    )
    if any(failures):
        raise RuntimeError(f"Dataset quality check failed; see {report_path}")
    if report["tasks"] and not report["trajectories"]:
        raise RuntimeError(f"Dataset contains tasks but no trajectories; see {report_path}")
