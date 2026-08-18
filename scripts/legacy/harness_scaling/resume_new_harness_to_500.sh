#!/usr/bin/env bash
set -euo pipefail

export PATH="/root/.local/bin:$PATH"

target="${1:?usage: resume_new_harness_to_500.sh agno|llama-agents|haystack}"
gen_workers="${GEN_WORKERS:-2}"
val_workers="${VAL_WORKERS:-1}"
stamp="$(date +%Y%m%d_%H%M%S)"
target_per_hook=125
llm_model="${SWESMITH_LLM_MODEL:-openai/gpt-5.6-luna}"
llm_api_base="${SWESMITH_LLM_API_BASE:-https://gmn.chuangzuoli.com/v1}"
llm_reasoning_effort="${SWESMITH_LLM_REASONING_EFFORT:-max}"
llm_timeout="${SWESMITH_LLM_TIMEOUT:-300}"

case "$target" in
    agno)
        repo="agno-agi__agno.32e5fb9c"
        configs=(lm_hook_agno_on_init.yml lm_hook_agno_make_pre_hint.yml lm_hook_agno_on_before_action.yml lm_hook_agno_on_post_step.yml)
        candidate_counts=(7 8 16 4)
        ;;
    llama-agents)
        repo="run-llama__llama-agents.b597b7ee"
        configs=(lm_hook_llama_agents_on_init.yml lm_hook_llama_agents_make_pre_hint.yml lm_hook_llama_agents_on_before_action.yml lm_hook_llama_agents_on_post_step.yml)
        candidate_counts=(7 6 3 4)
        ;;
    haystack)
        repo="deepset-ai__haystack.b8b5fd06"
        configs=(lm_hook_haystack_on_init.yml lm_hook_haystack_make_pre_hint.yml lm_hook_haystack_on_before_action.yml lm_hook_haystack_on_post_step.yml)
        candidate_counts=(6 7 9 8)
        ;;
    *) echo "unknown target: $target" >&2; exit 2 ;;
esac

if [[ ! -s deepseekapi.env ]]; then
    echo "deepseekapi.env is missing or empty" >&2
    exit 1
fi
IFS= read -r DEEPSEEK_API_KEY < deepseekapi.env || [[ -n "$DEEPSEEK_API_KEY" ]]
export DEEPSEEK_API_KEY
export DEEPSEEK_API_BASE="${DEEPSEEK_API_BASE:-https://api.deepseek.com}"
if [[ -z "${SWESMITH_LLM_API_KEY:-}" ]]; then
    SWESMITH_LLM_API_KEY="$(uv run python -c 'import json; print(json.load(open("/root/codex/auth.json"))["OPENAI_API_KEY"])')"
fi
export SWESMITH_LLM_API_KEY SWESMITH_LLM_API_BASE="$llm_api_base" \
    SWESMITH_LLM_REASONING_EFFORT="$llm_reasoning_effort" \
    SWESMITH_LLM_TIMEOUT="$llm_timeout"
if [[ -s github_token.env ]]; then
    IFS= read -r GITHUB_TOKEN < github_token.env || [[ -n "$GITHUB_TOKEN" ]]
    export GITHUB_TOKEN
fi

log_dir="logs/hook_scale/${target}_resume_${stamp}"
mkdir -p "$log_dir"
max_batches="${MAX_BATCHES_PER_HOOK:-160}"

collect_count() {
    uv run python -m swesmith.bug_gen.collect_patches "logs/bug_gen/$repo" --type lm_hook >/dev/null || true
    REPO_PATCHES="logs/bug_gen/${repo}_lm_hook_patches.json" REPO_HOOK="$1" uv run python - <<'PY'
import json, os
from pathlib import Path
p = Path(os.environ["REPO_PATCHES"])
if not p.exists():
    print(0)
else:
    print(sum(x.get("hook_category") == os.environ["REPO_HOOK"] for x in json.loads(p.read_text())))
PY
}

generate() {
    local config="$1" max_bugs="$2" log="$3" nonce="$4"
    echo "target=$target config=$config max_bugs=$max_bugs"
    for retry in 1 2 3; do
        if SWESMITH_GENERATION_NONCE="$nonce" PYTHONUNBUFFERED=1 stdbuf -oL -eL \
            uv run python -m swesmith.bug_gen.llm.modify \
            "$repo" --config_file "configs/bug_gen/$config" \
            --model "$llm_model" --n_bugs 1 \
            --n_workers "$gen_workers" --max_bugs "$max_bugs" 2>&1 | tee "$log"; then
            return 0
        fi
        echo "generation failed (attempt $retry/3), retrying $config" >&2
        sleep 5
    done
    return 1
}

for ((i=0; i<${#configs[@]}; i++)); do
    config="${configs[$i]}"
    case "$config" in
        *_on_init.yml) hook="on_init" ;;
        *_make_pre_hint.yml) hook="make_pre_hint" ;;
        *_on_before_action.yml) hook="on_before_action" ;;
        *_on_post_step.yml) hook="on_post_step" ;;
        *) echo "cannot infer hook from $config" >&2; exit 1 ;;
    esac
    current="$(collect_count "$hook")"
    remaining=$((target_per_hook - current))
    echo "target=$target hook=$hook existing=$current remaining=$((remaining>0 ? remaining : 0))"
    (( remaining > 0 )) || continue

    batch="${candidate_counts[$i]}"
    for ((round=1; round<=max_batches; round++)); do
        current="$(collect_count "$hook")"
        remaining=$((target_per_hook - current))
        (( remaining > 0 )) || break
        request="$batch"
        max_bugs=-1
        if (( remaining < batch )); then
            request="$remaining"
            max_bugs="$remaining"
        fi
        nonce="${target}-${hook}-${round}-${RANDOM}-$(date +%s%N)"
        generate "$config" "$max_bugs" "$log_dir/round_${round}_${hook}.log" "$nonce"
        updated="$(collect_count "$hook")"
        echo "target=$target hook=$hook batch=$round requested=$request count=$updated"
    done
done

all_patches="logs/bug_gen/${repo}_lm_hook_patches.json"
new_patches="logs/bug_gen/${repo}_lm_hook_resume_${stamp}_patches.json"
uv run python -m swesmith.bug_gen.collect_patches "logs/bug_gen/$repo" --type lm_hook
ALL_PATCHES="$all_patches" NEW_PATCHES="$new_patches" REPO="$repo" uv run python - <<'PY'
import json, os
from pathlib import Path
all_path, out_path = Path(os.environ["ALL_PATCHES"]), Path(os.environ["NEW_PATCHES"])
validation_dir = Path("logs/run_validation") / os.environ["REPO"]
selected, rejected = [], []
for item in json.loads(all_path.read_text()):
    if (validation_dir / item["instance_id"] / "report.json").exists():
        continue
    changed = sum(line.startswith(("+", "-")) and not line.startswith(("+++", "---")) for line in item["patch"].splitlines())
    (rejected if changed > 40 else selected).append(item)
out_path.write_text(json.dumps(selected, indent=2))
out_path.with_name(out_path.stem + "_quality_rejected.json").write_text(json.dumps(rejected, indent=2))
print(f"selected={len(selected)} quality_rejected={len(rejected)}")
PY

candidate_count="$(NEW_PATCHES="$new_patches" uv run python -c 'import json, os; print(len(json.load(open(os.environ["NEW_PATCHES"]))))')"
if (( candidate_count > 0 )); then
    PYTHONUNBUFFERED=1 stdbuf -oL -eL uv run python -m swesmith.harness.valid "$new_patches" --workers "$val_workers" 2>&1 | tee "$log_dir/validation.log"
fi

ALL_PATCHES="$all_patches" REPO="$repo" LOG_DIR="$log_dir" uv run python - <<'PY'
import json, os
from collections import Counter
from pathlib import Path
items = json.loads(Path(os.environ["ALL_PATCHES"]).read_text())
root = Path("logs/run_validation") / os.environ["REPO"]
attempted, valid = Counter(), Counter()
for item in items:
    hook = item.get("hook_category")
    attempted[hook] += 1
    report = root / item["instance_id"] / "report.json"
    if report.exists() and json.loads(report.read_text()).get("FAIL_TO_PASS"):
        valid[hook] += 1
summary = {"repo": os.environ["REPO"], "total": len(items), "attempted": dict(attempted), "valid": dict(valid), "valid_total": sum(valid.values())}
Path(os.environ["LOG_DIR"] + "/summary.json").write_text(json.dumps(summary, indent=2))
print(json.dumps(summary, indent=2))
PY

echo "complete target=$target summary=$log_dir/summary.json"
