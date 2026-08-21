"""Build the small, human-labelled V1 difficulty-judgability pilot."""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from pathlib import Path

from swesmith.difficulty.v0 import read_tasks, sha256_file


SCHEMA_VERSION = "swesmith-difficulty-pilot-v1"
ALLOWED_DIFFICULTIES = {"simple", "medium", "hard", "cannot_judge"}
ALLOWED_SCOPES = {
    "single_entity",
    "single_file",
    "single_module",
    "cross_module",
    "cannot_judge",
}
ALLOWED_REASONING_TYPES = {
    "control_flow",
    "data_flow",
    "state_lifecycle",
    "error_handling",
    "async_concurrency",
    "api_contract",
    "tool_protocol",
    "context_management",
    "cannot_judge",
}
ALLOWED_LEVELS = {"low", "medium", "high", "cannot_judge"}


def _stable_key(value: str, salt: str) -> str:
    return hashlib.sha256(f"difficulty-v1:{salt}:{value}".encode()).hexdigest()


def _task_id(task: dict) -> str:
    value = task.get("instance_id")
    if not isinstance(value, str) or not value:
        raise ValueError("Every pilot task must have a non-empty instance_id")
    return value


def _repo(task: dict) -> str:
    return str(task.get("repo") or "<missing>")


def _hook(task: dict) -> str:
    return str(task.get("hook_category") or "<missing>")


def select_current(tasks: list[dict], count: int = 32) -> list[dict]:
    """Select two tasks per repo when possible, preferring distinct hooks."""
    by_repo: dict[str, list[dict]] = defaultdict(list)
    for task in tasks:
        by_repo[_repo(task)].append(task)
    selected: list[dict] = []
    used: set[str] = set()
    for repo in sorted(by_repo):
        candidates = sorted(by_repo[repo], key=lambda row: _stable_key(_task_id(row), "current"))
        first = candidates[0]
        selected.append(first)
        used.add(_task_id(first))
        different_hook = [row for row in candidates[1:] if _hook(row) != _hook(first)]
        second = different_hook[0] if different_hook else (candidates[1] if len(candidates) > 1 else None)
        if second is not None:
            selected.append(second)
            used.add(_task_id(second))
    for task in sorted(tasks, key=lambda row: _stable_key(_task_id(row), "current-fill")):
        if len(selected) >= count:
            break
        if _task_id(task) not in used:
            selected.append(task)
            used.add(_task_id(task))
    if len(selected) < count:
        raise ValueError(f"Need {count} current tasks, found only {len(selected)}")
    return selected[:count]


def select_historical_degraded(tasks: list[dict], count: int = 8) -> list[dict]:
    """Select historical rows that genuinely lack candidate/explanation metadata."""
    eligible = [
        task
        for task in tasks
        if not task.get("candidate")
        and not (task.get("bug_explanation") or task.get("explanation"))
        and task.get("problem_statement")
        and task.get("patch")
    ]
    by_repo: dict[str, list[dict]] = defaultdict(list)
    for task in eligible:
        by_repo[_repo(task)].append(task)
    selected = [
        min(rows, key=lambda row: _stable_key(_task_id(row), "historical"))
        for _, rows in sorted(by_repo.items())
    ]
    selected = sorted(selected, key=lambda row: _stable_key(_task_id(row), "historical-order"))
    if len(selected) < count:
        used = {_task_id(task) for task in selected}
        selected.extend(
            task
            for task in sorted(eligible, key=lambda row: _stable_key(_task_id(row), "historical-fill"))
            if _task_id(task) not in used
        )
    if len(selected) < count:
        raise ValueError(f"Need {count} degraded historical tasks, found only {len(selected)}")
    return selected[:count]


def _annotation_template() -> dict:
    return {
        "difficulty": None,
        "localization_scope": None,
        "reasoning_types": [],
        "issue_clarity": None,
        "regression_risk": None,
        "confidence": None,
        "evidence": "",
        "uncertainty": "",
    }


def make_pilot_row(task: dict, *, cohort: str) -> dict:
    forbidden = {"resolved", "traj_id", "roll", "messages", "model"}
    leaked = sorted(forbidden & set(task))
    if leaked:
        raise ValueError(f"Outcome/trajectory fields leaked into task {_task_id(task)}: {leaked}")
    candidate = task.get("candidate") if isinstance(task.get("candidate"), dict) else {}
    return {
        "schema_version": SCHEMA_VERSION,
        "cohort": cohort,
        "instance_id": _task_id(task),
        "repo": task.get("repo"),
        "hook_category": task.get("hook_category"),
        "solver_visible": {
            "problem_statement": task.get("problem_statement"),
            "FAIL_TO_PASS": task.get("FAIL_TO_PASS"),
            "PASS_TO_PASS_count": len(task.get("PASS_TO_PASS") or []),
            "PASS_TO_PASS_preview": (task.get("PASS_TO_PASS") or [])[:10],
        },
        "audit_evidence": {
            "bug_patch": task.get("patch"),
            "bug_explanation": task.get("bug_explanation") or task.get("explanation"),
            "candidate_file": candidate.get("file_path"),
            "candidate_entity": candidate.get("name"),
            "hook_semantics": task.get("hook_semantics"),
            "strategy": task.get("strategy"),
        },
        "annotation": _annotation_template(),
    }


def validate_annotation(annotation: dict, *, allow_blank: bool = False) -> None:
    if allow_blank and annotation == _annotation_template():
        return
    if annotation.get("difficulty") not in ALLOWED_DIFFICULTIES:
        raise ValueError("invalid difficulty")
    if annotation.get("localization_scope") not in ALLOWED_SCOPES:
        raise ValueError("invalid localization_scope")
    reasoning = annotation.get("reasoning_types")
    if not isinstance(reasoning, list) or not reasoning or not set(reasoning) <= ALLOWED_REASONING_TYPES:
        raise ValueError("invalid reasoning_types")
    if annotation.get("issue_clarity") not in ALLOWED_LEVELS:
        raise ValueError("invalid issue_clarity")
    if annotation.get("regression_risk") not in ALLOWED_LEVELS:
        raise ValueError("invalid regression_risk")
    confidence = annotation.get("confidence")
    if not isinstance(confidence, (int, float)) or isinstance(confidence, bool) or not 0 <= confidence <= 1:
        raise ValueError("invalid confidence")
    if not str(annotation.get("evidence") or "").strip():
        raise ValueError("evidence is required")


def materialize_annotations(rows: list[dict], annotations: dict[str, dict]) -> list[dict]:
    """Merge a complete annotation map into a frozen blind packet."""
    row_ids = [_task_id(row) for row in rows]
    if len(row_ids) != len(set(row_ids)):
        raise ValueError("blind packet contains duplicate instance IDs")
    if set(row_ids) != set(annotations):
        missing = sorted(set(row_ids) - set(annotations))
        unknown = sorted(set(annotations) - set(row_ids))
        raise ValueError(f"annotation IDs do not match packet; missing={missing}, unknown={unknown}")
    result = []
    for row in rows:
        annotation = annotations[_task_id(row)]
        validate_annotation(annotation)
        updated = dict(row)
        updated["annotation"] = annotation
        result.append(updated)
    return result


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows)
    )


def _write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def build_v1_pilot(current_path: Path, historical_path: Path, output_dir: Path) -> dict:
    current = select_current(read_tasks(current_path))
    historical = select_historical_degraded(read_tasks(historical_path))
    current_rows = [make_pilot_row(task, cohort="current_enriched") for task in current]
    historical_rows = [make_pilot_row(task, cohort="historical_degraded") for task in historical]

    discussion = sorted(current_rows, key=lambda row: _stable_key(row["instance_id"], "discussion"))[:8]
    discussion_ids = {row["instance_id"] for row in discussion}
    blind = [row for row in current_rows if row["instance_id"] not in discussion_ids] + historical_rows
    blind_a = sorted(blind, key=lambda row: _stable_key(row["instance_id"], "annotator-a"))
    blind_b = sorted(blind, key=lambda row: _stable_key(row["instance_id"], "annotator-b"))

    paths = {
        "discussion": output_dir / "discussion_8.jsonl",
        "annotator_a": output_dir / "blind_annotator_a.jsonl",
        "annotator_b": output_dir / "blind_annotator_b.jsonl",
    }
    _write_jsonl(paths["discussion"], discussion)
    _write_jsonl(paths["annotator_a"], blind_a)
    _write_jsonl(paths["annotator_b"], blind_b)
    metadata = {
        "schema_version": SCHEMA_VERSION,
        "status": "annotation_pending",
        "inputs": {
            "current": {"path": str(current_path), "sha256": sha256_file(current_path)},
            "historical": {"path": str(historical_path), "sha256": sha256_file(historical_path)},
        },
        "counts": {
            "current_selected": len(current_rows),
            "discussion": len(discussion),
            "current_blind": len(current_rows) - len(discussion),
            "historical_degraded_blind": len(historical_rows),
            "per_annotator": len(blind),
        },
        "files": {
            name: {"path": str(path), "sha256": sha256_file(path)} for name, path in paths.items()
        },
    }
    _write_json(output_dir / "pilot_v1.metadata.json", metadata)
    return metadata
