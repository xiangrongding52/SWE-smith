#!/usr/bin/env bash
set -euo pipefail

target="${1:?usage: wait_and_scale_new_harness.sh smolagents|qwen-agent|pydantic-ai}"

case "$target" in
    smolagents) image="swebench/swesmith.x86_64.huggingface_1776_smolagents.e3a5b899" ;;
    qwen-agent) image="swebench/swesmith.x86_64.qwenlm_1776_qwen-agent.31a4d36d" ;;
    pydantic-ai) image="swebench/swesmith.x86_64.pydantic_1776_pydantic-ai.d6ff5c55" ;;
    *) echo "unknown target: $target" >&2; exit 2 ;;
esac

while ! docker image inspect "$image" >/dev/null 2>&1; do
    sleep 30
done

exec env GEN_WORKERS=2 VAL_WORKERS=2 bash scripts/legacy/harness_scaling/scale_harness_500.sh "$target"
