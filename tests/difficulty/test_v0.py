import json
from pathlib import Path

import pytest

from swesmith.difficulty.v0 import (
    build_feature_stats,
    build_v0_artifacts,
    deterministic_sample,
    extract_task_features,
    parse_patch,
)


PATCH = """diff --git a/pkg/a.py b/pkg/a.py
index 1111111..2222222 100644
--- a/pkg/a.py
+++ b/pkg/a.py
@@ -1,3 +1,4 @@
-old = 1
+new = 1
+other = 2
 context
diff --git a/pkg/b.py b/pkg/b.py
index 3333333..4444444 100644
--- a/pkg/b.py
+++ b/pkg/b.py
@@ -4,2 +4,1 @@
-gone = True
 keep = True
"""


def task(instance_id: str = "owner__repo.commit.bug__abc") -> dict:
    return {
        "instance_id": instance_id,
        "repo": "mirror/repo.commit",
        "patch": PATCH,
        "FAIL_TO_PASS": ["tests/test_a.py::test_one"],
        "PASS_TO_PASS": ["tests/test_a.py::test_two", "tests/test_b.py::test_three"],
        "problem_statement": "A visible failure occurs.",
        "hook_category": "on_post_step",
        "strategy": "llm_hook_on_post_step",
        "candidate": {"file_path": "pkg/a.py", "name": "update"},
        "bug_explanation": "The state is assigned incorrectly.",
    }


def test_parse_patch_counts_files_hunks_and_changed_lines():
    assert parse_patch(PATCH) == {
        "changed_files": 2,
        "changed_hunks": 2,
        "added_lines": 2,
        "deleted_lines": 2,
        "patch_chars": len(PATCH),
        "patch_parse_status": "parsed",
    }


def test_missing_patch_is_unknown_not_zero():
    parsed = parse_patch(None)
    assert parsed["changed_files"] is None
    assert parsed["changed_hunks"] is None
    assert parsed["added_lines"] is None
    assert parsed["patch_parse_status"] == "missing"


def test_extract_task_features_uses_only_task_facts():
    row = task()
    row.update({"resolved": True, "traj_id": "secret", "roll": "roll1"})
    features = extract_task_features(row)
    assert features["changed_files"] == 2
    assert features["candidate_entity"] == "update"
    assert features["fail_to_pass_count"] == 1
    assert "resolved" not in features
    assert "traj_id" not in features
    assert "roll" not in features


def test_missing_fields_are_explicit():
    row = task()
    row["PASS_TO_PASS"] = []
    row["problem_statement"] = ""
    features = extract_task_features(row)
    assert features["pass_to_pass_count"] == 0
    assert features["problem_statement_chars"] == 0
    assert features["missing_fields"] == ["PASS_TO_PASS", "problem_statement"]


def test_stats_and_sample_are_deterministic():
    tasks = [task(f"task-{index}") for index in range(10)]
    for index, row in enumerate(tasks):
        row["hook_category"] = "on_init" if index % 2 else "on_post_step"
        row["repo"] = f"mirror/repo-{index % 3}"
    features = [extract_task_features(row) for row in tasks]
    stats = build_feature_stats(features)
    assert stats["tasks"] == 10
    assert stats["unique_instance_ids"] == 10
    assert stats["has_candidate_metadata"] == {"True": 10}
    first = deterministic_sample(tasks, features, limit=8)
    second = deterministic_sample(tasks, features, limit=8)
    assert first == second
    assert len(first) == 8
    assert all(row["human_observation"]["fields_sufficient"] is None for row in first)


def test_build_artifacts_records_hashes_and_rebuilds_identically(tmp_path: Path):
    input_path = tmp_path / "tasks.json"
    input_path.write_text(json.dumps([task("task-a"), task("task-b")]))
    output = tmp_path / "out"
    first = build_v0_artifacts({"sample": (input_path, "python")}, output, sample_limit=1)
    feature_bytes = (output / "sample/task_features_v0.jsonl").read_bytes()
    second = build_v0_artifacts({"sample": (input_path, "python")}, output, sample_limit=1)
    assert first == second
    assert feature_bytes == (output / "sample/task_features_v0.jsonl").read_bytes()
    assert first["datasets"]["sample"]["rows"] == 2
    assert first["manual_sample"]["rows"] == 1


def test_duplicate_ids_fail_closed(tmp_path: Path):
    input_path = tmp_path / "tasks.json"
    input_path.write_text(json.dumps([task("same"), task("same")]))
    with pytest.raises(ValueError, match="duplicate instance IDs"):
        build_v0_artifacts({"sample": (input_path, "python")}, tmp_path / "out")
