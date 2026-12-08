"""GitHub repository identity and default-branch revision lookup for project registration."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
import urllib.parse

from sandbox.github import GitHubClient, GitHubError


class ProjectGitHubError(GitHubError):
    """GitHub could not confirm a project repository or its default branch."""

    def __init__(self, message: str, *, status: int | None = None):
        super().__init__(message, status=status)


@dataclass(frozen=True)
class RemoteProjectRevision:
    default_branch: str | None
    commit_sha: str | None


def github_api_request(
    method: str, path: str, token: str
) -> tuple[int, dict[str, Any]]:
    client = GitHubClient(
        token,
        user_agent="software-factory-project-registry",
        timeout=20,
    )
    try:
        response = client.send(method, path)
    except GitHubError as error:
        raise ProjectGitHubError(f"GitHub request failed: {error.kind}") from None
    try:
        body = response.json() if response.body else {}
    except (ValueError, UnicodeDecodeError):
        if response.status >= 400:
            return response.status, {"message": response.text()[:500]}
        raise ProjectGitHubError("GitHub request failed: JSONDecodeError") from None
    return response.status, body


def get_default_branch_revision(
    owner: str,
    repo: str,
    token: str,
    request: Callable[..., tuple[int, dict[str, Any]]] | None = None,
) -> RemoteProjectRevision:
    call = request or github_api_request
    owner_q = urllib.parse.quote(owner, safe="")
    repo_q = urllib.parse.quote(repo, safe="")
    status, data = call("GET", f"/repos/{owner_q}/{repo_q}", token)
    if status != 200:
        message = data.get("message", f"HTTP {status}")
        raise ProjectGitHubError(
            f"Cannot inspect GitHub repository {owner}/{repo}: {message}",
            status=status,
        )
    branch = data.get("default_branch")
    if not isinstance(branch, str) or not branch:
        return RemoteProjectRevision(None, None)
    branch_q = urllib.parse.quote(branch, safe="")
    status, commit = call("GET", f"/repos/{owner_q}/{repo_q}/commits/{branch_q}", token)
    if status == 404:
        return RemoteProjectRevision(branch, None)
    if status != 200 or not isinstance(commit.get("sha"), str):
        message = commit.get("message", f"HTTP {status}")
        raise ProjectGitHubError(
            f"Cannot read {owner}/{repo}'s default branch revision: {message}",
            status=status,
        )
    return RemoteProjectRevision(branch, commit["sha"])
