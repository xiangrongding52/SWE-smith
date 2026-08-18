import json

import pytest

from swesmith.pipeline.quality import assert_quality, build_quality_report
from swesmith.pipeline.tasks import collect_rollout_tasks


def test_collect_rollout_tasks_filters_and_deduplicates(tmp_path):
    records = [
        {
            "instance_id": "repo.valid",
            "repo": "owner/repo",
            "problem_statement": "Observed failure",
            "FAIL_TO_PASS": ["test_regression"],
            "PASS_TO_PASS": ["test_existing"],
        },
        {
            "instance_id": "repo.invalid",
            "repo": "owner/repo",
            "problem_statement": "",
            "FAIL_TO_PASS": ["test_regression"],
            "PASS_TO_PASS": ["test_existing"],
        },
        {
            "instance_id": "repo.missing-p2p",
            "repo": "owner/repo",
            "problem_statement": "Observed failure",
            "FAIL_TO_PASS": ["test_regression"],
            "PASS_TO_PASS": [],
        },
    ]
    (tmp_path / "repo__ig_llm.json").write_text(json.dumps(records))

    assert collect_rollout_tasks(tmp_path) == [records[0]]


def test_build_quality_report_scopes_sft_to_task_repositories(tmp_path):
    tasks = [
        {
            "instance_id": "repo.valid",
            "repo": "owner/repo",
            "problem_statement": "Observed failure",
            "FAIL_TO_PASS": ["test_regression"],
            "PASS_TO_PASS": ["test_existing"],
        }
    ]
    selected = tmp_path / "repo__roll1"
    selected.mkdir()
    (selected / "data.jsonl").write_text(
        json.dumps(
            {
                "instance_id": "repo.valid",
                "traj_id": "trajectory-1",
                "resolved": True,
                "messages": [{"role": "user", "content": "fix it"}],
            }
        )
        + "\n"
    )
    unrelated = tmp_path / "other__roll1"
    unrelated.mkdir()
    (unrelated / "data.jsonl").write_text("{}\n")

    report = build_quality_report(tasks, tmp_path, "python")

    assert report["trajectories"] == 1
    assert report["resolved_trajectories"] == 1
    assert report["unique_trajectory_tasks"] == 1
    assert report["unique_resolved_tasks"] == 1
    assert report["tasks_without_trajectory"] == 0
    assert report["empty_sft_files"] == 0
    assert report["trajectories_for_unknown_tasks"] == 0
    assert report["invalid_resolved_labels"] == 0
    assert report["invalid_messages"] == 0


def test_assert_quality_rejects_tasks_without_trajectories(tmp_path):
    report = {
        "tasks": 1,
        "trajectories": 0,
        "duplicate_task_ids": 0,
        "tasks_without_problem_statement": 0,
        "tasks_without_fail_to_pass": 0,
        "tasks_without_pass_to_pass": 0,
        "empty_sft_files": 0,
        "tasks_without_trajectory": 0,
        "trajectories_without_instance_id": 0,
        "trajectories_without_traj_id": 0,
        "trajectories_for_unknown_tasks": 0,
        "invalid_resolved_labels": 0,
        "invalid_messages": 0,
        "duplicate_trajectory_ids": 0,
    }

    with pytest.raises(RuntimeError, match="no trajectories"):
        assert_quality(report, tmp_path / "report.json")
