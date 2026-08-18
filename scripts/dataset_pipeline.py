#!/usr/bin/env python3
"""Run the complete SWE-smith dataset-production pipeline.

This is the single orchestration entry point for:

1. Modal bug generation
2. clean/buggy validation
3. gather and mirror branch creation
4. issue generation
5. Modal artifact synchronization
6. task aggregation
7. two-roll Teacher trajectories and patch evaluation
8. SFT conversion
9. final data-quality reporting

The expensive stages are resumable in their underlying implementations. Select a
subset with PIPELINE_STAGES, for example PIPELINE_STAGES=sync,tasks,rollout,qa.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from swesmith.pipeline.paths import PROJECT_ROOT, SWE_AGENT_DIR
from swesmith.pipeline.quality import assert_quality, build_quality_report
from swesmith.pipeline.tasks import collect_rollout_tasks, load_json, write_json


ROOT = PROJECT_ROOT
LANGUAGE = os.environ.get("PIPELINE_LANGUAGE", "javascript")
REPOS = os.environ.get("PIPELINE_REPOS", "")
VOLUME = os.environ.get("PIPELINE_MODAL_VOLUME", "swesmith-bug-gen")
SYNC_ROOT = Path(
    os.environ.get("PIPELINE_SYNC_ROOT", ROOT / "logs/modal_sync" / LANGUAGE)
)
TASK_PATH = Path(
    os.environ.get(
        "TRAJ_TASK_PATH", ROOT / "logs/task_insts" / f"{LANGUAGE}_pipeline.json"
    )
)
QA_REPORT = Path(
    os.environ.get(
        "PIPELINE_QA_REPORT", ROOT / "logs/dataset_pipeline" / f"{LANGUAGE}_qa.json"
    )
)
DEFAULT_STAGES = "bug,sync,tasks,rollout,qa"


def run(command: list[str], *, env: dict[str, str] | None = None) -> None:
    print("+ " + " ".join(command), flush=True)
    subprocess.run(command, cwd=ROOT, env=env, check=True)


def run_bug_pipeline() -> None:
    command = [
        "uv",
        "run",
        "modal",
        "run",
        "--detach",
        "scripts/bug_gen.py",
        "--language",
        LANGUAGE,
        "--phases",
        os.environ.get("BUG_GEN_PHASES", "gen,val,gather,issue"),
    ]
    if REPOS:
        command.extend(["--repos", REPOS])
    optional = {
        "PIPELINE_MAX_BUGS": "--max-bugs",
        "PIPELINE_MAX_ENTITIES": "--max-entities",
        "PIPELINE_MAX_CANDIDATES": "--max-candidates",
        "PIPELINE_MAX_CONCURRENT_TESTS": "--max-concurrent-tests",
        "PIPELINE_ISSUE_WORKERS": "--issue-gen-workers",
    }
    for variable, flag in optional.items():
        if value := os.environ.get(variable):
            command.extend([flag, value])
    run(command)


def sync_modal_artifacts() -> None:
    SYNC_ROOT.mkdir(parents=True, exist_ok=True)
    for remote_dir in ("task_insts", "issue_gen", "run_validation", "bug_gen"):
        local_dir = SYNC_ROOT / remote_dir
        local_dir.mkdir(parents=True, exist_ok=True)
        run(
            [
                "uv",
                "run",
                "modal",
                "volume",
                "get",
                "--force",
                VOLUME,
                f"/{LANGUAGE}/{remote_dir}",
                str(local_dir),
            ]
        )


def build_tasks() -> list[dict]:
    task_dir = SYNC_ROOT / "task_insts"
    result = collect_rollout_tasks(task_dir)
    if not result:
        raise RuntimeError(f"No generated issue datasets found under {task_dir}")
    write_json(TASK_PATH, result)
    print(f"Wrote {len(result)} rollout-ready tasks to {TASK_PATH}", flush=True)
    return result


def load_tasks() -> list[dict]:
    if not TASK_PATH.exists():
        return build_tasks()
    return load_json(TASK_PATH)


def run_rollouts() -> None:
    tasks = load_tasks()
    repos = sorted({task["repo"].split("/")[-1] for task in tasks})
    env = dict(os.environ)
    env["TRAJ_TASK_PATH"] = str(TASK_PATH)
    env["TRAJ_REPOS"] = ",".join(repos)
    env.setdefault("SWE_AGENT_DIR", str(SWE_AGENT_DIR))
    env.setdefault(
        "TRAJ_PROGRESS_PATH",
        str(ROOT / "logs/dataset_pipeline" / f"{LANGUAGE}_progress.json"),
    )
    env.setdefault(
        "TRAJ_OUTPUT_ROOT",
        str(SWE_AGENT_DIR / f"trajectories_{LANGUAGE}"),
    )
    env.setdefault(
        "TRAJ_PREDS_ROOT",
        str(ROOT / "logs/dataset_pipeline" / LANGUAGE / "preds"),
    )
    env.setdefault("TRAJ_RUN_PREFIX", f"dataset_pipeline_{LANGUAGE}__")
    env.setdefault(
        "TRAJ_SFT_ROOT",
        str(ROOT / "workspace/trajectories_sft_runs" / LANGUAGE),
    )
    run(["uv", "run", "python", "scripts/traj_pipeline/run_traj_pipeline.py"], env=env)


def quality_report() -> dict:
    tasks = load_tasks()
    sft_root = Path(
        os.environ.get(
            "TRAJ_SFT_ROOT", ROOT / "workspace/trajectories_sft_runs" / LANGUAGE
        )
    )
    report = build_quality_report(tasks, sft_root, LANGUAGE)
    report["task_file"] = str(TASK_PATH)
    report["sft_root"] = str(sft_root)
    write_json(QA_REPORT, report)
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)
    assert_quality(report, QA_REPORT)
    return report


def main() -> None:
    requested = [
        stage.strip()
        for stage in os.environ.get("PIPELINE_STAGES", DEFAULT_STAGES).split(",")
        if stage.strip()
    ]
    valid = {"bug", "sync", "tasks", "rollout", "qa"}
    unknown = set(requested) - valid
    if unknown:
        raise SystemExit(f"Unknown pipeline stages: {sorted(unknown)}")

    actions = {
        "bug": run_bug_pipeline,
        "sync": sync_modal_artifacts,
        "tasks": build_tasks,
        "rollout": run_rollouts,
        "qa": quality_report,
    }
    print(f"Pipeline root: {ROOT}", flush=True)
    print(f"Language: {LANGUAGE}; stages: {','.join(requested)}", flush=True)
    for stage in requested:
        print(f"\n===== {stage.upper()} =====", flush=True)
        actions[stage]()


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        print(f"Pipeline command failed with exit code {exc.returncode}", file=sys.stderr)
        raise
