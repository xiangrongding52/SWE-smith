"""Task-instance loading and aggregation helpers."""

import json
from pathlib import Path


def load_json(path: Path) -> list[dict]:
    return json.loads(path.read_text())


def is_rollout_ready(task: dict) -> bool:
    """Return whether a task has the fields required for Teacher rollout."""
    return bool(
        task.get("instance_id")
        and task.get("problem_statement")
        and task.get("FAIL_TO_PASS")
        and task.get("PASS_TO_PASS")
    )


def collect_rollout_tasks(task_dir: Path) -> list[dict]:
    """Collect and deduplicate issue-enriched, test-valid task instances."""
    tasks: dict[str, dict] = {}
    for path in sorted(task_dir.rglob("*__ig_llm.json")):
        for task in load_json(path):
            if not is_rollout_ready(task):
                continue
            instance_id = task["instance_id"]
            tasks[instance_id] = task
    return sorted(tasks.values(), key=lambda item: item["instance_id"])


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2))
