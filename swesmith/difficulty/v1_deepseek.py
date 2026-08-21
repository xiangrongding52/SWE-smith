"""Isolated DeepSeek Flash annotator for the V1 Annotator-B packet."""

from __future__ import annotations

import json
import urllib.request
from typing import Any, Callable

from swesmith.difficulty.v1 import validate_annotation


PROMPT_VERSION = "swesmith-difficulty-annotator-b-v1"

SYSTEM_PROMPT = """You are Annotator B in a software-engineering task difficulty study.
Judge the expected difficulty for a competent coding agent to locate, repair, and verify the bug.
You must not infer model performance: no trajectories, resolved labels, or another annotator's work are provided.

The solver_visible section is what the coding agent effectively receives. The audit_evidence section contains
the synthetic bug patch and metadata for auditing. The patch was NOT visible to the solver. Do not call a task
simple merely because the gold bug patch changes one line. Judge localization and verification from solver_visible,
then use audit_evidence only to understand the bug mechanism and regression surface.

difficulty:
- simple: issue/tests directly narrow the bug to a local entity; mostly local condition, value, assignment, or omitted call.
- medium: requires tracing multiple methods/state transitions in a file/module, an internal API contract, or multiple validations.
- hard: cross-module/framework-internal reasoning, async/concurrency, long lifecycle state, tool/message protocols, or high-risk alternatives.
- cannot_judge: supplied evidence is insufficient or conflicting.

localization_scope: single_entity, single_file, single_module, cross_module, cannot_judge.
reasoning_types: one or more of control_flow, data_flow, state_lifecycle, error_handling,
async_concurrency, api_contract, tool_protocol, context_management. Use only cannot_judge if unknowable.
issue_clarity and regression_risk: low, medium, high, cannot_judge.
confidence: 0 to 1. If below 0.8, uncertainty must explain why.

Return exactly one JSON object with these keys and no markdown:
{"difficulty":"...","localization_scope":"...","reasoning_types":["..."],
 "issue_clarity":"...","regression_risk":"...","confidence":0.0,
 "evidence":"concise Chinese evidence","uncertainty":"concise Chinese uncertainty or empty string"}
"""


def annotation_input(row: dict) -> dict:
    """Return only the frozen B-task evidence; reject outcome-like fields."""
    forbidden = {"resolved", "traj_id", "roll", "messages", "model"}
    leaked = sorted(forbidden & set(row))
    if leaked:
        raise ValueError(f"Annotator-B input leaked outcome fields: {leaked}")
    return {
        "instance_id": row["instance_id"],
        "cohort": row["cohort"],
        "repo": row.get("repo"),
        "hook_category": row.get("hook_category"),
        "solver_visible": row["solver_visible"],
        "audit_evidence": row["audit_evidence"],
    }


def parse_annotation_response(content: str) -> dict:
    try:
        annotation = json.loads(content)
    except json.JSONDecodeError as exc:
        raise ValueError("DeepSeek response is not valid JSON") from exc
    if not isinstance(annotation, dict):
        raise ValueError("DeepSeek response must be a JSON object")
    expected = {
        "difficulty",
        "localization_scope",
        "reasoning_types",
        "issue_clarity",
        "regression_risk",
        "confidence",
        "evidence",
        "uncertainty",
    }
    if set(annotation) != expected:
        raise ValueError(
            f"DeepSeek response keys do not match schema: {sorted(set(annotation) ^ expected)}"
        )
    validate_annotation(annotation)
    if float(annotation["confidence"]) < 0.8 and not str(annotation["uncertainty"]).strip():
        raise ValueError("low-confidence annotation must explain uncertainty")
    return annotation


def label_row(
    row: dict,
    *,
    model: str,
    api_base: str,
    api_key: str,
    completion_fn: Callable[..., Any] | None = None,
) -> tuple[dict, dict]:
    if completion_fn is None:
        import litellm

        litellm.drop_params = True
        litellm.suppress_debug_info = True
        completion_fn = litellm.completion
    response = completion_fn(
        model=model,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": json.dumps(annotation_input(row), ensure_ascii=False),
            },
        ],
        api_base=api_base,
        api_key=api_key,
        temperature=0,
        max_tokens=900,
        response_format={"type": "json_object"},
        timeout=180,
    )
    content = response.choices[0].message.content or ""
    annotation = parse_annotation_response(content)
    usage = getattr(response, "usage", None)
    usage_dict = usage.model_dump() if hasattr(usage, "model_dump") else {}
    return annotation, {"usage": usage_dict, "response_model": getattr(response, "model", None)}


def label_row_http(
    row: dict,
    *,
    model: str,
    api_base: str,
    api_key: str,
    timeout: float = 180,
) -> tuple[dict, dict]:
    """Call an OpenAI-compatible endpoint without provider-specific SDK routing."""
    endpoint = api_base.rstrip("/")
    if endpoint.endswith("/v1"):
        endpoint += "/chat/completions"
    else:
        endpoint += "/chat/completions"
    provider_model = model.split("/", 1)[-1] if model.startswith("deepseek/") else model
    payload = {
        "model": provider_model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": json.dumps(annotation_input(row), ensure_ascii=False)},
        ],
        "temperature": 0,
        "max_tokens": 3000,
        "response_format": {"type": "json_object"},
    }
    request = urllib.request.Request(
        endpoint,
        data=json.dumps(payload, ensure_ascii=False).encode(),
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
        result = json.loads(response.read())
    choices = result.get("choices") or []
    if not choices:
        raise ValueError(f"DeepSeek response has no choices: {result.get('error')}")
    content = ((choices[0].get("message") or {}).get("content")) or ""
    annotation = parse_annotation_response(content)
    return annotation, {
        "usage": result.get("usage") or {},
        "response_model": result.get("model"),
        "response_id": result.get("id"),
    }
