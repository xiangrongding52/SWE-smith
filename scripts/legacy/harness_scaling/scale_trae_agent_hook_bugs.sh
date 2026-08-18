#!/usr/bin/env bash
set -euo pipefail

export PATH="/root/.local/bin:$PATH"

trae_rounds="${1:-2}"
trae_gen_workers="${GEN_WORKERS:-2}"
trae_val_workers="${VAL_WORKERS:-4}"
trae_repo="bytedance__trae-agent.e839e559"
trae_stamp="$(date +%Y%m%d_%H%M%S)"
trae_log_dir="logs/hook_scale/trae_${trae_stamp}"
trae_all_patches="logs/bug_gen/${trae_repo}_lm_hook_patches.json"
trae_new_patches="logs/bug_gen/${trae_repo}_lm_hook_scale_${trae_stamp}_patches.json"

mkdir -p "$trae_log_dir"
IFS= read -r DEEPSEEK_API_KEY < deepseekapi.env || [[ -n "$DEEPSEEK_API_KEY" ]]
export DEEPSEEK_API_KEY

trae_configs=(
    lm_hook_trae_on_init.yml
    lm_hook_trae_make_pre_hint.yml
    lm_hook_trae_on_before_action.yml
    lm_hook_trae_on_post_step.yml
)

for ((trae_round = 1; trae_round <= trae_rounds; trae_round++)); do
    for trae_config in "${trae_configs[@]}"; do
        echo "round=$trae_round config=$trae_config"
        uv run python -m swesmith.bug_gen.llm.modify \
            "$trae_repo" \
            --config_file "configs/bug_gen/$trae_config" \
            --model deepseek/deepseek-v4-flash \
            --n_bugs 1 \
            --n_workers "$trae_gen_workers" \
            2>&1 | tee "${trae_log_dir}/round_${trae_round}_${trae_config%.yml}.log"
    done
done

uv run python -m swesmith.bug_gen.collect_patches "logs/bug_gen/$trae_repo" --type lm_hook

export TRAE_ALL_PATCHES="$trae_all_patches"
export TRAE_NEW_PATCHES="$trae_new_patches"
export TRAE_REPO="$trae_repo"
uv run python - <<'PY'
import json
import os
from pathlib import Path

all_path = Path(os.environ["TRAE_ALL_PATCHES"])
out_path = Path(os.environ["TRAE_NEW_PATCHES"])
validation_dir = Path("logs/run_validation") / os.environ["TRAE_REPO"]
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

trae_count="$(uv run python -c 'import json, os; print(len(json.load(open(os.environ["TRAE_NEW_PATCHES"]))))')"
if [[ "$trae_count" -gt 0 ]]; then
    PYTHONUNBUFFERED=1 stdbuf -oL -eL uv run python -m swesmith.harness.valid \
        "$trae_new_patches" --workers "$trae_val_workers" \
        2>&1 | tee "${trae_log_dir}/validation.log"
fi

export TRAE_SUMMARY="${trae_log_dir}/summary.json"
uv run python - <<'PY'
import json
import os
from collections import Counter
from pathlib import Path

items = json.loads(Path(os.environ["TRAE_NEW_PATCHES"]).read_text())
validation_dir = Path("logs/run_validation") / os.environ["TRAE_REPO"]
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
    "patch_file": os.environ["TRAE_NEW_PATCHES"],
    "attempted": dict(attempted),
    "valid": dict(valid),
    "valid_total": len(valid_instances),
    "valid_instances": valid_instances,
}
Path(os.environ["TRAE_SUMMARY"]).write_text(json.dumps(summary, indent=2))
Path("logs/trae_agent_hook_scale_latest.json").write_text(json.dumps(summary, indent=2))
print(json.dumps(summary, indent=2))
PY

echo "complete summary=$TRAE_SUMMARY"
