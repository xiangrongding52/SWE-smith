#!/usr/bin/env bash
set -euo pipefail

export PATH="/root/.local/bin:$PATH"

scale_rounds="${1:-2}"
scale_gen_workers="${GEN_WORKERS:-4}"
scale_val_workers="${VAL_WORKERS:-4}"
scale_repo="SWE-agent__SWE-agent.3ea751c0"
scale_model="deepseek/deepseek-v4-flash"
scale_stamp="$(date +%Y%m%d_%H%M%S)"
scale_log_dir="logs/hook_scale/${scale_stamp}"
scale_all_patches="logs/bug_gen/${scale_repo}_lm_hook_patches.json"
scale_new_patches="logs/bug_gen/${scale_repo}_lm_hook_scale_${scale_stamp}_patches.json"
scale_summary="${scale_log_dir}/summary.json"

mkdir -p "$scale_log_dir"

if [[ ! -s deepseekapi.env ]]; then
    echo "deepseekapi.env is missing or empty" >&2
    exit 1
fi

IFS= read -r DEEPSEEK_API_KEY < deepseekapi.env || [[ -n "$DEEPSEEK_API_KEY" ]]
export DEEPSEEK_API_KEY

scale_configs=(
    lm_hook_on_init.yml
    lm_hook_make_pre_hint.yml
    lm_hook_on_before_action.yml
    lm_hook_on_post_step.yml
)

echo "scale_stamp=$scale_stamp rounds=$scale_rounds"
for ((scale_round = 1; scale_round <= scale_rounds; scale_round++)); do
    for scale_config in "${scale_configs[@]}"; do
        echo "round=$scale_round config=$scale_config"
        uv run python -m swesmith.bug_gen.llm.modify \
            "$scale_repo" \
            --config_file "configs/bug_gen/$scale_config" \
            --model "$scale_model" \
            --n_bugs 1 \
            --n_workers "$scale_gen_workers" \
            2>&1 | tee "${scale_log_dir}/round_${scale_round}_${scale_config%.yml}.log"
    done
done

uv run python -m swesmith.bug_gen.collect_patches \
    "logs/bug_gen/$scale_repo" \
    --type lm_hook

export SCALE_ALL_PATCHES="$scale_all_patches"
export SCALE_NEW_PATCHES="$scale_new_patches"
export SCALE_REPO="$scale_repo"
uv run python - <<'PY'
import json
import os
from collections import Counter
from pathlib import Path

all_path = Path(os.environ["SCALE_ALL_PATCHES"])
out_path = Path(os.environ["SCALE_NEW_PATCHES"])
validation_dir = Path("logs/run_validation") / os.environ["SCALE_REPO"]
items = json.loads(all_path.read_text())

selected = []
rejected = []
for item in items:
    report = validation_dir / item["instance_id"] / "report.json"
    if report.exists():
        continue
    patch_lines = item["patch"].splitlines()
    changed = sum(
        line.startswith(("+", "-")) and not line.startswith(("+++", "---"))
        for line in patch_lines
    )
    if changed > 40:
        rejected.append(
            {
                "instance_id": item["instance_id"],
                "hook_category": item.get("hook_category"),
                "changed_lines": changed,
                "reason": "patch_too_large",
            }
        )
        continue
    selected.append(item)

out_path.write_text(json.dumps(selected, indent=2))
out_path.with_name(out_path.stem + "_quality_rejected.json").write_text(
    json.dumps(rejected, indent=2)
)
print(f"new candidates selected={len(selected)} quality_rejected={len(rejected)}")
print("selected by hook:", dict(Counter(x.get("hook_category") for x in selected)))
PY

scale_candidate_count="$(uv run python -c 'import json, os; print(len(json.load(open(os.environ["SCALE_NEW_PATCHES"]))))')"
if [[ "$scale_candidate_count" -gt 0 ]]; then
    PYTHONUNBUFFERED=1 stdbuf -oL -eL uv run python -m swesmith.harness.valid \
        "$scale_new_patches" \
        --workers "$scale_val_workers" \
        2>&1 | tee "${scale_log_dir}/validation.log"
fi

export SCALE_SUMMARY="$scale_summary"
uv run python - <<'PY'
import json
import os
from collections import Counter
from pathlib import Path

patch_path = Path(os.environ["SCALE_NEW_PATCHES"])
validation_dir = Path("logs/run_validation") / os.environ["SCALE_REPO"]
items = json.loads(patch_path.read_text())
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
    "patch_file": str(patch_path),
    "attempted": dict(attempted),
    "valid": dict(valid),
    "valid_total": len(valid_instances),
    "valid_instances": valid_instances,
}
summary_path = Path(os.environ["SCALE_SUMMARY"])
summary_path.write_text(json.dumps(summary, indent=2))
Path("logs/swe_agent_hook_scale_latest.json").write_text(
    json.dumps({"summary": str(summary_path), **summary}, indent=2)
)
print(json.dumps(summary, indent=2))
PY

echo "complete summary=$scale_summary"
