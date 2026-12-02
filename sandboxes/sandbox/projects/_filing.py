"""The real seams of `projects compare check` and `file`: what the guard reads, and the one GitHub write.

The write creates one new issue on the factory repository. It never edits or comments on an existing issue, and a
failed or ambiguous creation is reported plainly so nothing is filed twice.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from sandbox.config_store import CentralConfigStore, ConfigStoreError, github_json_request
from sandbox.projects._checkout import download_tarball
from sandbox.projects._comparison import ComparisonError, valid_issue_url
from sandbox.projects._github import ProjectGitHubError, get_default_branch_revision
from sandbox.projects._leak_guard import GuardSources
from sandbox.projects._leak_secrets import load_secret_values
from sandbox.projects._sandbox_guard import inside_sandbox

CreateIssue = Callable[[str, str, str, Sequence[str]], str]


class FilingError(ComparisonError):
    """The public issue was not created, or may not have been."""


@dataclass(frozen=True)
class FilingDeps:
    sources: GuardSources
    create_issue: CreateIssue


def create_public_issue(
    repository: str, title: str, body: str, labels: Sequence[str], token: str,
    request: Callable[..., tuple[int, Any]] = github_json_request,
) -> str:
    """Create a new issue on `repository` and return its URL. Never touches an existing issue."""
    url = f"https://api.github.com/repos/{repository}/issues"
    try:
        status, data = request(url, token, method="POST", payload={"title": title, "body": body, "labels": list(labels)})
    except ConfigStoreError:
        raise FilingError(
            "The request to GitHub failed; the issue may or may not have been created. Look for it in "
            f"https://github.com/{repository}/issues?q=label%3Aabsorption-proposal before filing again.") from None
    link = data.get("html_url") if isinstance(data, dict) else None
    if status != 201 or not valid_issue_url(link) or not link.lower().startswith(f"https://github.com/{repository.lower()}/issues/"):
        message = str(data.get("message", ""))[:200] if isinstance(data, dict) else ""
        raise FilingError(f"GitHub did not create the issue (HTTP {status}{': ' + message if message else ''}). "
                          "Nothing was filed.")
    return link


def _archive(owner: str, repo: str, token: str) -> tuple[str, bytes]:
    revision = get_default_branch_revision(owner, repo, token)
    if not revision.commit_sha:
        raise ProjectGitHubError(f"{owner}/{repo} has no commits on its default branch; there is nothing to check against.")
    return revision.commit_sha, download_tarball(owner, repo, revision.commit_sha, token)


def build_deps(owner: str, repo: str, token: str, factory_repository: str, store: CentralConfigStore,
               environ: Mapping[str, str] | None = None) -> FilingDeps:
    factory_owner, factory_repo = factory_repository.split("/", 1)
    return FilingDeps(
        GuardSources(
            project=lambda: _archive(owner, repo, token),
            factory=lambda: _archive(factory_owner, factory_repo, token)[1],
            secrets=lambda: load_secret_values(store, owner, token, repo, in_sandbox=inside_sandbox(environ),
                                               extra=[(token, "the GitHub token")]),
        ),
        lambda repository, title, body, labels: create_public_issue(repository, title, body, labels, token),
    )

