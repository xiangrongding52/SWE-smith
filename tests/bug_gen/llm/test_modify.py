from types import SimpleNamespace

import pytest

from swesmith.bug_gen.llm.modify import filter_candidates


def _candidate(file_path: str, name: str, line_start: int = 1, line_end: int = 10):
    return SimpleNamespace(
        file_path=file_path,
        name=name,
        line_start=line_start,
        line_end=line_end,
    )


def test_filter_candidates_keeps_all_without_selection():
    candidates = [_candidate("repo/a.py", "first"), _candidate("repo/b.py", "second")]

    assert filter_candidates(candidates, None) == candidates


def test_filter_candidates_matches_repo_relative_file_and_entity_globs():
    selected = _candidate("clone/sweagent/agent/agents.py", "setup")
    wrong_entity = _candidate("clone/sweagent/agent/agents.py", "run")
    wrong_file = _candidate("clone/sweagent/tools/tools.py", "setup")
    selection = {
        "include": [
            {
                "files": ["sweagent/agent/*.py"],
                "entities": ["set*"],
            }
        ]
    }

    assert filter_candidates([selected, wrong_entity, wrong_file], selection) == [selected]


def test_filter_candidates_applies_excludes_after_includes():
    keep = _candidate("repo/sweagent/tools/parsing.py", "__call__")
    exclude = _candidate("repo/sweagent/tools/parsing.py", "debug_parser")
    selection = {
        "include": [{"files": ["sweagent/tools/parsing.py"]}],
        "exclude": [{"entities": ["debug_*"]}],
    }

    assert filter_candidates([keep, exclude], selection) == [keep]


def test_filter_candidates_can_exclude_abstract_one_line_entities():
    abstract_stub = _candidate("repo/agents.py", "step", line_end=1)
    implementation = _candidate("repo/agents.py", "step", line_end=20)
    selection = {
        "include": [
            {
                "files": ["agents.py"],
                "entities": ["step"],
                "min_source_lines": 2,
            }
        ]
    }

    assert filter_candidates([abstract_stub, implementation], selection) == [implementation]


@pytest.mark.parametrize(
    "config_name",
    [
        "lm_hook_on_init.yml",
        "lm_hook_make_pre_hint.yml",
        "lm_hook_on_before_action.yml",
        "lm_hook_on_post_step.yml",
    ],
)
def test_hook_configs_have_selection_and_metadata(config_name):
    import yaml

    with open(f"configs/bug_gen/{config_name}") as config_file:
        config = yaml.safe_load(config_file)

    assert config["strategy"].startswith("llm_hook_")
    assert config["metadata"]["hook_category"]
    assert config["candidate_selection"]["include"]
    assert "{{src_code}}" in config["instance"]
