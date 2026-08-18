from swebench.harness.constants import FAIL_TO_PASS, PASS_TO_FAIL

import json

from swebench.harness.constants import PASS_TO_PASS

from swesmith.harness.gather import get_fail_to_pass, has_valid_report


def test_get_fail_to_pass_from_current_validation_report():
    results = {
        FAIL_TO_PASS: ["tests/test_agent.py::test_agent"],
        PASS_TO_FAIL: [],
    }

    assert get_fail_to_pass(results) == ["tests/test_agent.py::test_agent"]


def test_get_fail_to_pass_from_legacy_validation_report():
    results = {PASS_TO_FAIL: ["tests/test_agent.py::test_agent"]}

    assert get_fail_to_pass(results) == ["tests/test_agent.py::test_agent"]


def test_has_valid_report(tmp_path):
    instance_id = "repo.instance"
    report_dir = tmp_path / instance_id
    report_dir.mkdir()
    (report_dir / "report.json").write_text(
        json.dumps(
            {
                FAIL_TO_PASS: ["tests/test_agent.py::test_agent"],
                PASS_TO_PASS: ["tests/test_agent.py::test_other"],
            }
        )
    )

    assert has_valid_report(tmp_path, instance_id)


def test_has_valid_report_rejects_stale_task(tmp_path):
    instance_id = "repo.instance"
    report_dir = tmp_path / instance_id
    report_dir.mkdir()
    (report_dir / "report.json").write_text(
        json.dumps({FAIL_TO_PASS: [], PASS_TO_PASS: ["tests/test_agent.py::test_other"]})
    )

    assert not has_valid_report(tmp_path, instance_id)
