"""App Template project verification gates feature manifest recording."""

import subprocess
import json
from unittest.mock import patch

import pytest

from sandbox.app_scaffolder._verification import verify_app_template_project


def test_verification_requires_dependencies_before_running_project_checks(tmp_path):
    with patch("sandbox.app_scaffolder._verification.subprocess.run") as run:
        result = verify_app_template_project(
            tmp_path, dependencies_installed=False, committed=True, expected_commit="a" * 40,
        )
    assert not result.passed
    assert "dependency installation" in result.messages[0]
    run.assert_not_called()


def test_verification_runs_project_checks_and_requires_clean_unchanged_commit(tmp_path):
    results = [
        subprocess.CompletedProcess([], 0, "", ""),
        subprocess.CompletedProcess([], 0, "", ""),
        subprocess.CompletedProcess([], 0, "", ""),
        subprocess.CompletedProcess([], 0, "a" * 40 + "\n", ""),
        subprocess.CompletedProcess([], 0, "", ""),
    ]
    with patch("sandbox.app_scaffolder._verification.subprocess.run", side_effect=results) as run:
        result = verify_app_template_project(
            tmp_path, dependencies_installed=True, committed=True, expected_commit="a" * 40,
        )
    assert result.passed
    assert [call.args[0] for call in run.call_args_list[:3]] == [["pnpm", "typecheck"], ["pnpm", "build"], ["pnpm", "test"]]
    assert result.messages == ("typecheck passed", "production build passed", "project tests passed")


def test_failed_build_and_changed_head_prevent_verification(tmp_path):
    failure = subprocess.CompletedProcess([], 1, "", "broken build")
    with patch(
        "sandbox.app_scaffolder._verification.subprocess.run",
        side_effect=[subprocess.CompletedProcess([], 0, "", ""), failure],
    ):
        result = verify_app_template_project(
            tmp_path, dependencies_installed=True, committed=True, expected_commit="a" * 40,
        )
    assert not result.passed
    assert "production build failed" in result.messages[-1]

    results = [
        subprocess.CompletedProcess([], 0, "", ""),
        subprocess.CompletedProcess([], 0, "", ""),
        subprocess.CompletedProcess([], 0, "", ""),
        subprocess.CompletedProcess([], 0, "b" * 40 + "\n", ""),
    ]
    with patch("sandbox.app_scaffolder._verification.subprocess.run", side_effect=results):
        result = verify_app_template_project(
            tmp_path, dependencies_installed=True, committed=True, expected_commit="a" * 40,
        )
    assert not result.passed
    assert "HEAD changed" in result.messages[-1]


def test_failed_project_tests_prevent_recording(tmp_path):
    results = [subprocess.CompletedProcess([], 0, "", "")] * 2 + [
        subprocess.CompletedProcess([], 1, "broken test", ""),
    ]
    with patch("sandbox.app_scaffolder._verification.subprocess.run", side_effect=results) as run:
        result = verify_app_template_project(
            tmp_path, dependencies_installed=True, committed=True, expected_commit="a" * 40,
        )
    assert not result.passed
    assert "project tests failed" in result.messages[-1]
    assert len(run.call_args_list) == 3


@pytest.mark.parametrize("field,value", [("name", "unrelated-package"), ("version", "0.9.0")])
def test_mismatched_installed_package_cannot_claim_the_selected_feature_version(tmp_path, field, value):
    from pathlib import Path
    from projects_support import install_scaffold_packages
    from sandbox.app_scaffolder import AppScaffoldRequest, scaffold_app
    from sandbox.projects._registry import load_registry

    template = Path(__file__).resolve().parents[3] / "app-template"
    registry = load_registry(template)
    project = tmp_path / "my-app"
    scaffold_app(AppScaffoldRequest(
        project_name="my-app", project_dir=project, template_dir=template,
        db=False, auth=False, skills=False, install=False, git=False,
    ))
    install_scaffold_packages(project, registry, template)
    installed = project / "apps/web/node_modules/@repo/web/package.json"
    data = json.loads(installed.read_text())
    data[field] = value
    installed.write_text(json.dumps(data))
    with patch("sandbox.app_scaffolder._verification.subprocess.run") as run:
        result = verify_app_template_project(
            project, dependencies_installed=True, committed=True, expected_commit="a" * 40, registry=registry,
        )
    assert not result.passed
    assert "factory package could not be verified" in result.messages[-1]
    run.assert_not_called()
