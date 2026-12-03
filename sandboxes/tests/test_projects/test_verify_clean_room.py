"""`projects verify` and the Clean-Room Run: where it sits, what a failure blocks, and Docker as a requirement."""

from __future__ import annotations

import pytest
from clean_room_support import FakeDocker, FakeLocalHealth
from clean_room_support import tools as clean_room_tools
from sandbox.projects._gate import CommandResult
from sandbox.projects._verify import verify_project
from sandbox.projects._verify_report import VerifyFailure, render_report
from verify_support import OWNER, REPO, TOKEN, FakeRunner, Harness, project_files


def run(harness: Harness, features=()):
    return verify_project(OWNER, REPO, list(features), acknowledge_test_failures=False, deps=harness.deps)


def test_the_clean_room_step_follows_the_gate_and_precedes_the_deploy_in_the_result_table(tmp_path):
    harness = Harness(tmp_path)
    report = run(harness)
    assert report.exit_code == 0
    assert [(s.name, s.status) for s in report.steps] == [
        ("install", "passed"), ("payload", "passed"), ("typecheck", "passed"), ("build", "passed"), ("tests", "passed"),
        ("clean-room", "passed"), ("deploy", "passed"), ("health", "passed"),
    ]
    text = render_report(report)
    assert "  clean-room PASSED   web built, database migrated, app started, /api/health ok (checks.database)" in text
    assert text.index("clean-room") < text.index("  deploy     PASSED")
    docker = harness.clean_room.docker
    assert docker.keys == ["compose version", "info", "build", "up database", "run migrate", "up web", "down"]
    assert harness.manifest_unchanged() is False  # recorded, after everything passed


def test_the_clean_room_runs_in_the_gates_checkout_which_is_removed_afterwards(tmp_path):
    harness = Harness(tmp_path)
    run(harness)
    gate_cwds = {call[1] for call in harness.runner.calls}
    clean_cwds = {call[1] for call in harness.clean_room.docker.calls[2:]}
    assert gate_cwds == clean_cwds and not next(iter(clean_cwds)).exists()


def test_the_clean_room_only_requires_the_database_check_when_the_project_has_the_database_feature(tmp_path):
    only_web = Harness(tmp_path, files=project_files(features=("web",)), runner=FakeRunner(features=("web",)))
    assert run(only_web).exit_code == 0
    assert only_web.clean_room.docker.keys[2:] == ["build", "up web", "down"]


@pytest.mark.parametrize("failing, stage", [("build", "build"), ("run migrate", "migrate"), ("up web", "start")])
def test_a_failing_clean_room_names_the_stage_blocks_recording_and_never_deploys(tmp_path, failing, stage):
    docker = FakeDocker({failing: CommandResult(1, f"boom in {failing} {TOKEN}")})
    harness = Harness(tmp_path, clean_room=clean_room_tools(docker))
    report = run(harness)
    assert (report.failed_stage, report.exit_code) == ("clean-room", 1)
    assert f"at its {stage} stage" in report.message and f"boom in {failing}" in report.message
    assert harness.manifest_unchanged() and harness.deploy.requests == []
    assert all(f.status == "not recorded" for f in report.features)
    assert [s.name for s in report.steps][-1] == "clean-room" and report.steps[-1].status == "failed"
    text = render_report(report)
    assert TOKEN not in text and "FAILED at clean-room: The Clean-Room Run failed" in text
    assert docker.keys[-1] == "down"


def test_a_failing_health_stage_blocks_recording(tmp_path):
    health = FakeLocalHealth({"status": "degraded", "checks": {"database": "unavailable"}})
    harness = Harness(tmp_path, clean_room=clean_room_tools(health=health))
    report = run(harness)
    assert report.failed_stage == "clean-room" and "at its health stage" in report.message
    assert "database=unavailable" in report.message
    assert harness.manifest_unchanged() and harness.deploy.requests == [] and harness.health.urls == []


def test_a_project_without_the_web_docker_files_reports_the_step_skipped_with_the_reason_and_still_verifies(tmp_path):
    harness = Harness(tmp_path, files=project_files(docker_files=False))
    report = run(harness)
    assert report.exit_code == 0
    step = next(s for s in report.steps if s.name == "clean-room")
    assert step.status == "skipped" and "the web feature's Docker files" in step.detail
    assert "clean-room SKIPPED" in render_report(report)
    assert harness.clean_room.docker.keys == ["compose version", "info"]


def test_docker_is_required_and_the_run_stops_before_fetching_anything_without_it(tmp_path):
    docker = FakeDocker({"info": CommandResult(1, "Cannot connect to the Docker daemon")})
    harness = Harness(tmp_path, clean_room=clean_room_tools(docker))
    report = run(harness)
    assert (report.failed_stage, report.exit_code) == ("preflight", 1)
    assert "Docker is required where verify runs" in report.message and "no flag to skip it" in report.message
    assert harness.project.fetched == [] and harness.runner.calls == [] and harness.deploy.requests == []
    assert harness.manifest_unchanged()


def test_the_docker_check_comes_after_the_deploy_preflight(tmp_path):
    def no_host() -> None:
        raise VerifyFailure("preflight", "no host")

    docker = FakeDocker()
    harness = Harness(tmp_path, clean_room=clean_room_tools(docker), preflight=no_host)
    assert run(harness).message == "no host" and docker.calls == []


def test_the_clean_room_gets_no_credential_that_the_operator_holds(tmp_path, monkeypatch):
    sentinels = {"GH_TOKEN": TOKEN, "AGE_PRIVATE_KEY": "AGE-SECRET-KEY-1SENTINEL", "RESOURCE_PLANE_SSH_KEY": "/keys/id",
                 "RESOURCE_PLANE_URL": "https://rp.example.test", "SSH_PRIVATE_KEY": "sentinel-key"}
    for key, value in sentinels.items():
        monkeypatch.setenv(key, value)
    docker = FakeDocker()
    clean = clean_room_tools(docker)
    clean.environ = None
    harness = Harness(tmp_path, clean_room=clean)
    assert run(harness).exit_code == 0
    assert len(docker.calls) >= 7
    for argv, _, env, _ in docker.calls:
        assert not sentinels.keys() & env.keys() and not any(v in " ".join((*argv, *env.values())) for v in sentinels.values())
    assert not any(any(v in (text or "") for v in sentinels.values()) for text in docker.env_files)
