#!/usr/bin/env python3
"""Scaled trajectory-generation pipeline for SWE-smith harness bugs.

For each repo:
  roll1: run SWE-agent (max) on all its instances
  eval roll1 -> resolved1
  roll2: run SWE-agent on only the instances unresolved in roll1
  eval roll2 -> resolved2

Resumable via logs/traj_pipeline/progress.json. Final SFT conversion is a
separate step (collect_trajs).
"""
import json
import os
import subprocess
import time
from pathlib import Path

from swesmith.pipeline.auth import get_llm_api_key
from swesmith.pipeline.paths import (
    PROJECT_ROOT,
    SFT_DIR,
    SWE_AGENT_DIR as DEFAULT_SWE_AGENT_DIR,
)
from swesmith.pipeline.tasks import is_rollout_ready

ROOT = PROJECT_ROOT
SWE_AGENT_DIR = Path(
    os.environ.get("SWE_AGENT_DIR", DEFAULT_SWE_AGENT_DIR)
)
TASK = Path(os.environ.get("TRAJ_TASK_PATH", ROOT / "logs/task_insts/scale_all.json"))
CONFIG = Path(
    os.environ.get(
        "TRAJ_CONFIG_PATH", ROOT / "configs/agents/swesmith_gen_relay_luna.yaml"
    )
)
PROGRESS = Path(os.environ.get("TRAJ_PROGRESS_PATH", ROOT / "logs/traj_pipeline/progress.json"))
TRAJ_ROOT = Path(os.environ.get("TRAJ_OUTPUT_ROOT", SWE_AGENT_DIR / "trajectories"))
PREDS_ROOT = Path(os.environ.get("TRAJ_PREDS_ROOT", ROOT / "logs/traj_pipeline/preds"))
EVAL_ROOT = Path(os.environ.get("TRAJ_EVAL_ROOT", ROOT / "logs/run_evaluation"))
SFT_ROOT = Path(os.environ.get("TRAJ_SFT_ROOT", SFT_DIR))
RUN_PREFIX = os.environ.get("TRAJ_RUN_PREFIX", "")

if EVAL_ROOT.resolve() != (ROOT / "logs/run_evaluation").resolve():
    raise ValueError(
        "TRAJ_EVAL_ROOT is not supported by swesmith.harness.eval; use "
        "TRAJ_RUN_PREFIX to isolate evaluation runs under logs/run_evaluation"
    )

DEFAULT_REPOS = [
    "Aider-AI__aider.5dc9490b",
    "OpenHands__software-agent-sdk.23ee276f",
    "QwenLM__Qwen-Agent.31a4d36d",
    "SWE-agent__SWE-agent.3ea751c0",
    "ag2ai__ag2.56c69763",
    "crewAIInc__crewAI.754d7323",
    "google__adk-python.735402d0",
    "huggingface__smolagents.e3a5b899",
    "langchain-ai__langgraph.644815f9",
    "microsoft__agent-framework.12621e0a",
    "mini-swe-agent__mini-swe-agent.a83fcae8",
    "openai__openai-agents-python.fdcec696",
    "pydantic__pydantic-ai.d6ff5c55",
]

RELAY_KEY = get_llm_api_key()
UV = os.environ.get("UV_BIN", "uv")


def load_progress() -> dict:
    if PROGRESS.exists():
        return json.loads(PROGRESS.read_text())
    return {}


def save_progress(progress: dict) -> None:
    PROGRESS.parent.mkdir(parents=True, exist_ok=True)
    PROGRESS.write_text(json.dumps(progress, indent=2))


def instances_for_repo(all_inst: list[dict], repo: str) -> list[dict]:
    out = [
        instance
        for instance in all_inst
        if instance["repo"].endswith("/" + repo)
        and is_rollout_ready(instance)
    ]
    return out


def write_instances(insts: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(insts, indent=2))


def eval_run_id(repo: str, roll: str) -> str:
    return f"{RUN_PREFIX}{repo}__{roll}"


def run_roll(insts: list[dict], repo: str, roll: str, num_workers: int) -> dict:
    inst_path = ROOT / f"logs/traj_pipeline/instances/{repo}__{roll}.json"
    write_instances(insts, inst_path)
    out_dir = TRAJ_ROOT / f"{repo}__{roll}"
    out_dir.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env["CODEX_RELAY_API_KEY"] = RELAY_KEY
    gh_token_path = ROOT / "github_token.env"
    if gh_token_path.exists():
        env["GITHUB_TOKEN"] = gh_token_path.read_text().strip().splitlines()[0]
    cmd = [
        UV, "run", "sweagent", "run-batch",
        "--config", str(CONFIG),
        "--instances.path", str(inst_path),
        "--output_dir", str(out_dir),
        "--num_workers", str(num_workers),
    ]
    log = ROOT / f"logs/traj_pipeline/run_{repo}__{roll}.log"
    print(f"[{repo}/{roll}] running {len(insts)} instances", flush=True)
    t0 = time.time()
    with open(log, "w") as f:
        proc = subprocess.run(cmd, cwd=str(SWE_AGENT_DIR), env=env, stdout=f, stderr=subprocess.STDOUT)
    print(f"[{repo}/{roll}] finished in {(time.time()-t0)/60:.1f} min rc={proc.returncode}", flush=True)
    if proc.returncode != 0:
        raise RuntimeError(
            f"SWE-agent failed for {repo}/{roll} with rc={proc.returncode}; see {log}"
        )
    return {"out_dir": str(out_dir), "instances": len(insts), "rc": proc.returncode}


def merge_preds(out_dir: Path) -> dict:
    preds = {}
    for f in out_dir.glob("*/*.pred"):
        try:
            p = json.loads(f.read_text())
            instance_id = p["instance_id"]
            if instance_id in preds:
                raise RuntimeError(
                    f"Duplicate predictions for {instance_id} under {out_dir}"
                )
            preds[instance_id] = p
        except (OSError, json.JSONDecodeError, KeyError) as exc:
            raise RuntimeError(f"Invalid prediction file: {f}") from exc
    return preds


def run_eval(dataset_insts: list[dict], preds: dict, run_id: str, workers: int) -> dict:
    if not preds:
        return {
            "resolved": 0,
            "unresolved": 0,
            "total": 0,
            "ids_resolved": [],
            "ids_unresolved": [],
        }
    dataset_path = ROOT / f"logs/traj_pipeline/datasets/{run_id}.json"
    write_instances(dataset_insts, dataset_path)
    preds_path = PREDS_ROOT / f"{run_id}.json"
    preds_path.parent.mkdir(parents=True, exist_ok=True)
    preds_path.write_text(json.dumps(preds, indent=2))
    env = dict(os.environ)
    gh_token_path = ROOT / "github_token.env"
    if gh_token_path.exists():
        env["GITHUB_TOKEN"] = gh_token_path.read_text().strip().splitlines()[0]
    cmd = [
        UV, "run", "python", "-m", "swesmith.harness.eval",
        "--dataset_path", str(dataset_path),
        "--predictions_path", str(preds_path),
        "--run_id", run_id,
        "--workers", str(workers),
    ]
    print(f"[eval/{run_id}] evaluating {len(preds)} preds", flush=True)
    proc = subprocess.run(cmd, cwd=str(ROOT), env=env, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(
            f"Evaluation failed for {run_id} with rc={proc.returncode}: "
            f"{proc.stderr[-500:]}"
        )
    report_path = EVAL_ROOT / run_id / "report.json"
    if not report_path.exists():
        raise RuntimeError(f"Evaluation completed without report: {report_path}")
    return json.loads(report_path.read_text())


def sft_for_repo(repo: str, roll: str, expected_trajectories: int) -> str:
    """Convert trajectories for one repo/roll into SFT jsonl (resolved+unresolved marked)."""
    out_dir = SFT_ROOT / f"{repo}__{roll}"
    out_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        UV, "run", "python", "-m", "swesmith.train.traj_mgr.collect_trajs",
        "--traj_dir", str(TRAJ_ROOT / f"{repo}__{roll}"),
        "--eval_dir", str(EVAL_ROOT / eval_run_id(repo, roll)),
        "--style", "tool",
        "--out_dir", str(out_dir),
    ]
    env = dict(os.environ)
    print(f"[sft/{repo}/{roll}] converting", flush=True)
    proc = subprocess.run(cmd, cwd=str(ROOT), env=env, capture_output=True, text=True)
    jsonls = list(out_dir.glob("*.jsonl"))
    n = sum(
        1
        for jsonl in jsonls
        for line in jsonl.read_text().splitlines()
        if line.strip()
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"SFT conversion failed for {repo}/{roll} with rc={proc.returncode}: "
            f"{proc.stderr[-500:]}"
        )
    if expected_trajectories and n == 0:
        raise RuntimeError(
            f"SFT conversion produced no rows for {repo}/{roll} despite "
            f"{expected_trajectories} predictions"
        )
    return str(out_dir), n


def process_repo(repo: str, all_inst: list[dict], num_workers: int, eval_workers: int,
                 progress: dict, lock) -> None:
    if progress.get(repo, {}).get("done"):
        print(f"[{repo}] already done, skip", flush=True)
        return
    insts = instances_for_repo(all_inst, repo)
    if not insts:
        print(f"[{repo}] no instances with problem_statement, skip", flush=True)
        with lock:
            progress[repo] = {"done": True, "skipped": True}
            save_progress(progress)
        return
    print(f"[{repo}] {len(insts)} instances", flush=True)

    # roll 1
    r1 = run_roll(insts, repo, "roll1", num_workers)
    preds1 = merge_preds(Path(r1["out_dir"]))
    report1 = run_eval(insts, preds1, eval_run_id(repo, "roll1"), eval_workers)
    resolved1 = set(report1.get("ids_resolved", []))
    print(f"[{repo}/roll1] resolved {len(resolved1)}/{len(preds1)}", flush=True)

    # roll 2 on unresolved
    resolved2 = set()
    preds2 = {}
    remaining = [i for i in insts if i["instance_id"] not in resolved1]
    if remaining:
        r2 = run_roll(remaining, repo, "roll2", num_workers)
        preds2 = merge_preds(Path(r2["out_dir"]))
        report2 = run_eval(
            remaining, preds2, eval_run_id(repo, "roll2"), eval_workers
        )
        resolved2 = set(report2.get("ids_resolved", []))
        print(f"[{repo}/roll2] resolved {len(resolved2)}/{len(preds2)}", flush=True)

    all_resolved = resolved1 | resolved2

    # Convert to SFT (roll1 and roll2)
    sft1_dir, sft1_n = sft_for_repo(repo, "roll1", len(preds1))
    if preds2:
        sft2_dir, sft2_n = sft_for_repo(repo, "roll2", len(preds2))
    else:
        sft2_dir, sft2_n = str(SFT_ROOT / f"{repo}__roll2"), 0

    with lock:
        progress[repo] = {
            "done": True,
            "total": len(insts),
            "n_resolved": len(all_resolved),
            "n_unresolved": len(insts) - len(all_resolved),
            "resolved_ids": sorted(all_resolved),
            "roll1": {"preds": len(preds1), "resolved": len(resolved1), "sft": sft1_dir, "sft_n": sft1_n},
            "roll2": {"preds": len(preds2), "resolved": len(resolved2), "sft": sft2_dir, "sft_n": sft2_n},
        }
        save_progress(progress)


def main() -> None:
    from concurrent.futures import ThreadPoolExecutor, as_completed
    import threading

    num_workers = int(os.environ.get("TRAJ_WORKERS", "8"))
    eval_workers = int(os.environ.get("EVAL_WORKERS", "4"))
    concurrency = int(os.environ.get("REPO_CONCURRENCY", "2"))
    only = os.environ.get("REPO_ONLY", "")
    repo_list = os.environ.get("TRAJ_REPOS", "")
    repos = [only] if only else (
        [repo.strip() for repo in repo_list.split(",") if repo.strip()]
        if repo_list else list(DEFAULT_REPOS)
    )

    per_repo_workers = max(1, num_workers // concurrency)
    print(f"repo_concurrency={concurrency} per_repo_workers={per_repo_workers} eval_workers={eval_workers}",
          flush=True)

    all_inst = json.loads(TASK.read_text())
    progress = load_progress()
    lock = threading.Lock()

    with ThreadPoolExecutor(max_workers=concurrency) as ex:
        futs = {
            ex.submit(process_repo, repo, all_inst, per_repo_workers, eval_workers, progress, lock): repo
            for repo in repos
        }
        for fut in as_completed(futs):
            repo = futs[fut]
            try:
                fut.result()
            except Exception as e:  # noqa: BLE001
                print(f"[{repo}] ERROR: {e}", flush=True)

    print("ALL REPOS DONE", flush=True)


if __name__ == "__main__":
    main()
