"""Repository authorization and Issue detail use cases for the issue workspace."""

from __future__ import annotations

from sandbox.automations._models import resolve_catalog_repository

from ._github import read_issue_detail
from ._models import (
    IssueAccessDenied,
    IssueDetail,
    IssueUnavailable,
)


class IssueWorkspaceService:
    """Reads one Issue for an authenticated dashboard operator.

    The Repository Catalog is the repository-access boundary, so a cross-repository
    context Issue is readable when its repository is catalogued. Outside repositories
    and factory infrastructure repositories are denied by the shared resolver.
    """

    def __init__(self, catalog, allowed_org: str | None, github):
        self.catalog = catalog
        self.allowed_org = allowed_org
        self.github = github

    def repository(self, raw: str) -> str:
        try:
            repo, _ = resolve_catalog_repository(
                self.catalog, raw, allowed_org=self.allowed_org
            )
        except ValueError as error:
            raise IssueAccessDenied(str(error)) from None
        return repo

    def issue(self, raw_repo: str, number: int) -> IssueDetail:
        if number < 1:
            raise ValueError("Issue number must be positive")
        repo = self.repository(raw_repo)
        if self.github is None:
            raise IssueUnavailable("GitHub issue access is not configured.")
        return read_issue_detail(self.github, repo, number)
