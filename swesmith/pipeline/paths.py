"""Canonical project paths shared by production scripts."""

from pathlib import Path

from swesmith import REPO_DIR


PROJECT_ROOT = REPO_DIR
LOGS_DIR = PROJECT_ROOT / "logs"
WORKSPACE_DIR = PROJECT_ROOT / "workspace"
SFT_DIR = WORKSPACE_DIR / "trajectories_sft"
SWE_AGENT_DIR = WORKSPACE_DIR / "vendor" / "SWE-agent-upstream"
