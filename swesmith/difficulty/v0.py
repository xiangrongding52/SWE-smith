"""V0 task facts for the rolling SWE-smith difficulty audit.

V0 deliberately does not assign difficulty labels.  It freezes the task inputs,
extracts conservative facts available across the current harness datasets, and
creates a deterministic sample for human inspection.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections import Counter, defaultdict
from pathlib import Path
from typing import Iterable


SCHEMA_VERSION = "swesmith-task-features-v0"
MANIFEST_VERSION = "swesmith-difficulty-baseline-v0"
SAMPLE_VERSION = "swesmith-difficulty-manual-sample-v0"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_tasks(path: Path) -> list[dict]:
    if path.suffix == ".jsonl":
        rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    else:
        rows = json.loads(path.read_text())
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise ValueError(f"Task input must contain a list of objects: {path}")
    return rows


def parse_patch(patch: object) -> dict:
    """Return conservative unified-diff counts without requiring a parser package."""
    if not isinstance(patch, str) or not patch:
        return {
            "changed_files": None,
            "changed_hunks": None,
            "added_lines": None,
            "deleted_lines": None,
            "patch_chars": 0,
            "patch_parse_status": "missing",
        }

    files: set[tuple[str, str]] = set()
    hunks = added = deleted = 0
    for line in patch.splitlines():
        if line.startswith("diff --git "):
            parts = line.split()
            if len(parts) >= 4:
                files.add((parts[2], parts[3]))
        elif line.startswith("@@"):
            hunks += 1
        elif line.startswith("+") and not line.startswith("+++"):
            added += 1
        elif line.startswith("-") and not line.startswith("---"):
            deleted += 1

    status = "parsed" if files and hunks else "partial"
    return {
        "changed_files": len(files) if files else None,
        "changed_hunks": hunks if hunks else None,
        "added_lines": added,
        "deleted_lines": deleted,
        "patch_chars": len(patch),
        "patch_parse_status": status,
    }


def extract_task_features(task: dict, *, language: str = "python") -> dict:
    instance_id = task.get("instance_id")
    if not isinstance(instance_id, str) or not instance_id:
        raise ValueError("Every task must have a non-empty instance_id")

    candidate = task.get("candidate")
    candidate = candidate if isinstance(candidate, dict) else {}
    fail_to_pass = task.get("FAIL_TO_PASS")
    pass_to_pass = task.get("PASS_TO_PASS")
    problem = task.get("problem_statement")
    explanation = task.get("bug_explanation") or task.get("explanation")
    patch_features = parse_patch(task.get("patch"))
    missing = []
    for field, value in (
        ("repo", task.get("repo")),
        ("patch", task.get("patch")),
        ("FAIL_TO_PASS", fail_to_pass),
        ("PASS_TO_PASS", pass_to_pass),
        ("problem_statement", problem),
    ):
        if value is None or value == "" or value == []:
            missing.append(field)

    return {
        "schema_version": SCHEMA_VERSION,
        "instance_id": instance_id,
        "repo": task.get("repo"),
        "language": language,
        "hook_category": task.get("hook_category"),
        "hook_semantics": task.get("hook_semantics"),
        "strategy": task.get("strategy"),
        **patch_features,
        "fail_to_pass_count": len(fail_to_pass) if isinstance(fail_to_pass, list) else None,
        "pass_to_pass_count": len(pass_to_pass) if isinstance(pass_to_pass, list) else None,
        "problem_statement_chars": len(problem) if isinstance(problem, str) else None,
        "has_bug_explanation": bool(explanation),
        "has_candidate_metadata": bool(candidate),
        "candidate_file": candidate.get("file_path"),
        "candidate_entity": candidate.get("name"),
        "missing_fields": missing,
    }


def _write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def _write_jsonl(path: Path, rows: Iterable[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows)
    )


def _numeric_summary(values: list[int]) -> dict:
    if not values:
        return {"count": 0, "min": None, "p50": None, "p90": None, "max": None, "mean": None}
    ordered = sorted(values)

    def percentile(fraction: float) -> int:
        index = max(0, math.ceil(fraction * len(ordered)) - 1)
        return ordered[index]

    return {
        "count": len(ordered),
        "min": ordered[0],
        "p50": percentile(0.5),
        "p90": percentile(0.9),
        "max": ordered[-1],
        "mean": round(sum(ordered) / len(ordered), 3),
    }


def build_feature_stats(features: list[dict]) -> dict:
    numeric_fields = (
        "changed_files",
        "changed_hunks",
        "added_lines",
        "deleted_lines",
        "patch_chars",
        "fail_to_pass_count",
        "pass_to_pass_count",
        "problem_statement_chars",
    )

    def counts(field: str) -> dict:
        return dict(
            sorted(
                Counter(
                    "<missing>" if row.get(field) is None else str(row.get(field))
                    for row in features
                ).items()
            )
        )

    return {
        "schema_version": SCHEMA_VERSION,
        "tasks": len(features),
        "unique_instance_ids": len({row["instance_id"] for row in features}),
        "rows_with_missing_fields": sum(bool(row["missing_fields"]) for row in features),
        "missing_field_counts": dict(
            sorted(Counter(field for row in features for field in row["missing_fields"]).items())
        ),
        "patch_parse_status": counts("patch_parse_status"),
        "by_repo": counts("repo"),
        "by_hook_category": counts("hook_category"),
        "by_strategy": counts("strategy"),
        "has_bug_explanation": counts("has_bug_explanation"),
        "has_candidate_metadata": counts("has_candidate_metadata"),
        "candidate_file_available": {
            "true": sum(bool(row.get("candidate_file")) for row in features),
            "false": sum(not bool(row.get("candidate_file")) for row in features),
        },
        "candidate_entity_available": {
            "true": sum(bool(row.get("candidate_entity")) for row in features),
            "false": sum(not bool(row.get("candidate_entity")) for row in features),
        },
        "numeric": {
            field: _numeric_summary(
                [row[field] for row in features if isinstance(row.get(field), int)]
            )
            for field in numeric_fields
        },
    }


def deterministic_sample(tasks: list[dict], features: list[dict], *, limit: int = 60) -> list[dict]:
    """Cover repo/hook strata, feature extremes, then fill by stable hash."""
    task_by_id = {task["instance_id"]: task for task in tasks}
    feature_by_id = {row["instance_id"]: row for row in features}
    selected: dict[str, set[str]] = defaultdict(set)

    strata: dict[tuple[str, str], list[str]] = defaultdict(list)
    for row in features:
        strata[(str(row.get("repo") or "<missing>"), str(row.get("hook_category") or "<missing>"))].append(
            row["instance_id"]
        )
    for key in sorted(strata):
        instance_id = min(strata[key], key=_stable_key)
        selected[instance_id].add("repo_hook_coverage")

    for field in ("patch_chars", "pass_to_pass_count", "problem_statement_chars"):
        available = [row for row in features if isinstance(row.get(field), int)]
        for row in sorted(available, key=lambda item: (item[field], item["instance_id"]))[:2]:
            selected[row["instance_id"]].add(f"{field}_low")
        for row in sorted(available, key=lambda item: (-item[field], item["instance_id"]))[:2]:
            selected[row["instance_id"]].add(f"{field}_high")

    for row in features:
        if row["missing_fields"] or row["patch_parse_status"] != "parsed":
            selected[row["instance_id"]].add("missing_or_partial")

    if len(selected) < limit:
        for instance_id in sorted(task_by_id, key=_stable_key):
            selected[instance_id].add("stable_hash_fill")
            if len(selected) >= limit:
                break

    chosen = sorted(selected, key=_stable_key)[:limit]
    result = []
    for instance_id in chosen:
        task = task_by_id[instance_id]
        pass_to_pass = task.get("PASS_TO_PASS")
        pass_to_pass = pass_to_pass if isinstance(pass_to_pass, list) else []
        result.append(
            {
                "schema_version": SAMPLE_VERSION,
                "instance_id": instance_id,
                "selection_reasons": sorted(selected[instance_id]),
                "features": feature_by_id[instance_id],
                "review_context": {
                    "problem_statement": task.get("problem_statement"),
                    "bug_explanation": task.get("bug_explanation") or task.get("explanation"),
                    "patch": task.get("patch"),
                    "FAIL_TO_PASS": task.get("FAIL_TO_PASS"),
                    "PASS_TO_PASS_preview": pass_to_pass[:20],
                    "PASS_TO_PASS_omitted": max(0, len(pass_to_pass) - 20),
                },
                "human_observation": {
                    "fields_sufficient": None,
                    "unclear_dimensions": [],
                    "notes": "",
                },
            }
        )
    return result


def _stable_key(value: str) -> str:
    return hashlib.sha256(f"difficulty-v0:{value}".encode()).hexdigest()


def build_v0_artifacts(
    datasets: dict[str, tuple[Path, str]], output_root: Path, *, sample_limit: int = 60
) -> dict:
    manifest = {"schema_version": MANIFEST_VERSION, "datasets": {}}
    combined_sample = []
    for name, (path, language) in sorted(datasets.items()):
        tasks = read_tasks(path)
        ids = [task.get("instance_id") for task in tasks]
        duplicates = len(ids) - len(set(ids))
        if any(not isinstance(instance_id, str) or not instance_id for instance_id in ids):
            raise ValueError(f"Dataset {name} contains a missing instance_id")
        if duplicates:
            raise ValueError(f"Dataset {name} contains {duplicates} duplicate instance IDs")

        features = sorted(
            (extract_task_features(task, language=language) for task in tasks),
            key=lambda row: row["instance_id"],
        )
        dataset_dir = output_root / name
        feature_path = dataset_dir / "task_features_v0.jsonl"
        stats_path = dataset_dir / "feature_stats_v0.json"
        _write_jsonl(feature_path, features)
        stats = build_feature_stats(features)
        _write_json(stats_path, stats)
        sample = deterministic_sample(tasks, features, limit=sample_limit)
        for row in sample:
            row["dataset"] = name
        combined_sample.extend(sample)

        manifest["datasets"][name] = {
            "input_path": str(path),
            "language": language,
            "rows": len(tasks),
            "unique_instance_ids": len(set(ids)),
            "input_sha256": sha256_file(path),
            "features_path": str(feature_path),
            "features_sha256": sha256_file(feature_path),
            "stats_path": str(stats_path),
            "stats_sha256": sha256_file(stats_path),
        }

    sample_path = output_root / "v0_manual_sample.jsonl"
    _write_jsonl(sample_path, combined_sample)
    manifest["manual_sample"] = {
        "path": str(sample_path),
        "rows": len(combined_sample),
        "per_dataset_limit": sample_limit,
        "sha256": sha256_file(sample_path),
    }
    manifest_path = output_root / "baseline_manifest.json"
    _write_json(manifest_path, manifest)
    return manifest
