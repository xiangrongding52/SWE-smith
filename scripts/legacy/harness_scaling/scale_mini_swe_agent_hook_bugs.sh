#!/usr/bin/env bash
set -euo pipefail

export PATH="/root/.local/bin:$PATH"

mini_rounds="${1:-2}"
mini_gen_workers="${GEN_WORKERS:-2}"
mini_val_workers="${VAL_WORKERS:-4}"
mini_repo="mini-swe-agent__mini-swe-agent.a83fcae8"
mini_stamp="$(date +%Y%m%d_%H%M%S)"
mini_log_dir="logs/hook_scale/mini_${mini_stamp}"
mini_all_patches="logs/bug_gen/${mini_repo}_lm_hook_patches.json"
mini_new_patches="logs/bug_gen/${mini_repo}_lm_hook_scale_${mini_stamp}_patches.json"

mkdir -p "$mini_log_dir"
IFS= read -r DEEPSEEK_API_KEY < deepseekapi.env || [[ -n "$DEEPSEEK_API_KEY" ]]
export DEEPSEEK_API_KEY

mini_configs=(
    lm_hook_mini_on_init.yml
    lm_hook_mini_make_pre_hint.yml
    lm_hook_mini_on_before_action.yml
    lm_hook_mini_on_post_step.yml
)

for ((mini_round = 1; mini_round <= mini_rounds; mini_round++)); do
    for mini_config in "${mini_configs[@]}"; do
        echo "round=$mini_round config=$mini_config"
        uv run python -m swesmith.bug_gen.llm.modify \
            "$mini_repo" \
            --config_file "configs/bug_gen/$mini_config" \
            --model deepseek/deepseek-v4-flash \
            --n_bugs 1 \
            --n_workers "$mini_gen_workers" \
            2>&1 | tee "${mini_log_dir}/round_${mini_round}_${mini_config%.yml}.log"
    done
done

uv run python -m swesmith.bug_gen.collect_patches "logs/bug_gen/$mini_repo" --type lm_hook

export MINI_ALL_PATCHES="$mini_all_patches"
export MINI_NEW_PATCHES="$mini_new_patches"
export MINI_REPO="$mini_repo"
uv run python - <<'PY'
import json
import os
from pathlib import Path

all_path = Path(os.environ["MINI_ALL_PATCHES"])
out_path = Path(os.environ["MINI_NEW_PATCHES"])
validation_dir = Path("logs/run_validation") / os.environ["MINI_REPO"]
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
out_path.with_name(out_path.stem + "_quality_rejected.json").write_text(json.dumps(rejected, indent=2))
print(f"selected={len(selected)} quality_rejected={len(rejected)}")
PY

mini_count="$(uv run python -c 'import json, os; print(len(json.load(open(os.environ["MINI_NEW_PATCHES"]))))')"
if [[ "$mini_count" -gt 0 ]]; then
    PYTHONUNBUFFERED=1 stdbuf -oL -eL uv run python -m swesmith.harness.valid \
        "$mini_new_patches" --workers "$mini_val_workers" \
        2>&1 | tee "${mini_log_dir}/validation.log"
fi

export MINI_SUMMARY="${mini_log_dir}/summary.json"
uv run python - <<'PY'
import json
import os
from collections import Counter
from pathlib import Path

items = json.loads(Path(os.environ["MINI_NEW_PATCHES"]).read_text())
validation_dir = Path("logs/run_validation") / os.environ["MINI_REPO"]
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
    "patch_file": os.environ["MINI_NEW_PATCHES"],
    "attempted": dict(attempted),
    "valid": dict(valid),
    "valid_total": len(valid_instances),
    "valid_instances": valid_instances,
}
Path(os.environ["MINI_SUMMARY"]).write_text(json.dumps(summary, indent=2))
Path("logs/mini_swe_agent_hook_scale_latest.json").write_text(json.dumps(summary, indent=2))
print(json.dumps(summary, indent=2))
PY

echo "complete summary=$MINI_SUMMARY"
