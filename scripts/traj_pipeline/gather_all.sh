#!/bin/bash
# Push bug branches for all harness repos that have valid bugs.
set -uo pipefail
pipeline_root="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$pipeline_root"

if [ -f github_token.env ]; then
  export GITHUB_TOKEN="$(head -1 github_token.env)"
fi

REPOS=(
  "Aider-AI__aider.5dc9490b"
  "OpenHands__software-agent-sdk.23ee276f"
  "QwenLM__Qwen-Agent.31a4d36d"
  "SWE-agent__SWE-agent.3ea751c0"
  "ag2ai__ag2.56c69763"
  "crewAIInc__crewAI.754d7323"
  "google__adk-python.735402d0"
  "huggingface__smolagents.e3a5b899"
  "langchain-ai__langgraph.644815f9"
  "microsoft__agent-framework.12621e0a"
  "mini-swe-agent__mini-swe-agent.a83fcae8"
  "openai__openai-agents-python.fdcec696"
  "pydantic__pydantic-ai.d6ff5c55"
)

for repo in "${REPOS[@]}"; do
  echo "========== GATHER $repo =========="
  uv run python -m swesmith.harness.gather \
    "logs/run_validation/$repo" \
    --verbose 2>&1 | tail -5
  echo "========== DONE $repo =========="
done
echo "ALL GATHER DONE"
