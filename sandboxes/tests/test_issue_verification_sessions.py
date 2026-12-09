"""Verification sessions through the authenticated Issue workspace routes."""

from __future__ import annotations

from types import SimpleNamespace

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sandbox._auth import check_authentication
from sandbox.apps._github_repos import CachedGitHubRepo, RepositoryCatalogCache
from sandbox.automations import AutomationStore
from sandbox.automations._github import AutomationGitHub
from sandbox.issue_workspace import IssueWorkspaceService, SessionConflict, create_router
from sandbox.issue_workspace._store import IssueWorkspaceStore

CATALOG = RepositoryCatalogCache(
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
MODELS = [
    {
        "provider": "codex",
        "model": "gpt-verification",
        "option_key": "reasoningEffort",
        "options": ["low", "high"],
        "default_option": "low",
    },
    {
        "provider": "claude",
        "model": "claude-verification",
        "option_key": "effort",
        "options": ["low", "high"],
        "default_option": "high",
    },
    {
        "provider": "opencode",
        "model": "opencode-go/deepseek-v4.1-flash",
        "option_key": "variant",
        "options": ["low", "high", "max"],
        "default_option": "high",
    },
]
MODEL = {
    "provider": "codex",
    "sign_in_id": "sign-in-1",
    "model": "gpt-verification",
    "options": {"reasoningEffort": "high"},
}


def issue_row(number=9, *, repo="acme/widgets", body="Full Markdown body"):
    return {
        "number": number,
        "title": "Verify this Issue",
        "state": "open",
        "body": body,
        "html_url": f"https://github.com/{repo}/issues/{number}",
        "updated_at": "2026-12-07T00:00:00Z",
        "labels": [{"name": "bug"}],
    }


def handler_for(*, status=200, repo="acme/widgets", number=9):
    calls: list[tuple[str, str]] = []

    def handler(request: httpx.Request):
        calls.append((request.method, request.url.path))
        if request.url.path == f"/repos/{repo}/issues/{number}":
            if status != 200:
                return httpx.Response(status, json={"message": "synthetic"})
            return httpx.Response(200, json=issue_row(number, repo=repo))
        if request.url.path.endswith("/dependencies/blocked_by"):
            return httpx.Response(200, json=[])
        if request.url.path.endswith("/dependencies/blocking"):
            return httpx.Response(200, json=[])
        return httpx.Response(404, json={"message": "not found"})

    return handler, calls


def github_for(tmp_path, handler):
    return AutomationGitHub(
        SimpleNamespace(),
        AutomationStore(tmp_path / "factory.db"),
        token_resolver=lambda: "synthetic-token",
        http_transport=httpx.MockTransport(handler),
    )


def service_for(tmp_path, handler, *, sign_in_ready=None, store=None, catalog=CATALOG):
    return IssueWorkspaceService(
        catalog,
        "acme",
        github_for(tmp_path, handler),
        store=store or IssueWorkspaceStore(tmp_path / "factory.db"),
        model_catalog=lambda: MODELS,
        sign_in_ready=sign_in_ready
        or (
            lambda provider, sign_in: sign_in == "sign-in-1"
            or (provider == "opencode" and sign_in == "opencode")
        ),
    )


def client_for(service, *, auth=lambda request: True):
    app = FastAPI()
    app.include_router(create_router(lambda: service, management_permission=auth))
    return TestClient(app)


def start(client, model=None, repo="widgets", number=9):
    return client.post(
        "/api/issue-workspace/sessions",
        json={"repo": repo, "number": number, "model": model or MODEL},
    )


def test_start_records_the_issue_version_and_selected_model_and_reuses_the_active_session(
    tmp_path,
):
    handler, calls = handler_for()
    client = client_for(service_for(tmp_path, handler))

    first = start(client)
    second = start(client)

    assert first.status_code == 200
    session = first.json()
    assert session["state"] == "queued"
    assert session["repo"] == "acme/widgets"
    assert session["number"] == 9
    assert session["issue_version"]["title"] == "Verify this Issue"
    assert session["issue_version"]["body"] == "Full Markdown body"
    assert session["issue_version"]["labels"] == ["bug"]
    assert session["issue_version"]["fingerprint"]
    assert session["model"] == MODEL
    assert session["baseline"] is None
    assert second.status_code == 200 and second.json()["id"] == session["id"]
    assert [path for method, path in calls if method == "GET"].count(
        "/repos/acme/widgets/issues/9"
    ) == 1


def test_start_rejects_an_unavailable_model_without_contacting_github(tmp_path):
    handler, calls = handler_for()
    invalid_model = {**MODEL, "model": "not-in-the-catalog"}
    unavailable_sign_in = {**MODEL, "sign_in_id": "sign-in-2"}
    client = client_for(service_for(tmp_path, handler))

    invalid = start(client, invalid_model)
    unavailable = start(client, unavailable_sign_in)

    assert invalid.status_code == 400
    assert "not available" in invalid.json()["detail"]
    assert unavailable.status_code == 400
    assert "Sign-in" in unavailable.json()["detail"]
    assert calls == []


def test_start_denies_repositories_outside_the_catalog_and_org(tmp_path):
    handler, calls = handler_for()
    client = client_for(service_for(tmp_path, handler))

    response = start(client, repo="outside/widgets")

    assert response.status_code == 403
    assert calls == []


def test_start_maps_github_unavailability_to_502(tmp_path):
    handler, _calls = handler_for(status=503)
    response = start(client_for(service_for(tmp_path, handler)))

    assert response.status_code == 502
    assert response.json()["detail"]


def test_plain_gets_read_durable_state_without_contacting_github_or_t3(tmp_path):
    handler, calls = handler_for()
    service = service_for(tmp_path, handler)
    client = client_for(service)
    session = start(client).json()
    calls.clear()

    by_id = client.get(f"/api/issue-workspace/sessions/{session['id']}")
    by_issue = client.get(
        "/api/issue-workspace/sessions", params={"repo": "widgets", "number": 9}
    )
    progress = client.get(f"/api/issue-workspace/sessions/{session['id']}/progress")

    assert by_id.status_code == 200 and by_id.json()["id"] == session["id"]
    assert by_issue.status_code == 200 and by_issue.json()["id"] == session["id"]
    assert progress.status_code == 200
    assert progress.json()["session"]["id"] == session["id"]
    assert progress.json()["run"] is None
    assert progress.json()["publication"] is None
    assert calls == []


def test_unknown_sessions_are_404_and_invalid_lookups_are_400(tmp_path):
    handler, _calls = handler_for()
    client = client_for(service_for(tmp_path, handler))

    assert client.get("/api/issue-workspace/sessions/unknown").status_code == 404
    assert (
        client.get(
            "/api/issue-workspace/sessions", params={"repo": "widgets", "number": 0}
        ).status_code
        == 422
    )


def test_active_session_is_null_for_an_issue_without_one(tmp_path):
    handler, _calls = handler_for()
    response = client_for(service_for(tmp_path, handler)).get(
        "/api/issue-workspace/sessions", params={"repo": "widgets", "number": 9}
    )

    assert response.status_code == 200
    assert response.json() is None


def test_route_requires_dashboard_authentication(monkeypatch, tmp_path):
    monkeypatch.setenv("WEB_UI_USERNAME", "operator")
    monkeypatch.setenv("WEB_UI_PASSWORD", "synthetic-password")
    handler, _calls = handler_for()
    client = client_for(service_for(tmp_path, handler), auth=check_authentication)

    assert (
        client.get(
            "/api/issue-workspace/sessions", params={"repo": "widgets", "number": 9}
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/issue-workspace/sessions",
            json={"repo": "widgets", "number": 9, "model": MODEL},
        ).status_code
        == 401
    )
    authorized = client.post(
        "/api/issue-workspace/sessions",
        json={"repo": "widgets", "number": 9, "model": MODEL},
        auth=("operator", "synthetic-password"),
    )
    assert authorized.status_code == 200


def test_session_state_survives_store_reopen(tmp_path):
    handler, _calls = handler_for()
    db = tmp_path / "factory.db"
    client = client_for(service_for(tmp_path, handler, store=IssueWorkspaceStore(db)))
    session = start(client).json()

    reopened = IssueWorkspaceStore(db).require(session["id"])

    assert reopened.state == "queued"
    assert reopened.issue_version.fingerprint == session["issue_version"]["fingerprint"]
    assert reopened.model.model == "gpt-verification"


def test_session_conflicts_map_to_409(tmp_path):
    handler, _calls = handler_for()
    service = service_for(tmp_path, handler)
    client = client_for(service)

    def conflict(_session_id):
        raise SessionConflict("The verification round is stale")

    service.progress = conflict
    response = client.get("/api/issue-workspace/sessions/any/progress")

    assert response.status_code == 409
    assert response.json()["detail"] == "The verification round is stale"


def test_route_reports_preparation_failure_and_model_pause_without_external_reads(tmp_path):
    from datetime import datetime, timezone

    handler, calls = handler_for()
    store = IssueWorkspaceStore(tmp_path / "factory.db")
    client = client_for(service_for(tmp_path, handler, store=store))
    first = start(client).json()
    claimed, fence = store.claim_queued(
        "worker", datetime.now(timezone.utc)
    )
    store.update_session(
        claimed.id, fence=fence, state="failed", failure_stage="preparation",
        error="Latest main preparation failed: no remote main branch",
        finished_at="2026-12-07T01:00:00Z",
    )
    store.release(claimed.id, fence)
    calls.clear()

    failed = client.get(f"/api/issue-workspace/sessions/{first['id']}")
    assert failed.status_code == 200
    assert failed.json()["state"] == "failed"
    assert failed.json()["failure_stage"] == "preparation"
    assert "no remote main branch" in failed.json()["error"]
    assert failed.json()["findings"] is None
    assert calls == []

    paused = start(client).json()
    claimed, fence = store.claim_queued(
        "worker", datetime.now(timezone.utc)
    )
    store.update_session(
        claimed.id, fence=fence, state="needs_decision",
        error="The selected Provider Sign-in is unavailable; choose another Sign-in",
    )
    store.release(claimed.id, fence)
    paused = client.get(f"/api/issue-workspace/sessions/{paused['id']}")
    assert paused.status_code == 200
    assert paused.json()["state"] == "needs_decision"
    assert "choose another Sign-in" in paused.json()["error"]


def test_review_accepts_opencode_go_with_a_supported_variant(tmp_path):
    handler, _calls = handler_for()
    client = client_for(service_for(tmp_path, handler))

    response = start(
        client,
        model={
            "provider": "opencode",
            "sign_in_id": "opencode",
            "model": "opencode-go/deepseek-v4.1-flash",
            "options": {"variant": "high"},
        },
    )

    assert response.status_code == 200
    assert response.json()["model"] == {
        "provider": "opencode",
        "sign_in_id": "opencode",
        "model": "opencode-go/deepseek-v4.1-flash",
        "options": {"variant": "high"},
    }
