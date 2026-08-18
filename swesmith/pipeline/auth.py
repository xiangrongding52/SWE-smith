"""Credential loading without copying secrets into the repository."""

import json
import os
from pathlib import Path


def get_llm_api_key() -> str:
    """Return the relay key from the environment or the legacy Codex auth file."""
    key = os.environ.get("CODEX_RELAY_API_KEY") or os.environ.get(
        "SWESMITH_LLM_API_KEY"
    )
    if key:
        return key
    auth_file = Path(os.environ.get("CODEX_AUTH_FILE", "/root/codex/auth.json"))
    if auth_file.exists():
        return json.loads(auth_file.read_text())["OPENAI_API_KEY"]
    raise RuntimeError("Set CODEX_RELAY_API_KEY or SWESMITH_LLM_API_KEY")
