"""Issue workspace contracts for direct, read-only Issue detail reads."""

from __future__ import annotations

from pydantic import BaseModel, Field


class IssueDependency(BaseModel):
    """One GitHub Issue relationship shown as context on the issue page."""

    repo: str
    number: int
    title: str
    url: str
    state: str


class IssueDetail(BaseModel):
    """A single Issue read independently of Inbox eligibility or the retained graph."""

    repo: str
    number: int
    title: str
    body: str
    state: str
    labels: list[str] = Field(default_factory=list)
    url: str
    updated_at: str
    fingerprint: str
    blocked_by: list[IssueDependency] = Field(default_factory=list)
    blocking: list[IssueDependency] = Field(default_factory=list)
    dependencies_known: bool = True
    dependency_error: str | None = None
    fetched_at: str


class IssueWorkspaceError(Exception):
    """Base class for issue workspace failures translated by the HTTP adapter."""


class IssueNotFound(IssueWorkspaceError):
    """The Issue does not exist, is a pull request, or is not readable."""


class IssueAccessDenied(IssueWorkspaceError):
    """The repository or Issue is outside the operator's access boundary."""


class IssueUnavailable(IssueWorkspaceError):
    """GitHub could not complete the read."""
