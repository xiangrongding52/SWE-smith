#!/usr/bin/env bash
set -euo pipefail

export PATH="/root/.local/bin:$PATH"

target="${1:?usage: continue_hook_scale_to_500.sh mini|trae}"

wait_for_unit() {
    local unit="$1"
    while systemctl is-active --quiet "$unit"; do
        sleep 30
    done
    local status
    status="$(systemctl show "$unit" --property=ExecMainStatus --value 2>/dev/null || echo 1)"
    if [[ "$status" != "0" ]]; then
        echo "prerequisite unit failed: $unit status=$status" >&2
        exit 1
    fi
}

run_partial() {
    local repo="$1"
    local config="$2"
    local count="$3"
    uv run python -m swesmith.bug_gen.llm.modify \
        "$repo" \
        --config_file "configs/bug_gen/$config" \
        --model deepseek/deepseek-v4-flash \
        --n_bugs 1 \
        --n_workers "${GEN_WORKERS:-1}" \
        --max_bugs "$count"
}

IFS= read -r DEEPSEEK_API_KEY < deepseekapi.env || [[ -n "$DEEPSEEK_API_KEY" ]]
export DEEPSEEK_API_KEY

case "$target" in
    mini)
        # Existing batch: 2 * (8 + 7 + 7 + 13) = 70 attempts.
        # Continuation: 12 complete rounds (420) + 8 + 2 = 430.
        wait_for_unit mini-swe-agent-hook-scale
        scripts/legacy/harness_scaling/scale_mini_swe_agent_hook_bugs.sh 12
        run_partial mini-swe-agent__mini-swe-agent.a83fcae8 lm_hook_mini_on_init.yml 8
        run_partial mini-swe-agent__mini-swe-agent.a83fcae8 lm_hook_mini_make_pre_hint.yml 2
        scripts/legacy/harness_scaling/scale_mini_swe_agent_hook_bugs.sh 0
        ;;
    trae)
        # Existing batch: 2 * (5 + 10 + 5 + 8) = 56 attempts.
        # Continuation: 15 complete rounds (420) + 5 + 10 + 5 + 4 = 444.
        wait_for_unit trae-agent-hook-scale
        scripts/legacy/harness_scaling/scale_trae_agent_hook_bugs.sh 15
        run_partial bytedance__trae-agent.e839e559 lm_hook_trae_on_init.yml 5
        run_partial bytedance__trae-agent.e839e559 lm_hook_trae_make_pre_hint.yml 10
        run_partial bytedance__trae-agent.e839e559 lm_hook_trae_on_before_action.yml 5
        run_partial bytedance__trae-agent.e839e559 lm_hook_trae_on_post_step.yml 4
        scripts/legacy/harness_scaling/scale_trae_agent_hook_bugs.sh 0
        ;;
    *)
        echo "unknown target: $target" >&2
        exit 2
        ;;
esac
