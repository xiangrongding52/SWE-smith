#!/usr/bin/env bash
set -euo pipefail

pipeline_root="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$pipeline_root"

task_path="${TRAJ_TASK_PATH:-$pipeline_root/logs/task_insts/current_valid_tasks.json}"
issues_path="${TRAJ_ISSUES_OUT:-$pipeline_root/logs/task_insts/current_valid_issues.jsonl}"
progress_path="${TRAJ_PROGRESS_PATH:-$pipeline_root/logs/traj_pipeline/current_progress.json}"

while true; do
    ready="$(TRAJ_TASK_PATH="$task_path" TRAJ_ISSUES_OUT="$issues_path" uv run python - <<'PY'
import json
import os
from pathlib import Path

tasks = json.loads(Path(os.environ["TRAJ_TASK_PATH"]).read_text())
issues = {}
for line in Path(os.environ["TRAJ_ISSUES_OUT"]).read_text().splitlines():
    if line.strip():
        row = json.loads(line)
        if row.get("problem_statement"):
            issues[row["instance_id"]] = row["problem_statement"]
print(sum(bool(issues.get(task["instance_id"])) for task in tasks))
PY
)"
    total="$(TRAJ_TASK_PATH="$task_path" uv run python -c 'import json,os; print(len(json.load(open(os.environ["TRAJ_TASK_PATH"]))))')"
    echo "issue statements ready=$ready/$total"
    (( ready >= total )) && break
    sleep 30
done

uv run python scripts/traj_pipeline/build_current_valid_tasks.py

export TRAJ_TASK_PATH="$task_path"
export TRAJ_CONFIG_PATH="${TRAJ_CONFIG_PATH:-$pipeline_root/configs/agents/swesmith_gen_relay_luna.yaml}"
export TRAJ_PROGRESS_PATH="$progress_path"
export SWE_AGENT_DIR="${SWE_AGENT_DIR:-$pipeline_root/workspace/vendor/SWE-agent-upstream}"
export TRAJ_OUTPUT_ROOT="${TRAJ_OUTPUT_ROOT:-$SWE_AGENT_DIR/trajectories_current}"
export TRAJ_PREDS_ROOT="${TRAJ_PREDS_ROOT:-$pipeline_root/logs/traj_pipeline/current_preds}"
export TRAJ_EVAL_ROOT="${TRAJ_EVAL_ROOT:-$pipeline_root/logs/run_evaluation}"
export TRAJ_RUN_PREFIX="${TRAJ_RUN_PREFIX:-current__}"
export TRAJ_SFT_ROOT="${TRAJ_SFT_ROOT:-$pipeline_root/workspace/trajectories_sft_runs/current}"
export TRAJ_REPOS="${TRAJ_REPOS:-Aider-AI__aider.5dc9490b,OpenHands__software-agent-sdk.23ee276f,QwenLM__Qwen-Agent.31a4d36d,SWE-agent__SWE-agent.3ea751c0,ag2ai__ag2.56c69763,crewAIInc__crewAI.754d7323,google__adk-python.735402d0,huggingface__smolagents.e3a5b899,langchain-ai__langgraph.644815f9,microsoft__agent-framework.12621e0a,mini-swe-agent__mini-swe-agent.a83fcae8,openai__openai-agents-python.fdcec696,pydantic__pydantic-ai.d6ff5c55,agno-agi__agno.32e5fb9c,deepset-ai__haystack.b8b5fd06,agentscope-ai__agentscope.3a4e2ae3}"
export TRAJ_WORKERS="${TRAJ_WORKERS:-8}"
export REPO_CONCURRENCY="${REPO_CONCURRENCY:-2}"
export EVAL_WORKERS="${EVAL_WORKERS:-2}"

exec uv run python scripts/traj_pipeline/run_traj_pipeline.py
