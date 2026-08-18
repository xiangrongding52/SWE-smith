#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "$0")/../.." && pwd)"
stamp="$(date +%Y%m%d)"
archive="${1:-/root/swe-smith-sft-training-${stamp}.tar.zst}"
archive_dir="$(dirname "$archive")"
archive_name="$(basename "$archive")"

cd "$repo_root"

# This is a source/data snapshot, not a clone of the full execution machine.
# Docker data lives outside the repository. Local target-repository clones,
# virtualenvs, caches, credentials, and VCS metadata are intentionally omitted.
tar --zstd -cf "$archive" \
    --transform='s,^\./,SWE-smith/,' \
    --exclude='./.git' \
    --exclude='./.venv' \
    --exclude='./.pytest_cache' \
    --exclude='./**/__pycache__' \
    --exclude='./**/*.pyc' \
    --exclude='./github_token.env' \
    --exclude='./deepseekapi.env' \
    --exclude='./deepseek.env' \
    --exclude='./workspace/repos' \
    --exclude='./workspace/vendor/SWE-agent-upstream/.git' \
    --exclude='./workspace/vendor/SWE-agent-upstream/.venv' \
    --exclude='./workspace/vendor/SWE-agent-upstream/trajectories' \
    --exclude='./workspace/vendor/SWE-agent-upstream/trajectories_current' \
    --exclude='./workspace/trajectories_sft.corrupt-*' \
    --exclude='./workspace/trajectories_sft_runs' \
    .

(
    cd "$archive_dir"
    sha256sum "$archive_name" > "${archive_name}.sha256"
    tar --zstd -tf "$archive_name" > "${archive_name}.contents.txt"
)

echo "archive=$archive"
du -h "$archive"
cat "${archive}.sha256"
