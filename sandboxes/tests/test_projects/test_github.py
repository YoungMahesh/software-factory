"""Project repository lookup through the shared GitHub seam."""

from __future__ import annotations

import pytest

from github_transport_support import ScriptedTransport, json_response, redirect_response
from sandbox.github import GitHubClient
from sandbox.projects import _github
from sandbox.projects._github import ProjectGitHubError, github_api_request


def test_repository_lookup_uses_shared_auth_and_keeps_http_error_bodies(monkeypatch):
    transport = ScriptedTransport(
        json_response({"default_branch": "main"}),
        json_response({"message": "Not Found"}, status=404),
    )
    monkeypatch.setattr(
        _github,
        "GitHubClient",
        lambda *args, **kwargs: GitHubClient(*args, transport=transport, **kwargs),
    )
    assert github_api_request("GET", "/repos/org/repo", "secret-token") == (
        200,
        {"default_branch": "main"},
    )
    assert github_api_request("GET", "/repos/org/missing", "secret-token") == (
        404,
        {"message": "Not Found"},
    )
    request = transport.requests[0]
    assert request.headers["Authorization"] == "Bearer secret-token"
    assert request.headers["User-Agent"] == "software-factory-project-registry"


def test_repository_lookup_does_not_follow_a_redirect(monkeypatch):
    transport = ScriptedTransport(redirect_response("https://evil.example/steal"))
    monkeypatch.setattr(
        _github,
        "GitHubClient",
        lambda *args, **kwargs: GitHubClient(*args, transport=transport, **kwargs),
    )
    assert github_api_request("GET", "/repos/org/repo", "secret-token")[0] == 302
    assert len(transport.requests) == 1


def test_repository_lookup_transport_failure_names_only_the_cause(monkeypatch):
    transport = ScriptedTransport(TimeoutError("while sending secret-token"))
    monkeypatch.setattr(
        _github,
        "GitHubClient",
        lambda *args, **kwargs: GitHubClient(*args, transport=transport, **kwargs),
    )
    with pytest.raises(
        ProjectGitHubError, match="GitHub request failed: TimeoutError"
    ) as failure:
        github_api_request("GET", "/repos/org/repo", "secret-token")
    assert "secret-token" not in str(failure.value)
