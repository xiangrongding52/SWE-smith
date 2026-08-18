#!/usr/bin/env bash
set -euo pipefail

export PATH="/root/.local/bin:$PATH"
repo="agentscope-ai__agentscope.3a4e2ae3"
gen_workers="${GEN_WORKERS:-2}"
val_workers="${VAL_WORKERS:-1}"
stamp="$(date +%Y%m%d_%H%M%S)"
configs=(
    lm_hook_agentscope_on_init.yml
    lm_hook_agentscope_make_pre_hint.yml
    lm_hook_agentscope_on_before_action.yml
    lm_hook_agentscope_on_post_step.yml
)

IFS= read -r DEEPSEEK_API_KEY < deepseekapi.env || [[ -n "$DEEPSEEK_API_KEY" ]]
export DEEPSEEK_API_KEY
log_dir="logs/hook_scale/agentscope_${stamp}"
all_patches="logs/bug_gen/${repo}_lm_hook_patches.json"
new_patches="logs/bug_gen/${repo}_lm_hook_scale_${stamp}_patches.json"
mkdir -p "$log_dir"

generate() {
    local config="$1"
    local max_bugs="${2:--1}"
    PYTHONUNBUFFERED=1 uv run python -m swesmith.bug_gen.llm.modify \
        "$repo" --config_file "configs/bug_gen/$config" \
        --model deepseek/deepseek-v4-flash --n_bugs 1 \
        --n_workers "$gen_workers" --max_bugs "$max_bugs"
}

# There are 23 selected hook entities. 21 complete rounds produce 483
# attempts; the three partial calls bring the total to exactly 500.
for ((round = 1; round <= 21; round++)); do
    for config in "${configs[@]}"; do
        generate "$config" 2>&1 | tee "${log_dir}/round_${round}_${config%.yml}.log"
    done
done
generate lm_hook_agentscope_on_before_action.yml 9 2>&1 | tee "${log_dir}/partial_before.log"
generate lm_hook_agentscope_on_post_step.yml 7 2>&1 | tee "${log_dir}/partial_post.log"
generate lm_hook_agentscope_on_init.yml 1 2>&1 | tee "${log_dir}/partial_init.log"

uv run python -m swesmith.bug_gen.collect_patches "logs/bug_gen/$repo" --type lm_hook
export SCALE_ALL_PATCHES="$all_patches" SCALE_NEW_PATCHES="$new_patches" SCALE_REPO="$repo"
uv run python - <<'PY'
import json
import os
from pathlib import Path

all_path = Path(os.environ["SCALE_ALL_PATCHES"])
out_path = Path(os.environ["SCALE_NEW_PATCHES"])
validation_dir = Path("logs/run_validation") / os.environ["SCALE_REPO"]
selected, rejected = [], []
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

export SCALE_SUMMARY="${log_dir}/summary.json"
uv run python - <<'PY'
import json
import os
from collections import Counter
from pathlib import Path

items = json.loads(Path(os.environ["SCALE_NEW_PATCHES"]).read_text())
validation_dir = Path("logs/run_validation") / os.environ["SCALE_REPO"]
attempted, valid, instances = Counter(), Counter(), []
for item in items:
    hook = item.get("hook_category")
    attempted[hook] += 1
    report_path = validation_dir / item["instance_id"] / "report.json"
    if not report_path.exists():
        continue
    report = json.loads(report_path.read_text())
    if report.get("FAIL_TO_PASS"):
        valid[hook] += 1
        instances.append({
            "instance_id": item["instance_id"],
            "hook_category": hook,
            "candidate": item.get("candidate"),
            "FAIL_TO_PASS": report["FAIL_TO_PASS"],
            "PASS_TO_PASS": len(report.get("PASS_TO_PASS", [])),
        })
summary = {
    "repo": os.environ["SCALE_REPO"], "attempted": dict(attempted),
    "valid": dict(valid), "valid_total": len(instances),
    "valid_instances": instances,
}
Path(os.environ["SCALE_SUMMARY"]).write_text(json.dumps(summary, indent=2))
Path(f"logs/{os.environ['SCALE_REPO']}_hook_scale_latest.json").write_text(
    json.dumps(summary, indent=2)
)
print(json.dumps(summary, indent=2))
PY
