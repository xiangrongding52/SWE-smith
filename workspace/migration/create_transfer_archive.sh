#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$repo_root"
archive="${1:-/root/swe-smith-harness-transfer-20260817.tar.zst}"

tar --zstd -cf "$archive" \
    --exclude='__pycache__' \
    --exclude='*.pyc' \
    --exclude='.pytest_cache' \
    --exclude='logs/run_validation/deepseek_pro_pilot' \
    README.md LICENSE AGENTS.md pyproject.toml uv.lock setup.sh \
    configs docs scripts swesmith tests workspace/migration \
    workspace/trajectories_sft \
    logs/bug_gen logs/run_validation logs/task_insts logs/issue_gen \
    logs/run_evaluation logs/baseline_new_harness \
    logs/*_hook_scale_latest.json

archive_dir="$(dirname "$archive")"
archive_name="$(basename "$archive")"
(
    cd "$archive_dir"
    sha256sum "$archive_name" > "${archive_name}.sha256"
)
echo "archive=$archive"
du -h "$archive"
cat "${archive}.sha256"
