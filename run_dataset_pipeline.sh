#!/usr/bin/env bash
set -euo pipefail

pipeline_root="$(cd "$(dirname "$0")" && pwd)"
cd "$pipeline_root"

mkdir -p logs/dataset_pipeline

PYTHONUNBUFFERED=1 stdbuf -oL -eL \
    uv run python scripts/dataset_pipeline.py \
    2>&1 | tee "${PIPELINE_LOG:-logs/dataset_pipeline/pipeline.log}"
