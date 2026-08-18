#!/usr/bin/env bash
set -euo pipefail

export PATH="/root/.local/bin:$PATH"
repo="langchain-ai__langgraph.644815f9"
commit="644815f9e5bc52ad8f7a5227a456227e9c3e639b"
remote="git@github.com:xiangrongding52/${repo}.git"
image="swebench/swesmith.x86_64.langchain-ai_1776_langgraph.644815f9"
baseline_log="logs/baseline_new_harness/langgraph.log"

while [[ "$(git ls-remote "$remote" refs/heads/main | cut -f1)" != "$commit" ]]; do
    echo "waiting for LangGraph mirror push"
    sleep 30
done

echo "LangGraph mirror is ready"
uv run python -m swesmith.build_repo.create_images \
    --workers 1 --repos langgraph.644815f9 --proceed

mkdir -p "$(dirname "$baseline_log")"
docker run --rm --name baseline-langgraph --entrypoint bash "$image" -lc \
    "source /opt/miniconda3/bin/activate; conda activate testbed; pytest libs/langgraph/tests/test_runtime.py libs/langgraph/tests/test_interruption.py libs/langgraph/tests/test_retry.py libs/langgraph/tests/test_state.py -k 'not postgres and not sqlite_aes' --disable-warnings --color=no --tb=no --verbose" \
    2>&1 | tee "$baseline_log"

echo "LangGraph baseline passed"
