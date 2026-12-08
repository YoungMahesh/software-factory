"""One selection rule for the Automation and Issue pages.

The matrix drives both entry points through their public interfaces against the
same synthetic effective catalog. Valid choices are accepted everywhere and an
unsupported option is rejected everywhere; ``unsupported_option`` and
``unknown_option_key`` are the intended change, because Automation activation
previously checked only that the model and Sign-in were non-empty.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from sandbox.apps._github_repos import CachedGitHubRepo, RepositoryCatalogCache
from sandbox.automations import (
    AutomationService,
    AutomationStore,
    ModelSelection,
    TaskCreate,
)
from sandbox.automations._selection import role_pair
from sandbox.issue_workspace import (
    InvalidModel,
    IssueUnavailable,
    IssueWorkspaceService,
    IssueWorkspaceStore,
)

CATALOG_ROWS = [
    {
        "provider": "codex",
        "model": "gpt-test",
        "label": "Codex · Test",
        "option_key": "reasoningEffort",
        "options": ["low", "high"],
        "default_option": "low",
    },
    {
        "provider": "claude",
        "model": "claude-test",
        "label": "Claude · Test",
        "option_key": "effort",
        "options": ["low", "high"],
        "default_option": "high",
    },
]
REPOSITORIES = RepositoryCatalogCache(
    org="acme",
    repos=[
        CachedGitHubRepo(
            full_name="acme/widgets",
            name="widgets",
            owner="acme",
            default_branch="main",
        )
    ],
)
VALID = {
    "provider": "codex",
    "sign_in_id": "codex-ready",
    "model": "gpt-test",
    "options": {"reasoningEffort": "high"},
}
ORCHESTRATOR = VALID
SUBAGENT = {
    "provider": "claude",
    "sign_in_id": "claude-ready",
    "model": "claude-test",
    "options": {"effort": "high"},
}
CASES = [
    pytest.param("valid", VALID, None, id="valid"),
    pytest.param(
        "valid_without_options", {**VALID, "options": {}}, None, id="no-options"
    ),
    pytest.param(
        "unknown_model",
        {**VALID, "model": "missing-model"},
        "not available",
        id="unknown-model",
    ),
    pytest.param(
        "wrong_provider",
        {**VALID, "provider": "claude"},
        "not available",
        id="wrong-provider",
    ),
    pytest.param(
        "unsupported_option",
        {**VALID, "options": {"reasoningEffort": "ultra"}},
        "reasoning option",
        id="unsupported-option",
    ),
    pytest.param(
        "unknown_option_key",
        {**VALID, "options": {"effort": "high"}},
        "reasoning option",
        id="unknown-option-key",
    ),
    pytest.param(
        "non_scalar_option",
        {**VALID, "options": {"reasoningEffort": ["high"]}},
        "scalar",
        id="non-scalar-option",
    ),
    pytest.param(
        "missing_sign_in", {**VALID, "sign_in_id": ""}, "Sign-in", id="missing-sign-in"
    ),
    pytest.param(
        "not_ready_sign_in",
        {**VALID, "sign_in_id": "codex-pending"},
        "Sign-in",
        id="not-ready-sign-in",
    ),
]


class FakeGitHub:
    """Serve one Issue and no dependency context to the Issue Workspace read."""

    def read_issue(self, repo: str, number: int) -> dict:
        return {
            "number": number,
            "title": "Selected Issue",
            "state": "open",
            "body": "Body",
            "html_url": f"https://github.com/{repo}/issues/{number}",
            "updated_at": "2026-12-07T00:00:00Z",
            "labels": [],
        }

    def get_repo_json(self, repo: str, path: str, params=None) -> list:
        return []


def ready(provider: str, sign_in: str) -> bool:
    return sign_in in {"codex-ready", "claude-ready"}


def issue_service(
    tmp_path, *, sign_in_ready=ready, model_catalog=lambda: CATALOG_ROWS
) -> IssueWorkspaceService:
    return IssueWorkspaceService(
        REPOSITORIES,
        "acme",
        FakeGitHub(),
        store=IssueWorkspaceStore(tmp_path / "issue.db"),
        model_catalog=model_catalog,
        sign_in_ready=sign_in_ready,
    )


def automation_service(
    tmp_path, *, sign_in_ready=ready, model_catalog=lambda: CATALOG_ROWS
):
    store = AutomationStore(tmp_path / "automation.db")
    service = AutomationService(
        store,
        repo_catalog=REPOSITORIES,
        allowed_org="acme",
        sign_in_ready=sign_in_ready,
        model_catalog=model_catalog,
    )
    return service


def run_task(service, selection, *, orchestrator=None, subagent=None):
    payload = {
        "name": "Task",
        "repo": "widgets",
        "prompt": "Work on the selected Issue",
        "models": [selection],
    }
    if orchestrator is not None or subagent is not None:
        payload.update(orchestrator=orchestrator, subagent=subagent)
    task = service.create(TaskCreate(**payload))
    task = service.store.set_task(
        type(task).model_validate(
            {
                **task.model_dump(),
                "readiness": {"ready": True, "detail": "checked", "checks": []},
                "image_digest": "sha256:abc",
            }
        )
    )
    return service.run_now(task.id)


@pytest.mark.parametrize("case_id,selection,needle", CASES)
def test_both_entry_points_agree_on_the_selection_rule(
    tmp_path, case_id, selection, needle
):
    issue = issue_service(tmp_path)
    automation = automation_service(tmp_path)

    if needle is None:
        assert (
            issue.start_session("widgets", 9, selection).model.model
            == selection["model"]
        )
        assert run_task(automation, selection).status == "queued"
        return

    with pytest.raises(InvalidModel) as rejected:
        issue.start_session("widgets", 9, selection)
    assert needle.casefold() in str(rejected.value).casefold()
    with pytest.raises(ValueError) as rejected:
        run_task(automation, selection)
    assert needle.casefold() in str(rejected.value).casefold()


def test_automation_rejects_a_role_pair_with_an_unsupported_option(tmp_path):
    automation = automation_service(tmp_path)

    with pytest.raises(ValueError, match="reasoning option"):
        run_task(
            automation,
            VALID,
            orchestrator=ORCHESTRATOR,
            subagent={**SUBAGENT, "options": {"effort": "ultra"}},
        )


def test_automation_rejects_a_role_pair_outside_the_catalog(tmp_path):
    automation = automation_service(tmp_path)

    with pytest.raises(ValueError, match="not available"):
        run_task(
            automation,
            VALID,
            orchestrator={**ORCHESTRATOR, "model": "missing-model"},
            subagent=SUBAGENT,
        )


def test_issue_workspace_reports_an_unconfigured_readiness_check_as_unavailable(
    tmp_path,
):
    service = issue_service(tmp_path, sign_in_ready=None)

    with pytest.raises(IssueUnavailable, match="readiness is not configured"):
        service.start_session("widgets", 9, VALID)


def test_automation_reports_an_unconfigured_readiness_check_as_a_selection_error(
    tmp_path,
):
    automation = automation_service(tmp_path, sign_in_ready=None)

    with pytest.raises(ValueError, match="Sign-in"):
        run_task(automation, VALID)


def test_issue_workspace_reports_a_failed_readiness_check_as_unavailable(tmp_path):
    def broken(provider, sign_in):
        raise RuntimeError("sign-in store unavailable")

    service = issue_service(tmp_path, sign_in_ready=broken)

    with pytest.raises(IssueUnavailable, match="could not be checked"):
        service.start_session("widgets", 9, VALID)


def test_issue_workspace_fails_closed_when_the_catalog_is_unavailable(tmp_path):
    def unavailable():
        raise RuntimeError("spec unavailable")

    service = issue_service(tmp_path, model_catalog=unavailable)

    with pytest.raises(IssueUnavailable, match="catalog is unavailable"):
        service.start_session("widgets", 9, VALID)


def test_issue_workspace_rejects_an_unknown_provider_before_the_catalog(tmp_path):
    service = issue_service(tmp_path)

    with pytest.raises(InvalidModel, match="supported Provider"):
        service.start_session("widgets", 9, {**VALID, "provider": "unknown"})


def test_role_pair_keeps_its_all_or_nothing_messages():
    selection = ModelSelection.model_validate(VALID)

    with pytest.raises(ValueError, match="Choose both an Orchestrator Model"):
        role_pair(selection, None)
    with pytest.raises(ValueError, match="Saved Orchestrator and Subagent models"):
        role_pair(
            None,
            None,
            task=SimpleNamespace(orchestrator=selection, subagent=None),
        )


def test_automation_keeps_its_task_sign_in_message(tmp_path):
    automation = automation_service(tmp_path, sign_in_ready=lambda *_: False)

    with pytest.raises(ValueError, match="Every configured Provider Sign-in"):
        run_task(automation, VALID)
