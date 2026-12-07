"""Issue workspace reads: authenticated, catalog/org-scoped, and independent of run readiness."""

from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from sandbox._auth import check_authentication
from sandbox.apps._github_repos import CachedGitHubRepo, RepositoryCatalogCache
from sandbox.automations import AutomationStore
from sandbox.automations._github import AutomationGitHub
from sandbox.issue_workspace import IssueWorkspaceService, create_router

CATALOG = RepositoryCatalogCache(
    org="acme",
    repos=[
        CachedGitHubRepo(
            full_name="acme/widgets",
            name="widgets",
            owner="acme",
            default_branch="main",
        ),
        CachedGitHubRepo(
            full_name="acme/other",
            name="other",
            owner="acme",
            default_branch="main",
        ),
    ],
)


def issue_row(
    number: int,
    *,
    repo: str = "acme/widgets",
    title: str = "Issue",
    state: str = "closed",
    labels: list[str] | None = None,
    body: str = "Full Markdown body",
):
    return {
        "number": number,
        "title": title,
        "state": state,
        "body": body,
        "html_url": f"https://github.com/{repo}/issues/{number}",
        "updated_at": "2026-12-07T00:00:00Z",
        "labels": [{"name": name} for name in (labels or [])],
    }


def dependency(number: int, *, repo: str = "acme/widgets", state: str = "open"):
    return {
        "number": number,
        "title": f"Dependency {number}",
        "state": state,
        "html_url": f"https://github.com/{repo}/issues/{number}",
    }


def handler_for(
    *,
    repo: str = "acme/widgets",
    row: dict | None = None,
    status: int = 200,
    blocked_by: list[dict] | None = None,
    blocking: list[dict] | None = None,
    dependency_status: int = 200,
):
    calls: list[str] = []

    def handler(request: httpx.Request):
        path = request.url.path
        calls.append(path)
        if path == f"/repos/{repo}/issues/9":
            if status != 200:
                return httpx.Response(status, json={"message": "synthetic failure"})
            return httpx.Response(200, json=row or issue_row(9, repo=repo))
        if path.endswith("/dependencies/blocked_by"):
            return httpx.Response(dependency_status, json=blocked_by or [])
        if path.endswith("/dependencies/blocking"):
            return httpx.Response(dependency_status, json=blocking or [])
        return httpx.Response(404, json={"message": "not found"})

    return handler, calls


def github_for(tmp_path, handler):
    return AutomationGitHub(
        SimpleNamespace(),
        AutomationStore(tmp_path / "automation.db"),
        token_resolver=lambda: "synthetic-token",
        http_transport=httpx.MockTransport(handler),
    )


def service_for(github, catalog=CATALOG):
    return IssueWorkspaceService(catalog, "acme", github)


def client_for(service, *, allowed=True):
    app = FastAPI()
    app.include_router(
        create_router(lambda: service, management_permission=lambda request: allowed)
    )
    return TestClient(app)


def test_route_reads_a_closed_unready_issue_with_both_dependency_directions(tmp_path):
    handler, calls = handler_for(
        row=issue_row(9, labels=["bug"], body="# Complete Markdown\n\nDetails"),
        blocked_by=[dependency(3, state="closed")],
        blocking=[dependency(11, repo="acme/other", state="open")],
    )
    client = client_for(service_for(github_for(tmp_path, handler)))

    response = client.get(
        "/api/issue-workspace/issue", params={"repo": "widgets", "number": 9}
    )

    assert response.status_code == 200
    detail = response.json()
    assert detail["repo"] == "acme/widgets"
    assert detail["number"] == 9
    assert detail["state"] == "closed"
    assert detail["labels"] == ["bug"]
    assert detail["body"] == "# Complete Markdown\n\nDetails"
    assert detail["url"] == "https://github.com/acme/widgets/issues/9"
    assert detail["fingerprint"]
    assert detail["fetched_at"]
    assert detail["blocked_by"][0]["number"] == 3
    assert detail["blocked_by"][0]["state"] == "closed"
    assert detail["blocking"][0]["repo"] == "acme/other"
    assert detail["dependencies_known"] is True
    assert calls == [
        "/repos/acme/widgets/issues/9",
        "/repos/acme/widgets/issues/9/dependencies/blocked_by",
        "/repos/acme/widgets/issues/9/dependencies/blocking",
    ]


def test_route_reads_catalogued_cross_repository_context(tmp_path):
    handler, _calls = handler_for(
        repo="acme/other",
        row=issue_row(9, repo="acme/other", title="Other repository context"),
    )

    response = client_for(service_for(github_for(tmp_path, handler))).get(
        "/api/issue-workspace/issue", params={"repo": "acme/other", "number": 9}
    )

    assert response.status_code == 200
    assert response.json()["repo"] == "acme/other"
    assert response.json()["title"] == "Other repository context"


def test_route_denies_repositories_outside_the_org_and_infrastructure_repos(tmp_path):
    handler, calls = handler_for()
    client = client_for(service_for(github_for(tmp_path, handler)))

    outside = client.get(
        "/api/issue-workspace/issue", params={"repo": "outside/widgets", "number": 9}
    )
    infra = client.get(
        "/api/issue-workspace/issue", params={"repo": "acme/config", "number": 9}
    )
    uncatalogued = client.get(
        "/api/issue-workspace/issue", params={"repo": "acme/unknown", "number": 9}
    )

    assert outside.status_code == 403
    assert "organization" in outside.json()["detail"]
    assert infra.status_code == 403
    assert uncatalogued.status_code == 403
    assert "Catalog" in uncatalogued.json()["detail"]
    assert calls == []


@pytest.mark.parametrize("status,expected", [(404, 404), (410, 404), (403, 403)])
def test_route_returns_useful_missing_and_inaccessible_issue_details(
    tmp_path, status, expected
):
    handler, _calls = handler_for(status=status)

    response = client_for(service_for(github_for(tmp_path, handler))).get(
        "/api/issue-workspace/issue", params={"repo": "widgets", "number": 9}
    )

    assert response.status_code == expected
    assert response.json()["detail"]
    assert "#9" in response.json()["detail"] or "Issue" in response.json()["detail"]


def test_route_rejects_pull_request_items_and_invalid_numbers(tmp_path):
    handler, _calls = handler_for(
        row={**issue_row(9), "pull_request": {"url": "https://api.github.com/pulls/9"}}
    )
    client = client_for(service_for(github_for(tmp_path, handler)))

    pull_request = client.get(
        "/api/issue-workspace/issue", params={"repo": "widgets", "number": 9}
    )
    invalid = client.get(
        "/api/issue-workspace/issue", params={"repo": "widgets", "number": 0}
    )

    assert pull_request.status_code == 404
    assert invalid.status_code == 422


def test_route_keeps_the_issue_readable_when_dependency_context_is_unavailable(
    tmp_path,
):
    handler, _calls = handler_for(
        row=issue_row(9, state="open", labels=["ready-for-agent"]),
        dependency_status=403,
    )

    response = client_for(service_for(github_for(tmp_path, handler))).get(
        "/api/issue-workspace/issue", params={"repo": "widgets", "number": 9}
    )

    assert response.status_code == 200
    detail = response.json()
    assert detail["state"] == "open"
    assert detail["blocked_by"] == []
    assert detail["blocking"] == []
    assert detail["dependencies_known"] is False
    assert detail["dependency_error"]


def test_route_reports_a_missing_github_connection_as_unavailable(tmp_path):
    handler, _calls = handler_for(row=issue_row(9, state="open"))
    github = AutomationGitHub(
        SimpleNamespace(),
        AutomationStore(tmp_path / "automation.db"),
        token_resolver=lambda: None,
        http_transport=httpx.MockTransport(handler),
    )

    response = client_for(service_for(github)).get(
        "/api/issue-workspace/issue", params={"repo": "widgets", "number": 9}
    )

    assert response.status_code == 502
    assert "GitHub connection" in response.json()["detail"]


def test_route_uses_the_real_dashboard_basic_authentication(monkeypatch, tmp_path):
    monkeypatch.setenv("WEB_UI_USERNAME", "operator")
    monkeypatch.setenv("WEB_UI_PASSWORD", "synthetic-password")
    handler, calls = handler_for(row=issue_row(9, state="open"))
    service = service_for(github_for(tmp_path, handler))
    app = FastAPI()
    app.include_router(
        create_router(lambda: service, management_permission=check_authentication)
    )
    client = TestClient(app)

    assert (
        client.get(
            "/api/issue-workspace/issue", params={"repo": "widgets", "number": 9}
        ).status_code
        == 401
    )
    assert (
        client.get(
            "/api/issue-workspace/issue",
            params={"repo": "widgets", "number": 9},
            headers={"Authorization": "Basic b3BlcmF0b3I6d3Jvbmc="},
        ).status_code
        == 401
    )
    authorized = client.get(
        "/api/issue-workspace/issue",
        params={"repo": "widgets", "number": 9},
        auth=("operator", "synthetic-password"),
    )
    assert authorized.status_code == 200
    assert calls  # the authorized read reached the GitHub seam
