#!/usr/bin/env bash
set -euo pipefail

export PATH="/root/.local/bin:$PATH"

target="${1:?usage: scale_harness_500.sh aider|openhands|smolagents|qwen-agent|pydantic-ai}"
gen_workers="${GEN_WORKERS:-2}"
val_workers="${VAL_WORKERS:-2}"
stamp="$(date +%Y%m%d_%H%M%S)"

case "$target" in
    aider)
        repo="Aider-AI__aider.5dc9490b"
        configs=(
            lm_hook_aider_on_init.yml
            lm_hook_aider_make_pre_hint.yml
            lm_hook_aider_on_before_action.yml
            lm_hook_aider_on_post_step.yml
        )
        full_rounds=13
        partial_configs=(lm_hook_aider_on_init.yml lm_hook_aider_make_pre_hint.yml)
        partial_counts=(5 1)
        ;;
    openhands)
        repo="OpenHands__software-agent-sdk.23ee276f"
        configs=(
            lm_hook_openhands_on_init.yml
            lm_hook_openhands_make_pre_hint.yml
            lm_hook_openhands_on_before_action.yml
            lm_hook_openhands_on_post_step.yml
        )
        full_rounds=13
        partial_configs=(
            lm_hook_openhands_on_init.yml
            lm_hook_openhands_make_pre_hint.yml
            lm_hook_openhands_on_before_action.yml
        )
        partial_counts=(8 8 3)
        ;;
    smolagents)
        repo="huggingface__smolagents.e3a5b899"
        configs=(
            lm_hook_smolagents_on_init.yml
            lm_hook_smolagents_make_pre_hint.yml
            lm_hook_smolagents_on_before_action.yml
            lm_hook_smolagents_on_post_step.yml
        )
        full_rounds=15
        partial_configs=(lm_hook_smolagents_on_init.yml)
        partial_counts=(5)
        ;;
    qwen-agent)
        repo="QwenLM__Qwen-Agent.31a4d36d"
        configs=(
            lm_hook_qwen_agent_on_init.yml
            lm_hook_qwen_agent_make_pre_hint.yml
            lm_hook_qwen_agent_on_before_action.yml
            lm_hook_qwen_agent_on_post_step.yml
        )
        full_rounds=71
        partial_configs=(
            lm_hook_qwen_agent_on_init.yml
            lm_hook_qwen_agent_make_pre_hint.yml
            lm_hook_qwen_agent_on_before_action.yml
        )
        partial_counts=(1 1 1)
        ;;
    pydantic-ai)
        repo="pydantic__pydantic-ai.d6ff5c55"
        configs=(
            lm_hook_pydantic_ai_on_init.yml
            lm_hook_pydantic_ai_make_pre_hint.yml
            lm_hook_pydantic_ai_on_before_action.yml
            lm_hook_pydantic_ai_on_post_step.yml
        )
        full_rounds=21
        partial_configs=(
            lm_hook_pydantic_ai_on_init.yml
            lm_hook_pydantic_ai_make_pre_hint.yml
            lm_hook_pydantic_ai_on_before_action.yml
            lm_hook_pydantic_ai_on_post_step.yml
        )
        partial_counts=(6 4 6 1)
        ;;
    agno)
        repo="agno-agi__agno.32e5fb9c"
        configs=(
            lm_hook_agno_on_init.yml
            lm_hook_agno_make_pre_hint.yml
            lm_hook_agno_on_before_action.yml
            lm_hook_agno_on_post_step.yml
        )
        # Candidate counts are 7/8/16/4; 14 full cycles yield 490.
        full_rounds=14
        partial_configs=(
            lm_hook_agno_on_init.yml
            lm_hook_agno_make_pre_hint.yml
            lm_hook_agno_on_before_action.yml
            lm_hook_agno_on_post_step.yml
        )
        partial_counts=(2 2 3 3)
        ;;
    llama-agents)
        repo="run-llama__llama-agents.b597b7ee"
        configs=(
            lm_hook_llama_agents_on_init.yml
            lm_hook_llama_agents_make_pre_hint.yml
            lm_hook_llama_agents_on_before_action.yml
            lm_hook_llama_agents_on_post_step.yml
        )
        # Candidate counts are 7/6/3/4; 25 full cycles yield exactly 500.
        full_rounds=25
        partial_configs=()
        partial_counts=()
        ;;
    haystack)
        repo="deepset-ai__haystack.b8b5fd06"
        configs=(
            lm_hook_haystack_on_init.yml
            lm_hook_haystack_make_pre_hint.yml
            lm_hook_haystack_on_before_action.yml
            lm_hook_haystack_on_post_step.yml
        )
        # Candidate counts are 6/7/9/8; 16 full cycles yield 480.
        full_rounds=16
        partial_configs=(
            lm_hook_haystack_on_init.yml
            lm_hook_haystack_make_pre_hint.yml
            lm_hook_haystack_on_before_action.yml
            lm_hook_haystack_on_post_step.yml
        )
        partial_counts=(5 5 5 5)
        ;;
    *)
        echo "unknown target: $target" >&2
        exit 2
        ;;
esac

if [[ ! -s deepseekapi.env ]]; then
    echo "deepseekapi.env is missing or empty" >&2
    exit 1
fi

IFS= read -r DEEPSEEK_API_KEY < deepseekapi.env || [[ -n "$DEEPSEEK_API_KEY" ]]
export DEEPSEEK_API_KEY
# DeepSeek v4 is served from the stable chat endpoint; LiteLLM otherwise
# falls back to the beta endpoint and returns 401 for this model family.
export DEEPSEEK_API_BASE="${DEEPSEEK_API_BASE:-https://api.deepseek.com}"

log_dir="logs/hook_scale/${target}_${stamp}"
all_patches="logs/bug_gen/${repo}_lm_hook_patches.json"
new_patches="logs/bug_gen/${repo}_lm_hook_scale_${stamp}_patches.json"
summary_path="${log_dir}/summary.json"
mkdir -p "$log_dir"

generate() {
    local config="$1"
    local max_bugs="${2:--1}"
    uv run python -m swesmith.bug_gen.llm.modify \
        "$repo" \
        --config_file "configs/bug_gen/$config" \
        --model deepseek/deepseek-v4-flash \
        --n_bugs 1 \
        --n_workers "$gen_workers" \
        --max_bugs "$max_bugs"
}

for ((round = 1; round <= full_rounds; round++)); do
    for config in "${configs[@]}"; do
        echo "target=$target round=$round config=$config"
        generate "$config" 2>&1 | tee "${log_dir}/round_${round}_${config%.yml}.log"
    done
done

for ((i = 0; i < ${#partial_configs[@]}; i++)); do
    config="${partial_configs[$i]}"
    count="${partial_counts[$i]}"
    echo "target=$target partial config=$config count=$count"
    generate "$config" "$count" 2>&1 | tee "${log_dir}/partial_${config%.yml}.log"
done

uv run python -m swesmith.bug_gen.collect_patches "logs/bug_gen/$repo" --type lm_hook

export SCALE_ALL_PATCHES="$all_patches"
export SCALE_NEW_PATCHES="$new_patches"
export SCALE_REPO="$repo"
uv run python - <<'PY'
import json
import os
from pathlib import Path

all_path = Path(os.environ["SCALE_ALL_PATCHES"])
out_path = Path(os.environ["SCALE_NEW_PATCHES"])
validation_dir = Path("logs/run_validation") / os.environ["SCALE_REPO"]
selected = []
rejected = []
for item in json.loads(all_path.read_text()):
    if (validation_dir / item["instance_id"] / "report.json").exists():
        continue
    changed = sum(
        line.startswith(("+", "-")) and not line.startswith(("+++", "---"))
        for line in item["patch"].splitlines()
    )
    if changed > 40:
        rejected.append({"instance_id": item["instance_id"], "changed_lines": changed})
    else:
        selected.append(item)
out_path.write_text(json.dumps(selected, indent=2))
out_path.with_name(out_path.stem + "_quality_rejected.json").write_text(
    json.dumps(rejected, indent=2)
)
print(f"selected={len(selected)} quality_rejected={len(rejected)}")
PY

candidate_count="$(uv run python -c 'import json, os; print(len(json.load(open(os.environ["SCALE_NEW_PATCHES"]))))')"
if [[ "$candidate_count" -gt 0 ]]; then
    PYTHONUNBUFFERED=1 stdbuf -oL -eL uv run python -m swesmith.harness.valid \
        "$new_patches" --workers "$val_workers" \
        2>&1 | tee "${log_dir}/validation.log"
fi

export SCALE_SUMMARY="$summary_path"
uv run python - <<'PY'
import json
import os
from collections import Counter
from pathlib import Path

items = json.loads(Path(os.environ["SCALE_NEW_PATCHES"]).read_text())
validation_dir = Path("logs/run_validation") / os.environ["SCALE_REPO"]
attempted = Counter()
valid = Counter()
valid_instances = []
for item in items:
    hook = item.get("hook_category")
    attempted[hook] += 1
    report_path = validation_dir / item["instance_id"] / "report.json"
    if not report_path.exists():
        continue
    report = json.loads(report_path.read_text())
    if report.get("FAIL_TO_PASS"):
        valid[hook] += 1
        valid_instances.append(
            {
                "instance_id": item["instance_id"],
                "hook_category": hook,
                "candidate": item.get("candidate"),
                "FAIL_TO_PASS": report["FAIL_TO_PASS"],
                "PASS_TO_PASS": len(report.get("PASS_TO_PASS", [])),
            }
        )
summary = {
    "repo": os.environ["SCALE_REPO"],
    "patch_file": os.environ["SCALE_NEW_PATCHES"],
    "attempted": dict(attempted),
    "valid": dict(valid),
    "valid_total": len(valid_instances),
    "valid_instances": valid_instances,
}
Path(os.environ["SCALE_SUMMARY"]).write_text(json.dumps(summary, indent=2))
Path(f"logs/{os.environ['SCALE_REPO']}_hook_scale_latest.json").write_text(
    json.dumps(summary, indent=2)
)
print(json.dumps(summary, indent=2))
PY

echo "complete target=$target summary=$summary_path"
