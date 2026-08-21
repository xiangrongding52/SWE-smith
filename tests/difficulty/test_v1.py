import json
from pathlib import Path

import pytest

from swesmith.difficulty.v1 import (
    build_v1_pilot,
    make_pilot_row,
    materialize_annotations,
    select_current,
    select_historical_degraded,
    validate_annotation,
)


def task(index: int, *, repo: int = 0, enriched: bool = True) -> dict:
    row = {
        "instance_id": f"task-{index}",
        "repo": f"mirror/repo-{repo}",
        "patch": "diff --git a/a.py b/a.py\n--- a/a.py\n+++ b/a.py\n@@ -1 +1 @@\n-a=1\n+a=2\n",
        "FAIL_TO_PASS": ["tests/test_a.py::test_one"],
        "PASS_TO_PASS": ["tests/test_a.py::test_two"],
        "problem_statement": f"Problem {index}",
        "hook_category": ["on_init", "on_post_step", "make_pre_hint"][index % 3],
    }
    if enriched:
        row.update(
            {
                "bug_explanation": "State is incorrect.",
                "candidate": {"file_path": "a.py", "name": "run"},
                "strategy": "llm_hook_on_init",
            }
        )
    return row


def test_current_selection_uses_two_per_repo_and_distinct_hooks():
    tasks = [task(repo * 10 + offset, repo=repo) for repo in range(16) for offset in range(3)]
    selected = select_current(tasks)
    assert len(selected) == 32
    by_repo = {}
    for row in selected:
        by_repo.setdefault(row["repo"], []).append(row)
    assert set(map(len, by_repo.values())) == {2}
    assert all(len({row["hook_category"] for row in rows}) == 2 for rows in by_repo.values())


def test_historical_selection_requires_degraded_metadata():
    tasks = [task(index, repo=index, enriched=False) for index in range(10)]
    tasks.append(task(100, repo=100, enriched=True))
    selected = select_historical_degraded(tasks)
    assert len(selected) == 8
    assert all(not row.get("candidate") and not row.get("bug_explanation") for row in selected)


def test_pilot_row_separates_solver_visible_and_audit_evidence():
    row = make_pilot_row(task(1), cohort="current_enriched")
    assert "patch" not in row["solver_visible"]
    assert row["audit_evidence"]["bug_patch"]
    assert row["annotation"]["difficulty"] is None
    assert "resolved" not in json.dumps(row)


def test_outcome_fields_fail_closed():
    leaked = task(1)
    leaked["resolved"] = True
    with pytest.raises(ValueError, match="leaked"):
        make_pilot_row(leaked, cohort="current_enriched")


def test_annotation_validation_accepts_complete_and_rejects_guessy_blank():
    annotation = {
        "difficulty": "medium",
        "localization_scope": "single_file",
        "reasoning_types": ["state_lifecycle"],
        "issue_clarity": "high",
        "regression_risk": "medium",
        "confidence": 0.8,
        "evidence": "需要追踪同一文件内的跨步骤状态。",
        "uncertainty": "",
    }
    validate_annotation(annotation)
    annotation["evidence"] = ""
    with pytest.raises(ValueError, match="evidence"):
        validate_annotation(annotation)


def test_materialize_annotations_requires_exact_ids():
    row = make_pilot_row(task(1), cohort="current_enriched")
    annotation = {
        "difficulty": "simple",
        "localization_scope": "single_entity",
        "reasoning_types": ["control_flow"],
        "issue_clarity": "high",
        "regression_risk": "low",
        "confidence": 0.9,
        "evidence": "局部条件错误。",
        "uncertainty": "",
    }
    result = materialize_annotations([row], {"task-1": annotation})
    assert result[0]["annotation"] == annotation
    with pytest.raises(ValueError, match="do not match"):
        materialize_annotations([row], {"unknown": annotation})


def test_build_pilot_is_deterministic_and_has_32_plus_8(tmp_path: Path):
    current = [task(repo * 10 + offset, repo=repo) for repo in range(16) for offset in range(3)]
    historical = [task(1000 + index, repo=index, enriched=False) for index in range(13)]
    current_path = tmp_path / "current.json"
    historical_path = tmp_path / "historical.json"
    current_path.write_text(json.dumps(current))
    historical_path.write_text(json.dumps(historical))
    output = tmp_path / "pilot"
    first = build_v1_pilot(current_path, historical_path, output)
    first_bytes = {path.name: path.read_bytes() for path in output.iterdir()}
    second = build_v1_pilot(current_path, historical_path, output)
    assert first == second
    assert first_bytes == {path.name: path.read_bytes() for path in output.iterdir()}
    assert first["counts"] == {
        "current_selected": 32,
        "discussion": 8,
        "current_blind": 24,
        "historical_degraded_blind": 8,
        "per_annotator": 32,
    }
