"""`projects verify` keeps the Clean-Room Run frozen and does not require Docker."""

from __future__ import annotations

import pytest
from clean_room_support import FakeDocker, FakeLocalHealth
from clean_room_support import tools as clean_room_tools
from sandbox.projects._gate import CommandResult
from sandbox.projects._verify import verify_project
from sandbox.projects._verify_report import VerifyFailure, render_report
from verify_support import OWNER, REPO, TOKEN, FakeRunner, Harness, project_files


def run(harness: Harness, features=()):
    return verify_project(OWNER, REPO, list(features), deps=harness.deps)


def test_the_clean_room_step_is_reported_skipped_as_frozen_without_calling_docker(tmp_path):
    harness = Harness(tmp_path)
    report = run(harness)
    assert report.exit_code == 0
    assert [(s.name, s.status) for s in report.steps] == [
        ("install", "passed"), ("payload", "passed"), ("typecheck", "passed"), ("build", "passed"),
        ("clean-room", "skipped"), ("deploy", "passed"), ("health", "passed"),
    ]
    text = render_report(report)
    assert "  clean-room SKIPPED  frozen (ADR 0144 amendment)" in text
    assert text.index("clean-room") < text.index("  deploy     PASSED")
    assert harness.clean_room.docker.calls == []
    assert harness.manifest_unchanged() is False  # recorded, after everything passed


def test_docker_failure_does_not_block_verify_or_call_docker(tmp_path):
    docker = FakeDocker({"info": CommandResult(1, "Docker unavailable")})
    harness = Harness(tmp_path, clean_room=clean_room_tools(docker))
    report = run(harness)
    assert report.exit_code == 0
    assert docker.calls == []
