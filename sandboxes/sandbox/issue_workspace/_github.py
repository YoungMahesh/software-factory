"""Direct Issue detail reads over the existing Automation GitHub adapter."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from sandbox.automations._github import AutomationGitHub, GitHubRequestError
from sandbox.automations._graph import issue_url, repository_from_url
from sandbox.automations._models import Blocker, now_iso

from ._models import (
    IssueAccessDenied,
    IssueDetail,
    IssueDependency,
    IssueNotFound,
    IssueUnavailable,
)


def _fingerprint(row: dict[str, Any], labels: list[str]) -> str:
    spec = json.dumps(
        {
            "title": row.get("title", ""),
            "body": row.get("body") or "",
            "labels": sorted(labels),
        },
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(spec.encode()).hexdigest()


def _labels(row: dict[str, Any]) -> list[str]:
    return [
        str(item.get("name", ""))
        for item in row.get("labels", [])
        if isinstance(item, dict)
    ]


def _issue_row(github: AutomationGitHub, repo: str, number: int) -> dict[str, Any]:
    row = github.read_issue(repo, number)
    if not isinstance(row, dict):
        raise ValueError("Selected item is not a GitHub issue")
    return row


def _current_from_row(repo: str, number: int, row: dict[str, Any]) -> IssueDetail:
    labels = _labels(row)
    return IssueDetail(
        repo=repo,
        number=number,
        title=str(row.get("title") or ""),
        body=str(row.get("body") or ""),
        state=str(row.get("state") or "unknown"),
        labels=labels,
        url=str(row.get("html_url") or issue_url(repo, number)),
        updated_at=str(row.get("updated_at") or ""),
        fingerprint=_fingerprint(row, labels),
        fetched_at=now_iso(),
    )


def read_issue_current(github: AutomationGitHub, repo: str, number: int) -> IssueDetail:
    """Read one Issue without its dependency context, for action freshness checks."""
    try:
        row = _issue_row(github, repo, number)
    except GitHubRequestError as error:
        raise _read_failure(error, repo, number) from None
    except ValueError as error:
        if str(error) == "Selected item is not a GitHub issue":
            raise IssueNotFound(
                f"Issue #{number} in {repo} was not found or is a pull request."
            ) from None
        raise IssueUnavailable(str(error)) from None
    return _current_from_row(repo, number, row)


def _dependencies(
    github: AutomationGitHub, repo: str, number: int, direction: str
) -> list[IssueDependency]:
    results: list[Blocker] = []
    for page in range(1, 21):
        rows = github.get_repo_json(
            repo,
            f"/issues/{number}/dependencies/{direction}",
            params={"per_page": 100, "page": page},
        )
        if not isinstance(rows, list):
            raise RuntimeError("GitHub returned invalid issue dependency data")
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get("number"), int):
                raise RuntimeError("GitHub returned invalid issue dependency data")
            link = str(row.get("html_url") or "")
            dependency_repo = (
                repository_from_url(link)
                or repository_from_url(str(row.get("repository_url") or ""))
                or repo
            )
            results.append(
                Blocker(
                    number=row["number"],
                    title=str(row.get("title") or ""),
                    url=link,
                    state=str(row.get("state") or "unknown"),
                    repo=dependency_repo,
                )
            )
        if len(rows) < 100:
            break
    else:
        raise RuntimeError("Issue dependency list exceeds safe limit")
    return [
        IssueDependency(
            repo=item.repo or repo,
            number=item.number,
            title=item.title,
            url=item.url or issue_url(item.repo or repo, item.number),
            state=item.state,
        )
        for item in results
    ]


def _read_failure(
    error: GitHubRequestError, repo: str, number: int
) -> IssueNotFound | IssueAccessDenied | IssueUnavailable:
    status = error.status_code
    if status in (404, 410):
        return IssueNotFound(f"Issue #{number} was not found in {repo}.")
    if status in (401, 403):
        return IssueAccessDenied(
            f"GitHub did not allow reading Issue #{number} in {repo}."
        )
    return IssueUnavailable(
        f"GitHub could not read Issue #{number} in {repo} (HTTP {status or 'unknown'})."
    )


def read_issue_detail(github: AutomationGitHub, repo: str, number: int) -> IssueDetail:
    """Read the Issue first; missing dependency context never hides the Issue."""
    try:
        row = _issue_row(github, repo, number)
    except GitHubRequestError as error:
        raise _read_failure(error, repo, number) from None
    except ValueError as error:
        if str(error) == "Selected item is not a GitHub issue":
            raise IssueNotFound(
                f"Issue #{number} in {repo} was not found or is a pull request."
            ) from None
        raise IssueUnavailable(str(error)) from None

    labels = [
        str(item.get("name", ""))
        for item in row.get("labels", [])
        if isinstance(item, dict)
    ]
    blocked_by: list[IssueDependency] = []
    blocking: list[IssueDependency] = []
    dependency_error = None
    try:
        blocked_by = _dependencies(github, repo, number, "blocked_by")
        blocking = _dependencies(github, repo, number, "blocking")
    except (GitHubRequestError, RuntimeError, ValueError):
        dependency_error = (
            "GitHub's native dependency context could not be read for this Issue."
        )

    return IssueDetail(
        repo=repo,
        number=number,
        title=str(row.get("title") or ""),
        body=str(row.get("body") or ""),
        state=str(row.get("state") or "unknown"),
        labels=labels,
        url=str(row.get("html_url") or issue_url(repo, number)),
        updated_at=str(row.get("updated_at") or ""),
        fingerprint=_fingerprint(row, labels),
        blocked_by=blocked_by,
        blocking=blocking,
        dependencies_known=dependency_error is None,
        dependency_error=dependency_error,
        fetched_at=now_iso(),
    )
