"""The Local Factory's saved tool report: read back, bounded, and never an error."""

import json

import pytest

from sandbox.host_config._tools import REPORT_FILENAME, read_tools_report

REPORT = {
    "generated_at": "2026-12-01T10:00:00.000Z",
    "tools": [
        {"name": "python", "tier": "required", "status": "ok", "detail": "3.12.1 (python3)"},
        {"name": "opencode", "tier": "detected", "status": "missing", "detail": "not installed; its features are gated", "hint": "Install it."},
        {"name": "bogus", "tier": "nope", "status": "ok", "detail": "dropped"},
        "not a tool",
    ],
}


def environ(tmp_path, **extra):
    return {"FACTORY_LOCAL_FACTORY": "1", "FACTORY_DATA_DIR": str(tmp_path), **extra}


def test_the_saved_report_is_returned_with_malformed_entries_dropped(tmp_path):
    (tmp_path / REPORT_FILENAME).write_text(json.dumps(REPORT))
    report = read_tools_report(environ(tmp_path))
    assert report["available"] is True and report["generated_at"] == REPORT["generated_at"]
    assert [tool["name"] for tool in report["tools"]] == ["python", "opencode"]
    assert report["tools"][1]["hint"] == "Install it." and "hint" not in report["tools"][0]


@pytest.mark.parametrize("content", [None, "not json", "[]", '{"tools": "x"}', "x" * 70000])
def test_a_missing_or_malformed_report_is_unavailable_not_an_error(tmp_path, content):
    if content is not None:
        (tmp_path / REPORT_FILENAME).write_text(content)
    assert read_tools_report(environ(tmp_path)) == {"available": False, "generated_at": None, "tools": []}


def test_a_factory_host_has_no_report_even_if_a_file_exists(tmp_path):
    (tmp_path / REPORT_FILENAME).write_text(json.dumps(REPORT))
    assert read_tools_report({"FACTORY_DATA_DIR": str(tmp_path)})["available"] is False
    assert read_tools_report({"FACTORY_LOCAL_FACTORY": "1"})["available"] is False


def test_long_text_is_truncated(tmp_path):
    long = {"name": "x" * 1000, "tier": "detected", "status": "missing", "detail": "d" * 1000}
    (tmp_path / REPORT_FILENAME).write_text(json.dumps({"tools": [long]}))
    tool = read_tools_report(environ(tmp_path))["tools"][0]
    assert len(tool["name"]) == 400 and len(tool["detail"]) == 400
