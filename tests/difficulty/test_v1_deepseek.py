import json
from types import SimpleNamespace

import pytest

from swesmith.difficulty.v1_deepseek import (
    annotation_input,
    label_row,
    parse_annotation_response,
)


ANNOTATION = {
    "difficulty": "medium",
    "localization_scope": "single_file",
    "reasoning_types": ["state_lifecycle"],
    "issue_clarity": "high",
    "regression_risk": "medium",
    "confidence": 0.8,
    "evidence": "需要追踪状态。",
    "uncertainty": "",
}


def row():
    return {
        "instance_id": "task-1",
        "cohort": "current_enriched",
        "repo": "mirror/repo",
        "hook_category": "on_init",
        "solver_visible": {"problem_statement": "state is lost"},
        "audit_evidence": {"bug_patch": "diff"},
        "annotation": {},
    }


def test_annotation_input_excludes_blank_annotation_and_rejects_outcome():
    result = annotation_input(row())
    assert "annotation" not in result
    leaked = row()
    leaked["resolved"] = True
    with pytest.raises(ValueError, match="leaked"):
        annotation_input(leaked)


def test_response_requires_exact_schema_and_low_confidence_uncertainty():
    assert parse_annotation_response(json.dumps(ANNOTATION)) == ANNOTATION
    invalid = dict(ANNOTATION, confidence=0.5)
    with pytest.raises(ValueError, match="uncertainty"):
        parse_annotation_response(json.dumps(invalid))
    invalid = dict(ANNOTATION, extra=True)
    with pytest.raises(ValueError, match="keys"):
        parse_annotation_response(json.dumps(invalid))


def test_label_row_uses_json_mode_and_validates_result():
    captured = {}

    def completion(**kwargs):
        captured.update(kwargs)
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(ANNOTATION)))],
            usage=None,
            model="deepseek-v4-flash",
        )

    annotation, metadata = label_row(
        row(),
        model="openai/deepseek-v4-flash",
        api_base="https://example.test/v1",
        api_key="secret",
        completion_fn=completion,
    )
    assert annotation == ANNOTATION
    assert metadata["response_model"] == "deepseek-v4-flash"
    assert captured["temperature"] == 0
    assert captured["response_format"] == {"type": "json_object"}
